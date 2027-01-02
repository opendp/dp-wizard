import ast
import re
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace

import opendp.prelude as dp
import polars as pl
import pytest
import requests
from dp_wizard_templates.converters import convert_from_notebook, convert_to_notebook

from dp_wizard import opendp_version, package_root
from dp_wizard.shiny.components.summaries import analysis_summary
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


@pytest.mark.parametrize(
    ("product", "groups", "max_rows", "expected_delta"),
    [
        (Product.STATISTICS, {}, 1000, 0),
        (Product.STATISTICS, {"1A": ["expected", "values"]}, 1000, 0),
        (Product.STATISTICS, {"1A": []}, 1000, 1e-7),
        (Product.STATISTICS, {"1A": ["expected"], "3C": []}, 1000, 1e-7),
        (Product.STATISTICS, {"1A": []}, 200_000_000, 5e-9),
        (Product.SYNTHETIC_DATA, {"1A": []}, 1000, 0),
    ],
)
def test_reported_delta_matches_generated_code(
    product, groups, max_rows, expected_delta
):
    plan = AnalysisPlan(
        product=product,
        groups=groups,
        analysis_columns={ColumnName("2B"): [histogram_plan_column]},
        schema_columns={"1A": pl.String(), "2B": pl.Int32(), "3C": pl.String()},
        contributions=1,
        contributions_entity="Person",
        path=str(abc_path),
        epsilon=1,
        max_rows=max_rows,
    )
    for generator in (NotebookGenerator, ScriptGenerator):
        tree = ast.parse(generator(plan, "").make_py())
        (delta_expression,) = [
            keyword.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "loss_of"
            for keyword in node.keywords
            if keyword.arg == "delta"
        ]
        expected_expression = (
            f"1 / max(10000000.0, {max_rows})" if expected_delta else "0"
        )
        assert ast.unparse(delta_expression) == expected_expression

    assert f"- Privacy Budget (Delta) = {expected_delta}" in plan.get_note()
    state = SimpleNamespace(
        epsilon=lambda: 1, group_column_names=lambda: list(groups), statistic_names=dict
    )
    assert f"Privacy Budget: 1 epsilon, {expected_delta} delta." in str(
        analysis_summary(state, delta=plan.delta)
    )


@pytest.mark.parametrize("entity", ["individual", "household", "individual per period"])
@pytest.mark.parametrize("generator", [NotebookGenerator, ScriptGenerator])
def test_contribution_unit_in_titles(entity, generator, monkeypatch, capsys):
    import matplotlib.pyplot as plt

    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups={"1A": ["foo", "bar"]},
        analysis_columns={
            ColumnName("2B"): [histogram_plan_column],
            ColumnName("3C"): [mean_plan_column],
            ColumnName("4D"): [median_plan_column],
        },
        schema_columns=CsvInfo(Path(abc_path)).get_schema(),
        contributions=4,
        contributions_entity=entity,
        path=abc_path,
        epsilon=1,
        max_rows=1000,
    )
    monkeypatch.setattr("sys.argv", ["analysis.py", "--csv", abc_path])
    exec(generator(plan, "").make_py(), {"__name__": "__main__"})
    if generator is NotebookGenerator:
        titles = [plt.figure(n).axes[0].get_title() for n in plt.get_fignums()]
        plt.close("all")
    else:
        titles = capsys.readouterr().out.splitlines()

    expected = f"assuming 4 contributions per {entity}"
    assumptions = [title.partition(" (grouped by")[0] for title in titles]
    assert sum(line.endswith(expected) for line in assumptions) == 3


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
