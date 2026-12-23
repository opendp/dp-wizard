import csv
import random
import re
from pathlib import Path
from typing import NamedTuple

import polars as pl

from dp_wizard.types import ColumnId, ColumnLabel, ColumnName, CsvInfo


def convert_text(text: str, target_type: pl.DataType) -> list[str | float]:
    """
    >>> convert_text("\\n\\n before\\n \\nand, after \\n\\n", pl.String)
    ['before', 'and', 'after']

    >>> convert_text("-1,0,1,3.14159", pl.Int32)
    [-1, 0, 1]

    >>> convert_text("-1.1,0,1.1,foobar", pl.Float32)
    [-1.1, 0.0, 1.1]
    """
    if target_type.is_float():
        convert = float
    elif target_type.is_integer():
        convert = int
    elif target_type == pl.Boolean:
        convert = bool
    elif target_type == pl.String:
        convert = str
    else:
        raise Exception(f"Unexpected type: {target_type}")  # pragma: no cover

    def safe_convert(value: str) -> str | float | bool | None:
        try:
            new = convert(value)
        except ValueError:
            new = None
        return new

    clean_lines = [
        clean_line for line in re.split(r"[\n,]", text) if (clean_line := line.strip())
    ]

    converted_lines = [
        converted_line
        for line in clean_lines
        if (converted_line := safe_convert(line)) is not None
    ]
    return converted_lines


class CsvSchemaMismatch(NamedTuple):
    just_public: set[ColumnName]
    just_private: set[ColumnName]
    different_types: set[ColumnName]


def get_csv_schema_mismatch(
    public_path: Path, private_path: Path
) -> CsvSchemaMismatch | None:
    public = CsvInfo(public_path).get_schema()
    private = CsvInfo(private_path).get_schema()
    shared = public.keys() & private.keys()
    mismatch = CsvSchemaMismatch(
        just_public=public.keys() - private.keys(),
        just_private=private.keys() - public.keys(),
        different_types={name for name in shared if public[name] != private[name]},
    )
    return mismatch if any(mismatch) else None


def get_csv_row_count(path: Path) -> int:
    lf = pl.scan_csv(path, ignore_errors=True)
    return lf.select(pl.len()).collect().item()


def id_labels_dict_from_schema(
    schema: dict[ColumnName, pl.DataType],
) -> dict[ColumnId, ColumnLabel]:
    """
    >>> id_labels_dict_from_schema(pl.Schema({"abc": pl.Int32()}))
    {'...': '1: abc'}
    """
    return {
        ColumnId(name): ColumnLabel(f"{i+1}: {name}")
        for i, name in enumerate(schema.keys())
    }


def id_names_dict_from_schema(
    schema: dict[ColumnName, pl.DataType],
) -> dict[ColumnId, ColumnName]:
    """
    >>> id_names_dict_from_schema(pl.Schema({"abc": pl.Int32()}))
    {'...': 'abc'}
    """
    return {ColumnId(name): ColumnName(name) for name in schema.keys()}


def make_demo_csv(path: Path, contributions: int) -> None:
    """
    >>> import tempfile
    >>> from pathlib import Path
    >>> import csv
    >>> with tempfile.NamedTemporaryFile() as temp:
    ...     make_demo_csv(Path(temp.name), 10)
    ...     with open(temp.name, newline="") as csv_handle:
    ...         reader = csv.DictReader(csv_handle)
    ...         reader.fieldnames
    ...         rows = list(reader)
    ...         rows[0].values()
    ...         rows[-1].values()
    ['student_id', 'class_year_str', 'hw_number', 'grade', 'self_assessment']
    dict_values(['1', 'sophomore', '1', '82', '0'])
    dict_values(['100', 'sophomore', '10', '78', '0'])
    """
    random.seed(0)  # So the mock data will be stable across runs.
    with path.open("w", newline="") as demo_csv_handle:
        fields = [
            "student_id",
            "class_year_str",
            "hw_number",
            "grade",
            "self_assessment",
        ]
        class_year_map = ["first year", "sophomore", "junior", "senior"]
        writer = csv.DictWriter(demo_csv_handle, fieldnames=fields)
        writer.writeheader()
        for student_id in range(1, 101):
            class_year = int(_clip(random.gauss(1, 1), 0, 3))
            for hw_number in range(1, contributions + 1):
                # Older students do slightly better in the class,
                # but each assignment gets harder.
                mean_grade = random.gauss(90, 5) + (class_year + 1) * 2 - hw_number
                grade = int(_clip(random.gauss(mean_grade, 5), 0, 100))
                self_assessment = 1 if grade > 90 and random.random() > 0.1 else 0
                writer.writerow(
                    {
                        "student_id": student_id,
                        "class_year_str": class_year_map[class_year],
                        "hw_number": hw_number,
                        "grade": grade,
                        "self_assessment": self_assessment,
                    }
                )


def _clip(n: float, lower_bound: float, upper_bound: float) -> float:
    """
    >>> _clip(-5, 0, 10)
    0
    >>> _clip(5, 0, 10)
    5
    >>> _clip(15, 0, 10)
    10
    """
    return max(min(n, upper_bound), lower_bound)
