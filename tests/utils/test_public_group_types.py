import sys
from unittest.mock import patch

import matplotlib.pyplot as plt
import opendp.prelude as dp
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from dp_wizard.types import ColumnName, CsvInfo, Product
from dp_wizard.utils.code_generators import AnalysisPlan, AnalysisPlanColumn
from dp_wizard.utils.code_generators.analyses import mean, median
from dp_wizard.utils.code_generators.notebook_generator import NotebookGenerator
from dp_wizard.utils.code_generators.script_generator import ScriptGenerator
from dp_wizard.utils.csv_helper import convert_text


def _grade_plan(path, statistic, keys):
    schema = CsvInfo(path).get_schema()
    year = ColumnName("year")
    years = convert_text(keys, schema[year]) if keys else []
    return AnalysisPlan(
        product=Product.STATISTICS,
        groups={year: years},
        analysis_columns={
            ColumnName("grade"): [
                AnalysisPlanColumn(
                    statistic_name=statistic,
                    lower_bound=50,
                    upper_bound=100,
                    bin_count=5,
                    weight=1,
                )
            ]
        },
        schema_columns=schema,
        contributions=1,
        contributions_entity="Individual",
        path=str(path),
        epsilon=1.0,
        max_rows=200,
    )


@pytest.mark.parametrize("statistic", [mean.name, median.name])
@pytest.mark.parametrize(
    ("first", "last", "keys"),
    [("1", "1.5", "1,1.5"), ("1", "senior", "1,senior"), ("", "2", "1,2")],
)
def test_public_group_type_beyond_csv_sample(tmp_path, statistic, first, last, keys):
    # Only the row after the default 100-row sample reveals the group type.
    path = tmp_path / "grades.csv"
    path.write_text("grade,year\n" + f"65.0,{first}\n" * 100 + f"65.0,{last}\n")
    plan = _grade_plan(path, statistic, keys)
    namespace = {}
    try:
        exec(NotebookGenerator(plan, "").make_py(reformat=True), namespace)
        groups = namespace["grade_stats"]["year"]
        assert groups.dtype == plan.schema_columns[ColumnName("year")]
        assert sorted(groups.to_list()) == sorted(plan.groups[ColumnName("year")])
    finally:
        plt.close("all")


@pytest.mark.parametrize(
    "keys, first, last",
    [("001,senior", "65,001", "91.5,001"), ("", "65,1", "65,senior")],
)
def test_script_reads_values_beyond_csv_sample(
    tmp_path, monkeypatch, keys, first, last
):
    preview = tmp_path / "preview.csv"
    preview.write_text("grade,year\n65,001\n65,senior\n")
    plan = _grade_plan(preview, mean.name, keys)
    path = tmp_path / "grades.csv"
    path.write_text("grade,year\n" + f"{first}\n" * 100 + f"{last}\n")
    monkeypatch.setattr(sys, "argv", ["stats.py", "--csv", str(path)])

    # Check the rows entering OpenDP, since noise can hide a missing value.
    with patch.object(dp.Context, "compositor", wraps=dp.Context.compositor) as build:
        try:
            exec(
                ScriptGenerator(plan, "").make_py(reformat=True),
                {"__name__": "__main__"},
            )
        finally:
            plt.close("all")
    actual = build.call_args.kwargs["data"].collect()
    # Only the public key type comes from the preview. Keep "001" intact.
    expected = pl.read_csv(
        path, infer_schema_length=None, schema_overrides={"year": pl.String}
    )
    assert_frame_equal(actual, expected)
