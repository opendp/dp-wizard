import sys

import polars as pl
import pytest

from dp_wizard.types import Product
from dp_wizard.utils.code_generators import AnalysisPlan, AnalysisPlanColumn
from dp_wizard.utils.code_generators.analyses import histogram, mean, median
from dp_wizard.utils.code_generators.notebook_generator import NotebookGenerator
from dp_wizard.utils.code_generators.script_generator import ScriptGenerator
from dp_wizard.utils.dp_helper import make_accuracy_histogram
from dp_wizard.utils.shared.bins import make_cut_points


def make_plan(tmp_path, columns, groups=()):
    path = tmp_path / "data.csv"
    data = pl.DataFrame(
        {name: [float(i)] * 100 for i, name in enumerate(columns)}
    ).with_columns(pl.lit("one").alias(name) for name in groups)
    data.write_csv(path)
    return AnalysisPlan(
        product=Product.STATISTICS,
        path=str(path),
        contributions=1,
        contributions_entity="person",
        epsilon=1.0,
        max_rows=100,
        groups={name: [] for name in groups},
        analysis_columns={
            name: [AnalysisPlanColumn(stat.name, 0, 10, 5, 1)]
            for name, stat in columns.items()
        },
        schema_columns=data.schema,
    )


@pytest.mark.parametrize("generator", [ScriptGenerator, NotebookGenerator])
@pytest.mark.parametrize(
    "columns",
    [
        {"hw number": mean, "hw-number": median, "hw_number_2": mean},
        {"^income$": mean, "income": median, "*": median, "_income__source": mean},
    ],
)
def test_distinct_column_releases(tmp_path, monkeypatch, generator, columns):
    plan = make_plan(tmp_path, columns)
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    monkeypatch.setattr(
        "dp_wizard.utils.code_generators.notebook_generator.config_root", tmp_path
    )
    namespace = {"__name__": "__main__"}
    exec(generator(plan, "").make_py(), namespace)
    results = [v for k, v in namespace.items() if k.endswith("_stats")]
    assert [df.columns for df in results] == [[name] for name in columns]
    # An intermediate column must not replace another input like _income__source.
    inputs = {
        v.meta.root_names()[0] for k, v in namespace.items() if k.endswith("_expr")
    }
    assert len(inputs) == len(columns)
    if generator is NotebookGenerator:
        # Compare the report to the same releases, not to expected noisy values.
        assert namespace["flat_report"] == {
            f"{name}: {stat.name.lower()}": df.item()
            for (name, stat), df in zip(columns.items(), results)
        }


def test_star_mean_with_public_groups(tmp_path, monkeypatch):
    plan = make_plan(tmp_path, {"*": mean}, groups=("region",))
    plan.groups["region"] = ["one"]
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    (result,) = [v for k, v in namespace.items() if k.endswith("_stats")]
    assert result.columns[0] == "region"
    assert result.columns[-1] == "*"


@pytest.mark.parametrize("stat", [mean, median, histogram])
@pytest.mark.parametrize("keys", [[], ["one"]], ids=["inferred", "public"])
def test_literal_group_headers(tmp_path, monkeypatch, capsys, stat, keys):
    # The first temporary name is already a real group in the CSV.
    groups = ("^region$", "*", "_group_0")
    plan = make_plan(tmp_path, {"region": stat}, groups=groups)
    for name in groups:
        plan.groups[name] = keys
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    result = namespace["region_stats"]
    assert [name for name in result.columns if name in groups] == list(groups)
    assert "(grouped by ^region$/*/_group_0)" in capsys.readouterr().out
    assert list(plan.groups) == list(groups)


@pytest.mark.parametrize("name", ["age", "*", "^age$"])
@pytest.mark.parametrize("stat", [mean, median])
def test_same_measure_and_group(tmp_path, monkeypatch, name, stat):
    label = f"{name} ({stat.name.lower()})"
    plan = make_plan(tmp_path, {name: stat}, groups=(label,))
    plan.groups = {name: [0.0], label: ["one"]}
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    (result,) = [v for k, v in namespace.items() if k.endswith("_stats")]
    assert result.columns == [name, label, "len", f"{label}_"]


def test_distinct_bin_columns(tmp_path, monkeypatch):
    columns = {
        "Make": histogram,  # Must not shadow make_cut_points.
        "Score": histogram,
        "score": histogram,
        "score_bin": mean,
    }
    plan = make_plan(tmp_path, columns)
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    results = [v for k, v in namespace.items() if k.endswith("_stats")]
    *histograms, last = results
    assert last.columns == ["score_bin"]
    assert len({df.columns[0] for df in histograms}) == 3
    for result, name in zip(histograms, columns):
        column = result.columns[0]
        assert column not in columns
        assert namespace[f"{column}_expr"].meta.root_names() == [name]


@pytest.mark.parametrize("name", ["^income$", "*"])
def test_histogram_uses_literal_header(name):
    data = pl.DataFrame({name: [2], "income": [95]})
    code = histogram.make_column_config_block(name, 0, 100, 2, identifier="amount")
    namespace = {"pl": pl, "make_cut_points": make_cut_points}
    exec(code, namespace)
    # Check the bin before noise is added to the counts.
    assert data.select(namespace["amount_bin_expr"]).item() == "(0, 50]"


def test_histogram_preview_with_star_header():
    data = pl.LazyFrame({"*": [2], "income": [95]})
    # Selecting both columns would produce two expressions named "bin".
    make_accuracy_histogram(data, "*", 1, 0, 100, 2, 1, 1.0)


def test_histogram_group_named_count(tmp_path, monkeypatch):
    plan = make_plan(tmp_path, {"age": histogram}, groups=("count", "count_"))
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    namespace = {"__name__": "__main__"}
    exec(ScriptGenerator(plan, "").make_py(), namespace)
    columns = namespace["age_stats"].columns
    assert columns[:-1] == ["age_bin", "count", "count_"]
    assert columns[-1] not in plan.groups


@pytest.mark.parametrize(
    "stat,label", [(mean, "means"), (median, "medians"), (histogram, "counts")]
)
def test_literal_column_label(tmp_path, monkeypatch, capsys, stat, label):
    import matplotlib.pyplot as plt

    name = "Worker's income {2025}"
    plan = make_plan(tmp_path, {name: stat}, groups=("region",))
    plan.groups["region"] = ["one"]
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    monkeypatch.setattr(
        "dp_wizard.utils.code_generators.notebook_generator.config_root", tmp_path
    )
    expected = f"DP {label} for {name}"
    exec(ScriptGenerator(plan, "").make_py(), {"__name__": "__main__"})
    assert expected in capsys.readouterr().out

    exec(NotebookGenerator(plan, "").make_py(), {})
    ax = plt.gca()
    plt.close(ax.figure)
    assert ax.get_title().startswith(expected)


@pytest.mark.parametrize("generator", [ScriptGenerator, NotebookGenerator])
@pytest.mark.parametrize(
    "value, group, count",
    [
        ("len", "len_", "len__"),
        ("len_", "len", "len__"),
        ("*", "^site$", "len"),
        ("^income$", "*", "len"),
        ("*", "*_", "len"),
        ("len", "*", "len_"),
    ],
)
def test_synthetic_headers(tmp_path, monkeypatch, generator, value, group, count):
    import matplotlib.pyplot as plt

    plan = make_plan(tmp_path, {value: histogram}, [group])
    plan.product = Product.SYNTHETIC_DATA
    plan.groups[group] = ["one"]
    monkeypatch.setattr(sys, "argv", ["analysis.py", "--csv", plan.path])
    monkeypatch.setattr(
        "dp_wizard.utils.code_generators.notebook_generator.config_root", tmp_path
    )
    namespace = {"__name__": "__main__"}
    try:
        exec(generator(plan, "").make_py(), namespace)
        assert namespace["synthetic_data"].columns == [value, group]
        assert namespace["contingency_table_melted"].columns == [value, group, count]
    finally:
        plt.close("all")
