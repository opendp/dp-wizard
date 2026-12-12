from shiny.ui import tags

from dp_wizard.shiny.components.icons import (
    budget_icon,
    columns_icon,
    data_source_icon,
    groups_icon,
    product_icon,
    unit_of_protection_icon,
)
from dp_wizard.types import AppState

_css = "display: block; padding: 0 1em 1em 1em;"


def dataset_summary(state: AppState):  # pragma: no cover
    sources = []
    if state.private_path():
        sources.append("Private Data")
    if state.public_path():
        sources.append("Public Data")

    contributions = state.contributions()
    entity = state.contributions_entity()
    s = "s" if contributions > 1 else ""
    unit_of_protection = f"{contributions} row{s} / {entity}"

    product = state.product()

    return tags.small(
        data_source_icon,
        f"Data Source: {', '.join(sources)}; ",
        unit_of_protection_icon,
        f"Unit of Protection: {unit_of_protection}; ",
        product_icon,
        f"Product: {product}.",
        style=_css,
    )


def analysis_summary(state: AppState, *, delta: float | None = None):
    columns = (
        ", ".join(
            f"{statistic_name} of {column}"
            for column, statistic_name in state.statistic_names().items()
        )
        or "None"
    )
    groups = ", ".join(state.group_column_names()) or "None"
    budget = f"{state.epsilon()} epsilon"
    if delta is not None:
        budget += f", {delta} delta"

    return tags.small(
        columns_icon,
        f"Columns: {columns}; ",
        groups_icon,
        f"Groups: {groups}; ",
        budget_icon,
        f"Privacy Budget: {budget}.",
        style=_css,
    )
