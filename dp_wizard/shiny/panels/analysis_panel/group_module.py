import polars as pl
from shiny import Inputs, Outputs, Session, module, reactive, render, ui

from dp_wizard.shiny.components.icons import column_config_icon
from dp_wizard.shiny.components.outputs import only_for_screenreader
from dp_wizard.types import ColumnName
from dp_wizard.utils.csv_helper import convert_text


@module.ui
def group_ui():  # pragma: no cover
    return ui.card(
        ui.card_header(
            column_config_icon, ui.output_text("group_card_header", inline=True)
        ),
        ui.output_ui("group_keys_ui"),
    )


@module.server
def group_server(
    input: Inputs,
    output: Outputs,
    session: Session,
    name: ColumnName,
    group_keys: reactive.Value[dict[ColumnName, list[str | float]]],
    schema: dict[ColumnName, pl.DataType],
):  # pragma: no cover

    @reactive.effect
    @reactive.event(input.group_keys)
    def _set_group_keys():
        cleaned = convert_text(input.group_keys(), schema[name])
        group_keys.set({**group_keys(), name: cleaned})

    @render.text
    def group_card_header():
        return f"{name} values"

    @render.ui
    def group_keys_ui():
        match pl_datatype := schema[name]:
            case pl.String:
                datatype = "String"
            case pl.Int64:
                datatype = "Integer"
            case pl.Float64:
                datatype = "Floating point"
            case pl.Boolean:
                datatype = "True/False"
            case _:
                datatype = str(pl_datatype)
        # Restore keys on mount. Editing a different column should not reset this input.
        with reactive.isolate():
            saved = group_keys().get(name, [])
        return [
            ui.markdown(
                f"""
                Provide public values for `{name}`, one per line.
                Text-only synthesis requires these values.
                For grouped statistics you can leave the list blank, in which
                case rare values may be excluded to protect privacy.
                """
            ),
            ui.input_text_area(
                "group_keys",
                only_for_screenreader(f"Known values for `{name}`, one per line"),
                "\n".join(str(value) for value in saved),
                rows=5,
                update_on="blur",
                placeholder=f"{datatype} values, one per line",
            ),
        ]
