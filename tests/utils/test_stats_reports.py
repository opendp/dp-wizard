import csv

from dp_wizard.utils.code_generators import DefaultsTemplate
from dp_wizard.utils.code_generators.notebook_generator import root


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
        DefaultsTemplate("stats_reports", root)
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
