from dp_wizard import get_template_root
from dp_wizard.types import ColumnIdentifier, StatisticName
from dp_wizard.utils.code_generators import DefaultsTemplate, make_mean_or_median_query

name = StatisticName("Median")
blurb_md = """
In DP Wizard the median is picked from evenly spaced
candidates, but the OpenDP library is more flexible.
Because the median isn't based on the addition of noise,
we can't estimate the error as we do with the other
statistics.
"""
input_names = [
    "lower_bound_input",
    "upper_bound_input",
    "candidate_count_input",
]


root = get_template_root(__file__)


def make_query(code_gen, identifier, accuracy_name, stats_name):
    def template(GROUP_NAMES, QUERY_EXPRESSION, confidence):
        groups = GROUP_NAMES  # noqa: F841 (used by the output templates)
        QUERY_NAME = QUERY_EXPRESSION

        # + tags=["tutorial"]
        # Because the median is based on selection from candidate values,
        # it does not have an accuracy, unlike histogram and mean.
        # More on [`summarize()` in the OpenDP
        # docs](https://docs.opendp.org/en/OPENDP_V_VERSION/api/python/opendp.extras.polars.html#opendp.extras.polars.LazyFrameQuery.summarize).
        # -

        # + tags=["tutorial"]
        QUERY_NAME.summarize(alpha=1 - confidence)
        # -

        # + tags=["tutorial"]
        # Proceding to the DP release:
        # -

        STATS_NAME = QUERY_NAME.release().collect()
        STATS_NAME  # type: ignore

    return (  # pragma: no cover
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
        DefaultsTemplate(f"median_{code_gen._get_notebook_or_script()}_output", root)
        .fill_expressions(
            COLUMN_NAME=column_name,
            STATS_NAME=stats_name,
        )
        .finish()  # pragma: no cover
    )


def make_plot_note():
    return ""


def make_report_kv(name, confidence, identifier):
    return (
        DefaultsTemplate("median_report_kv", root)
        .fill_values(
            NAME=name,
        )
        .fill_expressions(
            IDENTIFIER_STATS=f"{identifier}_stats",
        )
        .finish()
    )  # pragma: no cover


def make_column_config_block(column_name, lower_bound, upper_bound, bin_count):
    identifier = ColumnIdentifier(column_name)
    return (
        DefaultsTemplate("median_expr", root)
        .fill_expressions(
            EXPR_NAME=f"{identifier}_expr",
        )
        .fill_values(
            COLUMN_NAME=column_name,
            LOWER_BOUND=lower_bound,
            UPPER_BOUND=upper_bound,
            BIN_COUNT=bin_count,
        )
        .finish()
    )  # pragma: no cover
