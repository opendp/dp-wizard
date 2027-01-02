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


@pytest.mark.parametrize("statistic", [mean, median], ids=["mean", "median"])
@pytest.mark.parametrize(
    ("groups", "expected_methods"),
    [
        ({}, ["select", "query"]),
        ({"1A": []}, ["agg", "group_by", "query"]),
        ({"1A": ["expected", "values"]}, ["with_keys", "agg", "group_by", "query"]),
    ],
    ids=["ungrouped", "inferred-groups", "public-keys"],
)
def test_mean_and_median_queries_use_only_the_requested_grouping(
    statistic, groups, expected_methods
):
    import ast

    statistic_column = mean_plan_column if statistic is mean else median_plan_column
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups=groups,
        analysis_columns={ColumnName("2B"): [statistic_column]},
        schema_columns={ColumnName("2B"): pl.Float32()},
        contributions=1,
        contributions_entity="Family",
        path=abc_path,
        epsilon=1,
        max_rows=100_000,
    )
    block = statistic.make_query(
        NotebookGenerator(plan, "Note goes here!"), "values", "accuracy", "stats"
    )
    assignments = {
        target.id: node.value
        for node in ast.parse(block).body
        if isinstance(node, ast.Assign)
        for target in node.targets
        if isinstance(target, ast.Name)
    }
    assert ast.literal_eval(assignments["groups"]) == list(groups)
    query = assignments["values_query"]
    methods = []
    while isinstance(query, ast.Call) and isinstance(query.func, ast.Attribute):
        methods.append(query.func.attr)
        query = query.func.value
    assert methods == expected_methods


@pytest.mark.parametrize(
    ("groups", "value", "statistic"),
    [
        ({"len": [], "len_": []}, "score", mean_plan_column),
        ({"site": ["one"]}, "len", median_plan_column),
    ],
)
def test_grouped_count_preserves_csv_headers(
    tmp_path, monkeypatch, groups, value, statistic
):
    import sys

    data = pl.DataFrame({**{key: ["one"] for key in groups}, value: [10.0]})
    path = tmp_path / "data.csv"
    data.write_csv(path)
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        path=str(path),
        groups=groups,
        analysis_columns={value: [statistic]},
        schema_columns=data.schema,
        contributions=1,
        contributions_entity="person",
        epsilon=1,
        max_rows=100,
    )
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", str(path)])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    columns = namespace[f"{value}_stats"].columns
    assert columns[:-2] == list(groups)
    assert columns[-1] == value
    assert columns[-2] not in [*groups, value]


@pytest.mark.parametrize(
    "statistic", [mean_plan_column, median_plan_column], ids=["mean", "median"]
)
def test_grouped_statistics_emit_each_public_group_once(
    tmp_path, monkeypatch, statistic
):
    import sys

    data = pl.DataFrame({"year": ["first"], "site": ["east"], "score": [10.0]})
    path = tmp_path / "data.csv"
    data.write_csv(path)
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        path=str(path),
        groups={
            "year": ["first", "first", "senior", "senior", "senior"],
            "site": ["east", "west", "east", "west", "east"],
        },
        analysis_columns={"score": [statistic]},
        schema_columns=data.schema,
        contributions=1,
        contributions_entity="person",
        epsilon=1,
        max_rows=100,
    )
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", str(path)])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    groups = namespace["score_stats"].select("year", "site")
    assert sorted(groups.rows()) == [
        ("first", "east"),
        ("first", "west"),
        ("senior", "east"),
        ("senior", "west"),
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


@pytest.mark.parametrize("plan", plans, ids=id_for_plan)
def test_make_notebook(plan):
    notebook_py = NotebookGenerator(plan, "Note goes here!").make_py(reformat=True)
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
