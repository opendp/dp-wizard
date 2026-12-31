from abc import ABC, abstractmethod
from dataclasses import replace
from functools import cached_property
from math import gcd
from typing import Iterable
from unicodedata import normalize

from dp_wizard import get_template_root, opendp_version, package_root
from dp_wizard.types import ColumnIdentifier, ColumnName, Product
from dp_wizard.utils.code_generators import (
    AnalysisPlan,
    DefaultsTemplate,
    make_column_config_block,
    make_privacy_loss_block,
    make_privacy_unit_block,
)
from dp_wizard.utils.csv_helper import literal_column_selector
from dp_wizard.utils.dp_helper import confidence
from dp_wizard.utils.shared.bins import make_cut_points

template_root = get_template_root(__file__)


class AbstractGenerator(ABC):
    def __init__(self, analysis_plan: AnalysisPlan, note: str):
        self.analysis_plan = analysis_plan
        self.note = note

    def _get_synth_or_stats(self) -> str:
        match self.analysis_plan.product:
            case Product.STATISTICS:
                return "stats"
            case Product.SYNTHETIC_DATA:
                return "synth"
            case _:  # pragma: no cover
                raise ValueError(self.analysis_plan.product)

    def _get_extra(self) -> str:
        # Notebooks shouldn't depend on mbi if they don't need it.
        # (DP Wizard itself will require mbi, because it needs
        # to be able to execute both kinds of notebooks.)
        match self.analysis_plan.product:
            case Product.STATISTICS:
                return "polars"
            case Product.SYNTHETIC_DATA:
                return "mbi"
            case _:  # pragma: no cover
                raise ValueError(self.analysis_plan.product)

    @abstractmethod
    def _get_notebook_or_script(self) -> str: ...  # pragma: no cover

    def _get_root_template(self) -> str:
        adj = self._get_synth_or_stats()
        noun = self._get_notebook_or_script()
        return f"{adj}_{noun}"

    @abstractmethod
    def _make_stats_context(self) -> str: ...  # pragma: no cover

    @abstractmethod
    def _make_extra_blocks(self) -> dict[str, str]: ...  # pragma: no cover

    def _make_python_cell(self, block) -> str:
        """
        Default to just add padding.
        """
        return f"\n{block}\n"

    def _make_comment_cell(self, comment: str) -> str:
        return "".join(f"# {line}\n" for line in comment.splitlines())

    def make_py(self, reformat=False):
        def imports_template():
            import matplotlib.pyplot as plt  # noqa: F401
            import opendp.prelude as dp  # noqa: F401
            import polars as pl  # noqa: F401

            # The OpenDP team is working to vet the core algorithms.
            # Until that is complete we need to opt-in to use these features.
            dp.enable_features("contrib")

        extra = self._get_extra()
        bins_py = (package_root / "utils/shared/bins.py").read_text()
        plots_py = (package_root / "utils/shared/plots.py").read_text()

        code = (
            DefaultsTemplate(self._get_root_template(), template_root)
            .fill_expressions(
                TITLE=str(self.analysis_plan),
                DEPENDENCIES=f"'opendp[{extra}]=={opendp_version}' matplotlib",
            )
            .fill_blocks(
                IMPORTS_BLOCK=DefaultsTemplate(imports_template).finish(),
                UTILS_BLOCK=bins_py + plots_py,
                **self._make_extra_blocks(),  # type: ignore
            )
            .fill_blocks(
                WINDOWS_COMMENT_BLOCK="""
(If installing in the Windows CMD shell,
use double-quotes instead of single-quotes below.)""",
                CSV_COMMENT_BLOCK="""
A note on `utf8-lossy`: CSVs can use different "character encodings" to
represent characters outside the ASCII character set, but out-of-the-box
the Polars library only supports UTF8. Specifying `utf8-lossy` preserves as
much information as possible, and any unrecognized characters will be replaced
by "�". If this is not sufficient, you will need to preprocess your data to
reencode it as UTF8.

We suggest using `ignore_errors=True`. Runtime errors that depend on a single
value would leak information and violate the DP guarantee,
so it is safer to ignore them. That said, if a significant number of records
are ignored because of errors, it will bias results.
""",
                CUSTOM_NOTE=self.note,
            )
            .finish(reformat=reformat)
        )
        return self._clean_up_py(code)

    def _clean_up_py(self, py: str):
        return py

    def _make_margins_list(
        self,
        bin_names: Iterable[str],
        groups: Iterable[str],
        max_rows: int,
    ):
        import opendp.prelude as dp

        def basic_template(GROUPS, MAX_ROWS):
            # "max_partition_length" should be a loose upper bound,
            # for example, the size of the total population being sampled.
            # https://docs.opendp.org/en/OPENDP_V_VERSION/api/python/opendp.extras.polars.html#opendp.extras.polars.Margin.max_partition_length
            #
            # In production, "max_groups" should be set by considering
            # the number of possible values for each grouping column,
            # and taking their product.
            dp.polars.Margin(
                by=list(GROUPS.keys()),
                max_length=MAX_ROWS,
                max_groups=100,
            )

        def bin_template(GROUPS, BIN_NAME):
            dp.polars.Margin(
                by=([BIN_NAME] + list(GROUPS.keys())),
                invariant="keys",  # Consider the bin values to be public information.
            )

        margins = [
            DefaultsTemplate(basic_template)
            .fill_values(GROUPS=groups, MAX_ROWS=max_rows)
            .finish()
        ]
        for bin_name in bin_names:
            margins.append(
                DefaultsTemplate(bin_template)
                .fill_values(GROUPS=groups, BIN_NAME=bin_name)
                .finish()
            )

        margins_list = "[" + ", ".join(margins) + "\n    ]"
        return margins_list

    @abstractmethod
    def _make_columns(self) -> str: ...  # pragma: no cover

    @cached_property
    def _identifiers(self) -> dict[str, ColumnIdentifier]:
        # Distinct CSV headers can produce the same Python variable. Allocate
        # a stem and its bin name together so switching statistics stays safe.
        plan = self.analysis_plan
        headers = plan.schema_columns.keys() | plan.groups.keys()
        # A histogram named "Make" would overwrite the make_cut_points helper.
        used = {"make"}
        identifiers = {}
        for name in plan.analysis_columns:
            base = ColumnIdentifier(normalize("NFKC", name))
            candidate = base
            suffix = 2
            while (
                candidate in used
                or f"{candidate}_bin" in headers
                or f"{candidate}_bin" in used
            ):
                candidate = ColumnIdentifier(f"{base}_{suffix}")
                suffix += 1
            identifiers[name] = candidate
            used.update((candidate, f"{candidate}_bin"))
        return identifiers

    @property
    def _group_sources(self) -> dict[ColumnName, ColumnName]:
        # A grouping key must be a single column in the margin, query and
        # public-key join. Resolve selectors before creating the context.
        plan = self.analysis_plan
        sources = {}
        for i, name in enumerate(plan.groups):
            if literal_column_selector(name) == name:
                continue
            source = f"_group_{i}"
            while source in plan.schema_columns or source in plan.groups:
                source += "_"
            sources[name] = ColumnName(source)
        return sources

    def _query_plan(self) -> AnalysisPlan:
        sources = self._group_sources
        plan = self.analysis_plan
        if not sources:
            return plan
        groups = {sources.get(name, name): keys for name, keys in plan.groups.items()}
        return replace(plan, groups=groups)

    def _summary_source(self, name: ColumnName) -> str:
        # OpenDP needs a named column for a mean or median, not a Polars
        # selector. Histograms already resolve selectors when creating bins.
        from dp_wizard.utils.code_generators.analyses import histogram

        plan = self.analysis_plan
        if plan.analysis_columns[name][0].statistic_name == histogram.name or (
            literal_column_selector(name) == name and name not in plan.groups
        ):
            return name
        source = f"{self._identifiers[name]}_source"
        while source in plan.schema_columns or source in plan.groups:
            source += "_"
        return source

    def _make_column_config_dict(self):
        return {
            name: make_column_config_block(
                name=self._summary_source(name),
                identifier=self._identifiers[name],
                statistic_name=col[0].statistic_name,
                lower_bound=col[0].lower_bound,
                upper_bound=col[0].upper_bound,
                bin_count=col[0].bin_count,
            )
            for name, col in self.analysis_plan.analysis_columns.items()
        }

    def _make_confidence_note(self):
        return f"{int(confidence * 100)}% confidence interval"

    def _make_stats_queries(self):
        to_return = [
            self._make_python_cell(
                f"confidence = {confidence} # {self._make_confidence_note()}"
            )
        ]
        for column_name in self.analysis_plan.analysis_columns.keys():
            to_return.append(self._make_query(column_name))

        return "\n".join(to_return)

    def _make_query(self, column_name):
        plan = self.analysis_plan.analysis_columns[column_name]
        identifier = self._identifiers[column_name]
        accuracy_name = f"{identifier}_accuracy"
        stats_name = f"{identifier}_stats"

        from dp_wizard.utils.code_generators.analyses import get_statistic_by_name

        statistic = get_statistic_by_name(plan[0].statistic_name)
        query = statistic.make_query(
            code_gen=type(self)(self._query_plan(), self.note),
            identifier=identifier,
            accuracy_name=accuracy_name,
            stats_name=stats_name,
        )
        # Restore original headers only after collection. Restoring "*"
        # earlier would expand it again during grouped imputation.
        rename: dict[str, str] = {
            source: name for name, source in self._group_sources.items()
        }
        if rename:
            query += f"\ngroups = [{rename!r}.get(key, key) for key in groups]"
        source = self._summary_source(column_name)
        if source != column_name:
            # The same numeric column can be a key and a measure.
            label = column_name
            if label in self.analysis_plan.groups:
                label = f"{column_name} ({statistic.name.lower()})"
                while label in self.analysis_plan.groups:
                    label += "_"
            rename[source] = label
        if rename:
            query += f"\n{stats_name} = {stats_name}.rename({rename!r})\n{stats_name}"
        output = statistic.make_output(
            code_gen=self,
            column_name=column_name,
            accuracy_name=accuracy_name,
            stats_name=stats_name,
        )
        plot_note = statistic.make_plot_note()

        return (
            self._make_comment_cell(f"### Query for `{column_name}`:")
            + self._make_python_cell(query)
            + self._make_python_cell(output)
            + (self._make_comment_cell(plot_note) if plot_note else "")
        )

    def _make_weights_expression(self):
        weights_dict = {
            name: plans[0].weight
            for name, plans in self.analysis_plan.analysis_columns.items()
        }
        weights_message = (
            "Allocate the privacy budget to your queries in this ratio:"
            if len(weights_dict) > 1
            else "With only one query, the entire budget is allocated to that query:"
        )
        weights_gcd = gcd(*(weights_dict.values()))
        return (
            f"[ # {weights_message}\n"
            + "".join(
                f"{weight//weights_gcd}, # {name}\n"
                for name, weight in weights_dict.items()
            )
            + "]"
        )

    def _make_partial_stats_context(self):

        from dp_wizard.utils.code_generators.analyses import (
            get_statistic_by_name,
            has_bins,
        )

        bin_column_names = [
            self._identifiers[name]
            for name, plan in self.analysis_plan.analysis_columns.items()
            if has_bins(get_statistic_by_name(plan[0].statistic_name))
        ]
        all_groups_have_keys = all(
            len(group_keys) > 0 for group_keys in self.analysis_plan.groups.values()
        )

        privacy_unit_block = make_privacy_unit_block(
            contributions=self.analysis_plan.contributions,
            contributions_entity=self.analysis_plan.contributions_entity,
        )
        privacy_loss_block = make_privacy_loss_block(
            pure=all_groups_have_keys,
            epsilon=self.analysis_plan.epsilon,
            max_rows=self.analysis_plan.max_rows,
        )
        margins_list = self._make_margins_list(
            bin_names=[f"{name}_bin" for name in bin_column_names],
            groups=self._query_plan().groups,
            max_rows=self.analysis_plan.max_rows,
        )
        extra_columns = [f"{name}_bin_expr" for name in bin_column_names]
        sources = [
            (name, self._summary_source(name))
            for name in self.analysis_plan.analysis_columns
        ]
        sources.extend(self._group_sources.items())
        for name, source in sources:
            if source != name:
                selector = literal_column_selector(name)
                extra_columns.append(f"pl.col({selector!r}).alias({source!r})")
        return (
            DefaultsTemplate("stats_context", template_root)
            .fill_expressions(
                MARGINS_LIST=margins_list,
                EXTRA_COLUMNS=", ".join(extra_columns),
                WEIGHTS=self._make_weights_expression(),
            )
            .fill_blocks(
                PRIVACY_UNIT_BLOCK=privacy_unit_block,
                PRIVACY_LOSS_BLOCK=privacy_loss_block,
            )
        )

    @property
    def _synth_sources(self) -> dict[ColumnName, ColumnName]:
        # OpenDP reserves "len" for counts. Polars also treats "*" and
        # names like "^income$" as selectors in the synthetic query.
        plan = self.analysis_plan
        selected = plan.analysis_columns.keys() | plan.groups.keys()
        sources = {}
        for name in sorted(selected):
            if name != "len" and literal_column_selector(name) == name:
                continue
            source = f"{name}_"
            while source in selected or source in plan.schema_columns:
                source += "_"
            sources[name] = ColumnName(source)
        return sources

    def _make_partial_synth_context(self):
        privacy_unit_block = make_privacy_unit_block(
            contributions=self.analysis_plan.contributions,
            contributions_entity=self.analysis_plan.contributions_entity,
        )
        privacy_loss_block = make_privacy_loss_block(
            pure=True,
            epsilon=self.analysis_plan.epsilon,
            max_rows=self.analysis_plan.max_rows,
        )
        sources = self._synth_sources
        return (
            DefaultsTemplate("synth_context", template_root)
            .fill_attributes(RENAME=f"rename({sources!r})" if sources else None)
            .fill_blocks(
                PRIVACY_UNIT_BLOCK=privacy_unit_block,
                PRIVACY_LOSS_BLOCK=privacy_loss_block,
            )
        )

    def _make_synth_query(self):
        def template(synth_context, COLUMNS, CUTS, plot_bars, KEYS):
            synth_query = (
                synth_context.query()
                .select(*COLUMNS)
                .contingency_table(
                    # Numeric columns will generally require cut points,
                    # unless they contain only a few distinct values.
                    cuts=CUTS,
                    # If you know the possible values for particular columns,
                    # supply them here for better results:
                    keys=KEYS,
                )
            )
            contingency_table = synth_query.release()

            # Calling
            # [`project_melted()`](https://docs.opendp.org/en/OPENDP_V_VERSION/api/python/opendp.extras.mbi.html#opendp.extras.mbi.ContingencyTable.project_melted)
            # returns a dataframe with one row per combination of values.
            # We'll first check the number of possible rows,
            # to make sure it's not too large:

            # +
            from math import prod

            possible_rows = prod([len(v) for v in contingency_table.keys.values()])
            max_rows = 100_000
            if possible_rows < max_rows:
                contingency_table_melted = contingency_table.project_melted(
                    COLUMNS
                ).RESTORE_COUNTS
                if possible_rows < 200:
                    plot_bars(contingency_table_melted, title="Contingency Table")
            else:
                contingency_table_melted = (
                    f"Contingency table could be more than {max_rows} rows; "
                    "Consider querying for just the information you need."
                )
            contingency_table_melted  # pyright: ignore[reportUnusedExpression]
            # -

            # Finally, a contingency table can also be used
            # to create synthetic data by calling
            # [`synthesize()`](https://docs.opendp.org/en/OPENDP_V_VERSION/api/python/opendp.extras.mbi.html#opendp.extras.mbi.ContingencyTable.synthesize).
            # (There may be warnings from upstream libraries
            # which we can ignore for now.)

            # +
            import warnings

            with warnings.catch_warnings():
                warnings.simplefilter(action="ignore", category=FutureWarning)
                synthetic_data = contingency_table.synthesize().RESTORE_COLUMNS
            synthetic_data  # pyright: ignore[reportUnusedExpression]
            # -

        # The make_cut_points() call could be moved into generated code,
        # but that would require more complex templating,
        # and more reliance on helper functions.
        cuts = {
            k: sorted(
                {
                    # TODO: Error if float cut points are used with integer data.
                    # Is an upstream fix possible?
                    # (Sort the set because we might get int collisions,
                    # and repeated cut points are also an error.)
                    int(x)
                    for x in make_cut_points(
                        lower_bound=int(v[0].lower_bound),
                        upper_bound=int(v[0].upper_bound),
                        # bin_count is not set for mean: default to 10.
                        bin_count=v[0].bin_count or 10,
                    )
                }
            )
            for (k, v) in self.analysis_plan.analysis_columns.items()
        }
        sources = self._synth_sources
        cuts = {sources.get(k, k): v for k, v in cuts.items()}
        keys = {sources.get(k, k): v for k, v in self.analysis_plan.groups.items()}
        restore = {source: name for name, source in sources.items()}
        # Only "len" needs a swap: the melted table also has a count column.
        melted = restore.copy()
        count = ColumnName("len")
        if count in sources:
            melted[count] = sources[count]
        return (
            DefaultsTemplate(template)
            .fill_attributes(
                RESTORE_COUNTS=f"rename({melted!r})" if sources else None,
                RESTORE_COLUMNS=f"rename({restore!r})" if sources else None,
            )
            .fill_values(
                COLUMNS=list(cuts) + list(keys),
                CUTS=cuts,
                KEYS=keys,
            )
            .finish()
        )
