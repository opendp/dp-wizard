from pathlib import Path

from dp_wizard import config_root, package_root
from dp_wizard.types import ColumnIdentifier, Product
from dp_wizard.utils.code_generators.abstract_generator import (
    AbstractGenerator,
    DefaultsTemplate,
    get_template_root,
)
from dp_wizard.utils.dp_helper import confidence

PLACEHOLDER_CSV_NAME = "fill-in-correct-path.csv"
root = get_template_root(__file__)


class NotebookGenerator(AbstractGenerator):
    def _get_notebook_or_script(self):
        return "notebook"

    def _make_stats_context(self):
        return self._fill_partial_context(self._make_partial_stats_context())

    def _make_synth_context(self):
        return self._fill_partial_context(self._make_partial_synth_context())

    def _make_convert_to_csv_block(self) -> str | None:
        if (path := self.analysis_plan.path) is None:
            return ""  # pragma: no cover
        if path.endswith(".csv"):
            # Already CSV! No conversion needed.
            return ""

        def template(UTIL_BLOCK, convert_to_csv, PATH):
            UTIL_BLOCK  # type: ignore

            # Convert the provided file:
            from pathlib import Path

            convert_to_csv(Path(PATH))

        return (
            DefaultsTemplate(template)
            .fill_blocks(
                UTIL_BLOCK=(Path(package_root) / "utils/shared/convert.py").read_text(),
            )
            .fill_values(
                PATH=self.analysis_plan.get_absolute_orig_path(),
            )
            .finish()
        )

    def _fill_partial_context(self, partial_context):
        placeholder_csv_content = ",".join(self.analysis_plan.analysis_columns)
        return (
            partial_context.fill_values(
                CSV_PATH=self.analysis_plan.get_absolute_csv_path(),
            )
            .fill_blocks(
                OPTIONAL_CSV_BLOCK=(
                    "# Write to placeholder .csv so the notebook can still execute:\n"
                    "from pathlib import Path\n"
                    f"Path('{PLACEHOLDER_CSV_NAME}').write_text('{placeholder_csv_content}')\n"
                    if self.analysis_plan.path == PLACEHOLDER_CSV_NAME
                    else ""
                ),
                OPTIONAL_CONVERT_TO_CSV_BLOCK=self._make_convert_to_csv_block(),
            )
            .finish()
        )

    def _make_python_cell(self, block):
        return f"\n{block}\n"

    def _make_columns(self):
        column_config_dict = self._make_column_config_dict()
        return "\n".join(
            f"""
# + [markdown] tags=["tutorial"]
# ### Expression for `{name}`
# -

# + tags=["tutorial"]
{self._make_python_cell(block)}
# -
"""
            for name, block in column_config_dict.items()
        )

    def _make_report_kv(self, name, statistic_name):
        from dp_wizard.utils.code_generators.analyses import get_statistic_by_name

        statistic = get_statistic_by_name(statistic_name)
        return statistic.make_report_kv(
            name=name, confidence=confidence, identifier=ColumnIdentifier(name)
        )

    def _make_reports_block(self):
        def template(synthetic_data):
            {  # noqa: B018: Allow useless dict
                "columns": synthetic_data.columns,
                "rows": [list(row) for row in synthetic_data.rows()],
            }  # type: ignore

        match self.analysis_plan.product:
            case Product.SYNTHETIC_DATA:
                outputs_expression = DefaultsTemplate(template).finish()
            case Product.STATISTICS:
                outputs_expression = (
                    "{"
                    + ",".join(
                        self._make_report_kv(name, plan[0].statistic_name)
                        for name, plan in self.analysis_plan.analysis_columns.items()
                    )
                    + "}"
                )
            case _:  # pragma: no cover
                raise ValueError(self.analysis_plan.product)

        return (
            DefaultsTemplate(f"{self._get_synth_or_stats()}_reports", root)
            .fill_expressions(
                OUTPUTS=outputs_expression,
                when=self.analysis_plan.product == Product.STATISTICS,
            )
            .fill_values(
                CSV_REPORT_PATH=str(config_root / "report.csv"),
            )
            .fill_values(
                CONTINGENCY_TABLE_PATH=str(config_root / "contingency.csv"),
                when=self.analysis_plan.product == Product.SYNTHETIC_DATA,
            )
            .finish()
        )

    def _make_budget_check(self):
        def template(CONTEXT):
            try:
                CONTEXT.query()
            except ValueError as error:
                if str(error) != "Privacy allowance has been exhausted":
                    raise
                print(error)
            else:
                print("This context still has an unused query.")

        return (
            DefaultsTemplate(template)
            .fill_expressions(CONTEXT=f"{self._get_synth_or_stats()}_context")
            .finish()
        )

    def _make_extra_blocks(self):
        match self.analysis_plan.product:
            case Product.SYNTHETIC_DATA:
                return {
                    "SYNTH_CONTEXT_BLOCK": self._make_synth_context(),
                    "SYNTH_QUERY_BLOCK": self._make_synth_query(),
                    "BUDGET_CHECK_BLOCK": self._make_budget_check(),
                    "SYNTH_REPORTS_BLOCK": self._make_reports_block(),
                }
            case Product.STATISTICS:
                return {
                    "COLUMNS_BLOCK": self._make_columns(),
                    "STATS_CONTEXT_BLOCK": self._make_stats_context(),
                    "STATS_QUERIES_BLOCK": self._make_stats_queries(),
                    "BUDGET_CHECK_BLOCK": self._make_budget_check(),
                    "STATS_REPORTS_BLOCK": self._make_reports_block(),
                }
            case _:  # pragma: no cover
                raise ValueError(self.analysis_plan.product)
