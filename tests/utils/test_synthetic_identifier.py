import sys
from unittest.mock import ANY, patch

import matplotlib.pyplot as plt
import opendp.prelude as dp
import polars as pl
import pytest
from opendp.extras.polars import LazyFrameQuery

from dp_wizard.types import ColumnName, Product
from dp_wizard.utils.code_generators import AnalysisPlan, AnalysisPlanColumn
from dp_wizard.utils.code_generators.analyses import histogram
from dp_wizard.utils.code_generators.notebook_generator import NotebookGenerator
from dp_wizard.utils.code_generators.script_generator import ScriptGenerator
from dp_wizard.utils.csv_helper import make_demo_csv


@pytest.fixture
def plan(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "dp_wizard.utils.code_generators.notebook_generator.config_root", tmp_path
    )
    path = tmp_path / "demo.csv"
    make_demo_csv(path, 10)
    return AnalysisPlan(
        product=Product.SYNTHETIC_DATA,
        path=str(path),
        contributions=3,
        contributions_entity="student",
        epsilon=1.0,
        max_rows=1000,
        groups={
            ColumnName("class_year_str"): [
                "first year",
                "sophomore",
                "junior",
                "senior",
            ]
        },
        analysis_columns={
            ColumnName("grade"): [AnalysisPlanColumn(histogram.name, 0, 100, 5, 1)]
        },
        schema_columns=pl.read_csv(path).schema,
    )


@pytest.mark.parametrize("generator", [ScriptGenerator, NotebookGenerator])
def test_synthetic_identifier(plan, generator, monkeypatch):
    code = generator(plan, "").make_py(reformat=True)
    if generator is ScriptGenerator:
        monkeypatch.setattr(
            sys, "argv", ["synth.py", "--csv", plan.path, "--identifier", "student_id"]
        )
    else:
        code = code.replace("identifier = None", 'identifier = "student_id"')

    # Inspect the bound supplied to OpenDP. The released counts are noisy.
    truncate = LazyFrameQuery.truncate_per_group
    namespace = {"__name__": "__main__"}
    with (
        patch.object(dp, "unit_of", wraps=dp.unit_of) as unit,
        patch.object(
            LazyFrameQuery, "truncate_per_group", autospec=True, side_effect=truncate
        ) as calls,
    ):
        exec(code, namespace)
    plt.close("all")
    unit.assert_called_once_with(identifier="student_id", contributions=1)
    calls.assert_called_once_with(ANY, 3)
    assert set(namespace["contingency_table"].keys) == {"grade", "class_year_str"}
    assert namespace["synthetic_data"].columns == ["grade", "class_year_str"]
    assert namespace["contingency_table_melted"].columns == [
        "grade",
        "class_year_str",
        "len",
    ]


@pytest.mark.parametrize(
    "identifier", ["grade", "class_year_str", "missing", "*", "^student_id$", ""]
)
def test_invalid_identifier(plan, identifier, monkeypatch):
    # Exercise real selector-shaped headers, not just unknown columns.
    if identifier in ("*", "^student_id$"):
        pl.read_csv(plan.path).rename({"student_id": identifier}).write_csv(plan.path)
    monkeypatch.setattr(
        sys, "argv", ["synth.py", "--csv", plan.path, "--identifier", identifier]
    )
    with pytest.raises(ValueError, match="identifier"):
        exec(ScriptGenerator(plan, "").make_py(), {"__name__": "__main__"})
