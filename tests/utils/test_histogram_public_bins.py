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


def test_generated_histogram_keeps_public_bins(tmp_path):
    path = tmp_path / "grades.csv"
    data = pl.DataFrame({"grade": [1.0, 3.0]})
    data.write_csv(path)
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        groups={},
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
        exec(NotebookGenerator(plan, "").make_py(reformat=True), namespace)
        counts = namespace["grade_stats"]
        assert counts.height == len(PUBLIC_BINS)
        assert set(counts["grade_bin"]) == PUBLIC_BINS
    finally:
        plt.close("all")
