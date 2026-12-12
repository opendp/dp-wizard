from dp_wizard import get_template_root
from dp_wizard.types import ColumnIdentifier, StatisticName
from dp_wizard.utils.code_generators import DefaultsTemplate, make_mean_or_median_query

name = StatisticName("Mean")
blurb_md = """
Choosing tighter bounds will mean less noise added
to the statistics, but if you pick bounds that
are too tight, you'll miss the contributions of
outliers.
"""
input_names = [
    "lower_bound_input",
    "upper_bound_input",
]


root = get_template_root(__file__)


def make_query(code_gen, identifier, accuracy_name, stats_name):
    def template(GROUP_NAMES, QUERY_EXPRESSION, confidence):
        groups = GROUP_NAMES  # noqa: F841 (used by the output templates)
        QUERY_NAME = QUERY_EXPRESSION

        # + [markdown] tags=["tutorial"]
        # If we summarize the statistic, we see that a mean is composed
        # of a sum and a length, each with their own accuracy.
        # More on [`summarize()` in the OpenDP
        # docs](https://docs.opendp.org/en/OPENDP_V_VERSION/api/python/opendp.extras.polars.html#opendp.extras.polars.LazyFrameQuery.summarize).
        # -

        # + tags=["tutorial"]
        QUERY_NAME.summarize(alpha=1 - confidence)
        # -

        # + [markdown] tags=["tutorial"]
        # Proceding to the DP release:
        # -

        STATS_NAME = QUERY_NAME.release().collect()
        STATS_NAME  # type: ignore

    return (
        DefaultsTemplate(template)
        .fill_values(GROUP_NAMES=list(code_gen.analysis_plan.groups))
        .fill_expressions(
            QUERY_NAME=f"{identifier}_query",
            STATS_NAME=stats_name,
            QUERY_EXPRESSION=make_mean_or_median_query(
                code_gen.analysis_plan, f"{identifier}_expr"
            ),
        )
        .finish()
    )


def make_output(code_gen, column_name, accuracy_name, stats_name):
    return (
        DefaultsTemplate(f"mean_{code_gen._get_notebook_or_script()}_output", root)
        .fill_expressions(
            COLUMN_NAME=column_name,
            STATS_NAME=stats_name,
        )
        .finish()
    )


def make_plot_note():
    return ""


def make_report_kv(name, confidence, identifier):
    return (
        DefaultsTemplate("mean_report_kv", root)
        .fill_values(
            NAME=name,
        )
        .fill_expressions(
            IDENTIFIER_STATS=f"{identifier}_stats",
        )
        .finish()
    )


def make_column_config_block(column_name, lower_bound, upper_bound, bin_count):
    identifier = ColumnIdentifier(column_name)
    return (
        DefaultsTemplate("mean_expr", root)
        .fill_expressions(
            EXPR_NAME=f"{identifier}_expr",
        )
        .fill_values(
            COLUMN_NAME=column_name,
            LOWER_BOUND=lower_bound,
            UPPER_BOUND=upper_bound,
        )
        .finish()
    )
