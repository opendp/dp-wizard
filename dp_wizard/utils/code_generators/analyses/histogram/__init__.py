from dp_wizard.types import ColumnIdentifier, StatisticName
from dp_wizard.utils.code_generators.abstract_generator import (
    DefaultsTemplate,
    get_template_root,
)

name = StatisticName("Histogram")
blurb_md = """
Choosing a smaller number of bins will conserve your
privacy budget and give you more accurate counts.
While the bins are evenly spaced in DP Wizard,
the OpenDP library lets you pick arbitrary cut points.
"""
input_names = [
    "lower_bound_input",
    "upper_bound_input",
    "bin_count_input",
]


root = get_template_root(__file__)


def make_query(code_gen, identifier, accuracy_name, stats_name):
    import polars as pl

    def template(BIN_NAME, GROUP_NAMES, stats_context, confidence):
        groups = [BIN_NAME] + GROUP_NAMES
        QUERY_NAME = (
            stats_context.query()
            .group_by(groups)
            .agg(pl.len().dp.noise().alias("count"))  # type: ignore
            .WITH_KEYS
        )

        # + [markdown] tags=["tutorial"]
        # We can summarize the statistic to get the accuracy.
        # More on [`summarize()` in the OpenDP
        # docs](https://docs.opendp.org/en/OPENDP_V_VERSION/api/python/opendp.extras.polars.html#opendp.extras.polars.LazyFrameQuery.summarize).
        # -

        # + tags=["tutorial"]
        summary = QUERY_NAME.summarize(alpha=1 - confidence)
        # Keep these together when rerunning the summary without a new release.
        ACCURACY_NAME = summary["accuracy"].item()  # noqa: F841
        CONFIDENCE_NAME = confidence  # noqa: F841
        summary
        # -

        # + [markdown] tags=["tutorial"]
        # Proceding to the DP release:
        # -

        STATS_NAME = QUERY_NAME.release().collect()
        STATS_NAME  # type: ignore

    return (
        DefaultsTemplate(template)
        .fill_values(
            BIN_NAME=f"{identifier}_bin",
            GROUP_NAMES=list(code_gen.analysis_plan.groups.keys()),
        )
        .fill_attributes(
            WITH_KEYS=(
                DefaultsTemplate("with_keys(pl.LazyFrame(GROUPING_KEYS))")
                .fill_values(GROUPING_KEYS=g)
                .finish()
                if (g := code_gen.analysis_plan.get_groups_with_keys())
                else None
            )
        )
        .fill_expressions(
            QUERY_NAME=f"{identifier}_query",
            CONFIDENCE_NAME=f"{accuracy_name}_confidence",
            ACCURACY_NAME=accuracy_name,
            STATS_NAME=stats_name,
        )
        .finish()
    )


def make_output(code_gen, column_name, accuracy_name, stats_name):
    return (
        DefaultsTemplate(f"histogram_{code_gen._get_notebook_or_script()}_output", root)
        .fill_values(
            COLUMN_NAME=column_name,
            GROUP_NAMES=list(code_gen.analysis_plan.groups.keys()),
        )
        .fill_expressions(
            ACCURACY_NAME=accuracy_name,
            HISTOGRAM_NAME=stats_name,
            CONFIDENCE_NAME=f"{accuracy_name}_confidence",
        )
        .finish()
    )


def make_plot_note():
    return (
        "`None` values above may indicate strings "
        "which could not be converted to numbers."
    )


def make_report_kv(name, confidence, identifier):
    return (
        DefaultsTemplate("histogram_report_kv", root)
        .fill_values(NAME=name)
        .fill_expressions(
            CONFIDENCE=f"{identifier}_accuracy_confidence",
            IDENTIFIER_STATS=f"{identifier}_stats",
            IDENTIFIER_ACCURACY=f"{identifier}_accuracy",
        )
        .finish()
    )


def make_column_config_block(column_name, lower_bound, upper_bound, bin_count):
    identifier = ColumnIdentifier(column_name)
    return (
        DefaultsTemplate("histogram_expr", root)
        .fill_expressions(
            CUT_LIST_NAME=f"{identifier}_cut_points",
            BIN_EXPR_NAME=f"{identifier}_bin_expr",
        )
        .fill_values(
            LOWER_BOUND=lower_bound,
            UPPER_BOUND=upper_bound,
            BIN_COUNT=bin_count,
            COLUMN_NAME=column_name,
            BIN_COLUMN_NAME=f"{identifier}_bin",
        )
        .finish()
    )
