import matplotlib.pyplot as plt
import polars as pl
import pytest

from dp_wizard.types import ColumnName, Product
from dp_wizard.utils.code_generators import AnalysisPlan, AnalysisPlanColumn
from dp_wizard.utils.code_generators.analyses import histogram
from dp_wizard.utils.code_generators.notebook_generator import NotebookGenerator
from dp_wizard.utils.dp_helper import make_accuracy_histogram

PUBLIC_BINS = {"(-inf, 0]", "(0, 5]", "(5, 10]", "(10, inf]", None}


@pytest.mark.parametrize("values", [[1.0, 2.0], [6.0, None], [0.0, 5.0, 11.0]])
def test_preview_keeps_public_bin_layout(values):
    _, counts = make_accuracy_histogram(
        pl.LazyFrame({"grade": values}), "grade", 100, 0, 10, 2, 1, 1.0
    )
    assert counts.height == len(PUBLIC_BINS)
    assert set(counts["bin"]) == PUBLIC_BINS


@pytest.mark.parametrize(
    "years",
    [[], ["first", "senior"], ["first", "senior", "first"], [1, 2]],
)
def test_generated_histogram_keeps_public_bins(tmp_path, years):
    path = tmp_path / "grades.csv"
    data = pl.DataFrame({"grade": [1.0, 3.0]})
    if years:
        data = data.with_columns(pl.lit(years[0]).alias("year"))
    data.write_csv(path)
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups={ColumnName("year"): years} if years else {},
        analysis_columns={
            ColumnName("grade"): [
                AnalysisPlanColumn(
                    statistic_name=histogram.name,
                    lower_bound=0,
                    upper_bound=10,
                    bin_count=2,
                    weight=1,
                ),
            ],
        },
        schema_columns=data.schema,
        contributions=1,
        contributions_entity="Individual",
        path=str(path),
        epsilon=1.0,
        max_rows=100,
    )
    namespace = {}
    try:
        code = NotebookGenerator(plan, "").make_py(reformat=True)
        assert "invariant=" not in code
        exec(code, namespace)
        counts = namespace["grade_stats"]
        assert counts["count"].null_count() == 0
        if years:
            expected = {(b, y) for b in PUBLIC_BINS for y in years}
            assert counts.height == len(expected)
            assert set(counts.select("grade_bin", "year").rows()) == expected
        else:
            assert counts.height == len(PUBLIC_BINS)
            assert set(counts["grade_bin"]) == PUBLIC_BINS
    finally:
        plt.close("all")


def test_one_public_column_does_not_cover_an_unknown_group(tmp_path):
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups={ColumnName("year"): ["first", "senior"], ColumnName("site"): []},
        analysis_columns={},
        schema_columns={"year": pl.String(), "site": pl.String()},
        contributions=1,
        contributions_entity="Individual",
        path=str(tmp_path / "grades.csv"),
        epsilon=1.0,
        max_rows=100,
    )
    query = histogram.make_query(
        NotebookGenerator(plan, ""), "grade", "grade_accuracy", "grade_stats"
    )
    assert "make_bin_keys" not in query
    assert "with_keys" in query
