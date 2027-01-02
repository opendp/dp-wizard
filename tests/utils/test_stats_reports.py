import csv

import polars as pl
import pytest

from dp_wizard.types import Product
from dp_wizard.utils.code_generators import (
    AnalysisPlan,
    AnalysisPlanColumn,
    DefaultsTemplate,
    notebook_generator,
)
from dp_wizard.utils.code_generators.analyses import histogram, mean, median
from dp_wizard.utils.shared.plots import df_to_columns


def test_stats_report_column_separator(tmp_path):
    outputs = {
        "income": {"mean": {"A: mean: B; 12": -4000}},
        "income: mean: A": {"mean": {"B; 12": 6000}},
        r"income:\ mean:\ A": {"mean": {"B; 12": 10}},
        r"C:\data": {"mean": 20},
        "": {"mean": 30},
    }
    path = tmp_path / "report.csv"
    report = (
        DefaultsTemplate("stats_reports", notebook_generator.root)
        .fill_expressions(OUTPUTS="outputs")
        .fill_values(CSV_REPORT_PATH=str(path))
        .finish()
    )
    exec(report, {"outputs": outputs})
    with path.open(newline="") as handle:
        assert list(csv.reader(handle)) == [
            ["income: mean: A: mean: B; 12", "-4000"],
            [r"income:\ mean:\ A: mean: B; 12", "6000"],
            [r"income:\\ mean:\\ A: mean: B; 12", "10"],
            [r"C:\data: mean", "20"],
            [": mean", "30"],
        ]


def test_histogram_last_does_not_group_scalar_results(tmp_path, monkeypatch):
    data = pl.DataFrame({"income": [4.0], "hours": [6.0], "age": [8.0]})
    path = tmp_path / "data.csv"
    data.write_csv(path)
    plan = AnalysisPlan(
        product=Product.STATISTICS,
        path=str(path),
        contributions=1,
        contributions_entity="person",
        epsilon=1.0,
        max_rows=100,
        groups={},
        analysis_columns={
            name: [AnalysisPlanColumn(stat.name, 0, 10, 5, 1)]
            for name, stat in zip(data.columns, [mean, median, histogram])
        },
        schema_columns=data.schema,
    )
    monkeypatch.setattr(notebook_generator, "config_root", tmp_path)
    namespace = {}
    exec(notebook_generator.NotebookGenerator(plan, "").make_py(), namespace)
    report = namespace["flat_report"]
    assert report["income: mean"] == namespace["income_stats"].item()
    assert report["hours: median"] == namespace["hours_stats"].item()


@pytest.mark.parametrize("stat", [mean, median])
def test_no_released_groups_are_distinct_from_zero(tmp_path, stat):
    path = tmp_path / "report.csv"
    output = stat.make_report_kv("score", 0.95, "score")
    report = (
        DefaultsTemplate("stats_reports", notebook_generator.root)
        .fill_expressions(OUTPUTS="{" + output + "}")
        .fill_values(CSV_REPORT_PATH=str(path))
        .finish()
    )
    released = pl.DataFrame({"site": ["A"], "len": [30], "score": [0.0]})
    key = f"score: {stat.name.lower()}"
    for frame, expected in [
        (released.clear(), [key, ""]),
        (released, [f"{key}: A; 30", "0.0"]),
    ]:
        exec(report, {"score_stats": frame, "df_to_columns": df_to_columns})
        with path.open(newline="") as handle:
            assert list(csv.reader(handle)) == [expected]
