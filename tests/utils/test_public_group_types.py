import matplotlib.pyplot as plt
import pytest

from dp_wizard.types import ColumnName, CsvInfo, Product
from dp_wizard.utils.code_generators import AnalysisPlan, AnalysisPlanColumn
from dp_wizard.utils.code_generators.analyses import mean, median
from dp_wizard.utils.code_generators.notebook_generator import NotebookGenerator
from dp_wizard.utils.csv_helper import convert_text


@pytest.mark.parametrize("statistic", [mean.name, median.name])
@pytest.mark.parametrize(
    ("first", "last", "keys"),
    [("1", "1.5", "1,1.5"), ("1", "senior", "1,senior"), ("", "2", "1,2")],
)
def test_public_group_type_beyond_csv_sample(tmp_path, statistic, first, last, keys):
    # Only the row after the default 100-row sample reveals the group type.
    path = tmp_path / "grades.csv"
    path.write_text("grade,year\n" + f"65.0,{first}\n" * 100 + f"65.0,{last}\n")
    schema = CsvInfo(path).get_schema()
    year = ColumnName("year")
    years = convert_text(keys, schema[year])
    plan = AnalysisPlan(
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
    namespace = {}
    try:
        exec(NotebookGenerator(plan, "").make_py(reformat=True), namespace)
        groups = namespace["grade_stats"]["year"]
        assert groups.dtype == schema[year]
        assert sorted(groups.to_list()) == sorted(years)
    finally:
        plt.close("all")
