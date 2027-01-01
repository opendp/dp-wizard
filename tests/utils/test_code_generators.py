import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile

import opendp.prelude as dp
import polars as pl
import pytest
import requests
from dp_wizard_templates.converters import convert_from_notebook, convert_to_notebook

from dp_wizard import opendp_version, package_root
from dp_wizard.types import ColumnName, CsvInfo, Product, StatisticName
from dp_wizard.utils.code_generators import (
    AnalysisPlan,
    AnalysisPlanColumn,
    make_column_config_block,
)
from dp_wizard.utils.code_generators.analyses import histogram, mean, median
from dp_wizard.utils.code_generators.notebook_generator import NotebookGenerator
from dp_wizard.utils.code_generators.script_generator import ScriptGenerator

python_paths = list(package_root.glob("**/*.py"))


@pytest.mark.parametrize("python_path", python_paths, ids=lambda path: path.name)
def test_no_unparameterized_docs_urls(python_path: Path):
    python_code = python_path.read_text()
    assert not re.search(r"docs\.opendp\.org/en/[^O{]", python_code)


def test_make_column_config_block_for_unrecognized():
    with pytest.raises(Exception, match=r"Unrecognized statistic"):
        make_column_config_block(
            name="HW GRADE",
            statistic_name=StatisticName("Bad AnalysisType!"),
            lower_bound=0,
            upper_bound=100,
            bin_count=10,
        )


def test_make_column_config_block_for_mean():
    assert (
        make_column_config_block(
            name="HW GRADE",
            statistic_name=mean.name,
            lower_bound=0,
            upper_bound=100,
            bin_count=10,
        ).strip()
        == f"""# See the OpenDP Library docs for more on making private means:
# https://docs.opendp.org/en/v{opendp_version}/getting-started/tabular-data/essential-statistics.html#Mean

hw_grade_expr = pl.col('HW GRADE').dp.mean((0, 100))"""
    )


def test_make_column_config_block_for_median():
    assert (
        make_column_config_block(
            name="HW GRADE",
            statistic_name=median.name,
            lower_bound=0,
            upper_bound=100,
            bin_count=20,
        ).strip()
        == f"""# See the OpenDP Library docs for more on making private medians and quantiles:
# https://docs.opendp.org/en/v{opendp_version}/getting-started/tabular-data/essential-statistics.html#Median

hw_grade_expr = (
    pl.col('HW GRADE').dp.quantile(
        0.5, make_cut_points(0, 100, bin_count=20)
    )
    # Or use "dp.median" which provides 0.5 implicitly.
)"""  # noqa: B950 (too long!)
    )


def test_make_column_config_block_for_histogram():
    assert (
        make_column_config_block(
            name="HW GRADE",
            statistic_name=histogram.name,
            lower_bound=0,
            upper_bound=100,
            bin_count=10,
        ).strip()
        == f"""# See the OpenDP Library docs for more on making private histograms:
# https://docs.opendp.org/en/v{opendp_version}/getting-started/tabular-data/grouping.html

# Use the public information to make cut points for 'HW GRADE':
hw_grade_cut_points = make_cut_points(
    lower_bound=0,
    upper_bound=100,
    bin_count=10,
)

# Use these cut points to add a new binned column to the table:
hw_grade_bin_expr = (
    pl.col('HW GRADE')
    .cut(hw_grade_cut_points)  # Use "left_closed=True" to switch endpoint inclusion.
    .alias('hw_grade_bin')  # Give the new column a name.
    .cast(pl.String)
)"""
    )


abc_path = str((package_root.parent / "tests/fixtures/abc.csv").absolute())


def number_lines(text: str):
    return "\n".join(
        f"# {i}:\n{line}" if line and not i % 10 else line
        for (i, line) in enumerate(text.splitlines())
    )


histogram_plan_column = AnalysisPlanColumn(
    statistic_name=histogram.name,
    lower_bound=5,
    upper_bound=15,
    bin_count=20,
    weight=4,
)
mean_plan_column = AnalysisPlanColumn(
    statistic_name=mean.name,
    lower_bound=5,
    upper_bound=15,
    bin_count=0,  # Unused
    weight=4,
)
median_plan_column = AnalysisPlanColumn(
    statistic_name=median.name,
    lower_bound=5,
    upper_bound=15,
    bin_count=10,
    weight=4,
)


def id_for_plan(plan: AnalysisPlan):
    return re.sub(r"\W+", "_", str(plan))  # For selection with "pytest -k substring"


plans_all_combos = [
    AnalysisPlan(
        product=product,
        groups=groups,
        analysis_columns=columns,
        schema_columns={k: pl.Float32() for k in columns.keys()},
        contributions=contributions,
        contributions_entity="Family",
        path=abc_path,
        epsilon=1,
        max_rows=100_000,
    )
    for product in Product
    for contributions in [1, 10]
    for groups in [
        {},  # No groups
        {"1A": []},  # Grouped, but no public keys
        {"1A": ["expected", "values"]},  # Grouped with keys
    ]
    for columns in [
        # Single:
        {ColumnName("2B"): [histogram_plan_column]},
        {ColumnName("2B"): [mean_plan_column]},
        {ColumnName("2B"): [median_plan_column]},
        # Multiple:
        {
            ColumnName("2B"): [histogram_plan_column],
            ColumnName("3C"): [mean_plan_column],
            ColumnName("4D"): [median_plan_column],
        },
    ]
]


# The matrix is very redundant! A subsample is sufficient,
# but make sure it's relatively prime so we have coverage.
mod = 7
assert len(plans_all_combos) % mod != 0
plans = [plan for i, plan in enumerate(plans_all_combos) if i % mod == 0]


expected_urls = [
    "https://docs.opendp.org/",
    "https://github.com/opendp/dp-wizard",
    "https://docs.opendp.org/en/v0.14.2/api/python/opendp.extras.polars.html#opendp.extras.polars.LazyFrameQuery.summarize",
    "https://docs.opendp.org/en/v0.14.2/api/python/opendp.extras.mbi.html#opendp.extras.mbi.ContingencyTable.synthesize",
    "https://docs.opendp.org/en/v0.14.2/api/python/opendp.extras.mbi.html#opendp.extras.mbi.ContingencyTable.project_melted",
]


@pytest.mark.parametrize("url", [url.split("#")[0] for url in expected_urls])
def test_urls_work(url):
    # TODO: Check if anchors are present.
    # https://github.com/opendp/dp-wizard/issues/627
    response = requests.head(url)
    assert response.status_code == 200


@pytest.mark.parametrize(
    "analysis,values", [(mean, [-4, 6]), (median, [-8, -3]), (histogram, [1, 6])]
)
def test_grouped_plot_limits(analysis, values):
    import matplotlib.pyplot as plt

    from dp_wizard.utils.shared.plots import plot_bars

    plan = next(
        p for p in plans_all_combos if p.product == Product.STATISTICS and p.groups
    )
    generator = NotebookGenerator(plan, "")
    output = analysis.make_output(generator, "income", "accuracy", "stats")
    stats = pl.DataFrame({"region": ["A", "B"], "income": values})
    exec(
        output,
        dict(
            plot_bars=plot_bars,
            stats=stats,
            groups=list(plan.groups),
            contributions=1,
            accuracy=2,
        ),
    )
    ax = plt.gca()
    plt.close(ax.figure)
    assert [bar.get_height() for bar in ax.patches] == values
    low, high = ax.get_ylim()
    if analysis == histogram:
        assert low == 0  # A count's error bar can extend below zero.
    else:
        assert low <= min(values) and high >= max(0, max(values))


@pytest.mark.parametrize(
    "values,positions,heights",
    [
        ([float("inf"), 0.0, float("-inf"), -4.0], [1, 3], [0.0, -4.0]),
        ([float("nan"), float("inf")], [], []),
    ],
)
def test_plot_marks_nonfinite_estimates(values, positions, heights):
    import matplotlib.pyplot as plt

    from dp_wizard.utils.shared.plots import plot_bars

    groups = list("ABCD"[: len(values)])
    plot_bars(
        pl.DataFrame({"group": groups, "mean": values}), "Means", allow_negative=True
    )
    ax = plt.gca()
    plt.close(ax.figure)
    assert [bar.get_height() for bar in ax.patches] == heights
    assert [bar.get_center()[0] for bar in ax.patches] == pytest.approx(positions)
    assert [tick.get_text() for tick in ax.get_xticklabels()] == [
        label if i in positions else f"{label}\n(no finite estimate)"
        for i, label in enumerate(groups)
    ]


def test_plot_dollar_ranges():
    from io import StringIO
    from xml.etree import ElementTree

    import matplotlib.pyplot as plt

    from dp_wizard.utils.shared.plots import plot_bars

    title = "Income $0 to $30"
    groups = ["$10 to $20", "$20 to $30"]
    svg = StringIO()
    with plt.rc_context({"svg.fonttype": "none"}):
        plot_bars(pl.DataFrame({"group": groups, "count": [3, 5]}), title)
        plt.savefig(svg, format="svg")
        plt.close()

    # The original labels survive in SVG comments even when rendered as math.
    labels = {
        node.text
        for node in ElementTree.fromstring(svg.getvalue()).iterfind(".//{*}text")
    }
    assert {title, *groups} <= labels


@pytest.mark.parametrize("plan", plans, ids=id_for_plan)
def test_make_notebook(plan):
    notebook_py = NotebookGenerator(plan, "Note goes here!").make_py(reformat=True)
    assert "# pragma: no cover" not in notebook_py
    print(number_lines(notebook_py))
    globals = {}
    exec(notebook_py, globals)

    # Close plots to avoid this warning:
    # > RuntimeWarning: More than 20 figures have been opened.
    # > Figures created through the pyplot interface (`matplotlib.pyplot.figure`)
    # > are retained until explicitly closed and may consume too much memory.
    import matplotlib.pyplot as plt

    plt.close("all")

    match plan.product:
        case Product.SYNTHETIC_DATA:
            context_global = "synth_context"
        case Product.STATISTICS:
            context_global = "stats_context"
        case _:  # pragma: no cover
            raise ValueError(plan.product)
    assert isinstance(globals[context_global], dp.Context)

    notebook_dict = convert_to_notebook(notebook_py, "Title placeholder")
    notebook_html = convert_from_notebook(notebook_dict)
    # Parsing HTML with an RE is usually not the right solution,
    # but since these are generated from the markdown,
    # BeautifulSoup seems like overkill.
    urls = set(re.findall(r'<a[^>]+href="(http[^"]+)[^>]+>', notebook_html))
    assert urls <= set(expected_urls)

    assert "tags=" not in notebook_html, "Missing '# +' in jupytext source?"
    assert set(re.findall(r"celltag_\w+", notebook_html)) == {
        "celltag_tutorial",
        "celltag_postprocessing",
    }, "Typo in tag?"


@pytest.mark.parametrize("plan", plans, ids=id_for_plan)
def test_make_script(plan):
    script = ScriptGenerator(plan, "Note goes here!").make_py(reformat=True)
    print(number_lines(script))

    # Make sure jupytext formatting doesn't bleed into the script.
    # https://jupytext.readthedocs.io/en/latest/formats-scripts.html#the-light-format
    assert "# -" not in script
    assert "# +" not in script
    assert "tags=" not in script
    assert "# pragma: no cover" not in script

    with NamedTemporaryFile(mode="w") as fp:
        fp.write(script)
        fp.flush()

        result = subprocess.run(
            ["python", fp.name, "--csv", abc_path], capture_output=True
        )
        assert result.returncode == 0


def test_tsv():
    path = Path(__file__).parent.parent / "fixtures/fake.tsv"

    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups={},
        analysis_columns={
            ColumnName("class year"): [
                AnalysisPlanColumn(
                    mean.name,
                    lower_bound=0,
                    upper_bound=100000,
                    bin_count=0,
                    weight=1,
                )
            ]
        },
        schema_columns={
            ColumnName("class year"): pl.Int32(),
        },
        contributions=1,
        contributions_entity="Family",
        path=str(path),
        epsilon=1,
        max_rows=1000,
    )
    notebook_py = NotebookGenerator(plan, "Note goes here!").make_py()
    print(number_lines(notebook_py))
    globals = {}
    exec(notebook_py, globals)


def test_pums():
    path = Path(__file__).parent.parent / "fixtures/pums_1000.csv"

    # The "income" field looks like integers in the first rows,
    # but farther down there are floats.
    assert CsvInfo(path).get_schema()[ColumnName("income")] == pl.Float64

    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups={},
        analysis_columns={
            ColumnName("income"): [
                AnalysisPlanColumn(
                    mean.name,
                    lower_bound=0,
                    upper_bound=100000,
                    bin_count=0,
                    weight=1,
                )
            ]
        },
        schema_columns={
            ColumnName("income"): pl.Int32(),
        },
        contributions=1,
        contributions_entity="Family",
        path=str(path),
        epsilon=1,
        max_rows=1000,
    )
    notebook_py = NotebookGenerator(plan, "Note goes here!").make_py()
    print(number_lines(notebook_py))
    globals = {}
    exec(notebook_py, globals)


@pytest.mark.parametrize("plan", plans, ids=id_for_plan)
def test_analysis_plan_yaml(plan):
    # TODO: Support round trips.
    plan.serialize()
