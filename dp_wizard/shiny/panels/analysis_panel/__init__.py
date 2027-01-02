from math import pow
from pathlib import Path
from typing import Iterable

import polars as pl
from shiny import Inputs, Outputs, Session, reactive, render, ui

from dp_wizard import registry_url
from dp_wizard.shiny.components.icons import (
    budget_icon,
    columns_icon,
    groups_icon,
    simulation_icon,
)
from dp_wizard.shiny.components.inputs import log_slider
from dp_wizard.shiny.components.outputs import (
    code_sample,
    hide_if,
    nav_button,
    tutorial_box,
    warning_md_box,
)
from dp_wizard.shiny.components.summaries import dataset_summary
from dp_wizard.shiny.panels.analysis_panel.column_module import column_server, column_ui
from dp_wizard.shiny.panels.analysis_panel.group_module import group_server, group_ui
from dp_wizard.types import AppState, ColumnId, Product
from dp_wizard.utils.code_generators import make_privacy_loss_block
from dp_wizard.utils.constraints import MAX_EPSILON, MIN_EPSILON
from dp_wizard.utils.csv_helper import (
    get_csv_row_count,
    id_labels_dict_from_schema,
    id_names_dict_from_schema,
)


def analysis_ui():
    return ui.nav_panel(
        "Define Analysis",
        ui.output_ui("analysis_requirements_warning_ui"),
        ui.output_ui("analysis_release_warning_ui"),
        ui.output_ui("previous_summary_ui"),
        ui.layout_columns(
            _columns_card_ui(),
            _grouping_card_ui(),
            _privacy_card_ui(),
            _simulation_card_ui(),
            col_widths={
                "sm": [12, 12, 12, 12],  # 4 rows
                "md": [6, 6, 6, 6],  # 2 rows
                "xxl": [3, 3, 3, 3],  # 1 row
            },
        ),
        ui.output_ui("columns_ui"),
        ui.output_ui("groups_ui"),
        ui.output_ui("download_results_button_ui"),
        value="analysis_panel",
    )


def _columns_card_ui():
    return (
        ui.card(
            ui.card_header(columns_icon, "Columns"),
            ui.output_ui("select_columns_message_ui"),
            ui.input_selectize(
                "columns_selectize",
                "Columns",
                [],
                multiple=True,
            ),
            ui.output_ui("columns_selectize_tutorial_ui"),
        ),
    )


def _grouping_card_ui():
    return (
        ui.card(
            ui.card_header(groups_icon, "Grouping"),
            ui.output_ui("select_groups_message_ui"),
            ui.input_selectize(
                "groups_selectize",
                "Group by",
                [],
                multiple=True,
            ),
            ui.output_ui("groups_selectize_tutorial_ui"),
        ),
    )


def _privacy_card_ui():
    return (
        ui.card(
            ui.card_header(budget_icon, "Privacy Budget"),
            ui.output_ui("privacy_budget_message_ui"),
            log_slider(
                "log_epsilon_slider",
                lower_bound=MIN_EPSILON,
                upper_bound=MAX_EPSILON,
                lower_message="Better Privacy",
                upper_message="Better Accuracy",
            ),
            ui.output_ui("epsilon_ui"),
            ui.output_ui("privacy_loss_python_ui"),
        ),
    )


def _simulation_card_ui():
    return (
        ui.card(
            ui.card_header(simulation_icon, "Simulation"),
            ui.output_ui("simulation_card_ui"),
        ),
    )


def _cleanup_reactive_dict(
    reactive_dict: reactive.Value[dict], keys_to_keep: Iterable[str]
):  # pragma: no cover
    reactive_dict_copy = {**reactive_dict()}
    keys_to_del = set(reactive_dict_copy.keys()) - set(keys_to_keep)
    for key in keys_to_del:
        del reactive_dict_copy[key]
    reactive_dict.set(reactive_dict_copy)


def _trunc_pow(exponent) -> float:
    """
    The output should be roughly exponential,
    but should also be round numbers,
    so it doesn't seem too arbitrary to the user.
    >>> _trunc_pow(-1)
    0.1
    >>> _trunc_pow(-0.5)
    0.3
    >>> _trunc_pow(0)
    1.0
    >>> _trunc_pow(0.5)
    3.0
    >>> _trunc_pow(1)
    10.0
    """
    number = pow(10, exponent)
    return float(f"{number:.2g}" if abs(exponent) < 0.5 else f"{number:.1g}")


def analysis_server(
    input: Inputs,
    output: Outputs,
    session: Session,
    state: AppState,
):  # pragma: no cover
    # CLI options:
    is_demo_csv = state.is_demo_csv

    # Reactive bools:
    is_tutorial_mode = state.is_tutorial_mode
    is_dataset_selected = state.is_dataset_selected
    is_analysis_defined = state.is_analysis_defined
    is_released = state.is_released

    # Dataset choices:
    # initial_private_path = state.initial_private_path
    # private_path = state.private_path
    # initial_public_path = state.initial_private_path
    public_path = state.public_path
    contributions = state.contributions
    contributions_entity = state.contributions_entity
    max_rows = state.max_rows
    # initial_product = state.initial_product
    product = state.product

    # Analysis choices:
    csv_info = state.csv_info
    group_column_names = state.group_column_names
    epsilon = state.epsilon

    # Per-column choices:
    # (Note that these are all dicts, with the ColumnName as the key.)
    statistic_names = state.statistic_names
    lower_bounds = state.lower_bounds
    upper_bounds = state.upper_bounds
    bin_counts = state.bin_counts
    weights = state.weights
    analysis_errors = state.analysis_errors

    # Per-group choices:
    # (Again a dict, with ColumnName as the key.)
    group_keys = state.group_keys

    @reactive.effect
    def set_is_analysis_defined():
        if text_only_synthesis():
            names = group_column_names()
            schema = csv_info().get_schema()
            keys = group_keys()
            # Without a numeric column, the entire table comes from these domains.
            ready = bool(names) and all(
                schema.get(name) == pl.String
                and keys.get(name)
                and len(set(keys[name])) == len(keys[name])
                for name in names
            )
            is_analysis_defined.set(is_dataset_selected() and ready)
            return

        active_columns = weights().keys()
        at_least_one_active_column = len(active_columns) > 0
        # Just like the others, the analysis_errors() dict is not cleared
        # when a column is removed, so we need to compare against weights.
        no_errors = not any(
            is_error
            for column, is_error in analysis_errors().items()
            if column in active_columns
        )
        is_analysis_defined.set(
            is_dataset_selected() and at_least_one_active_column and no_errors
        )

    @reactive.effect
    def _update_columns():
        all_ids_labels = {
            # Cast to string for type checking.
            str(col_id): label
            for col_id, label in csv_ids_labels_calc().items()
        }
        ui.update_selectize(
            "groups_selectize",
            label=None,
            choices=all_ids_labels,
        )

        numeric_column_ids = {
            ColumnId(name) for name in csv_info().get_numeric_column_names()
        }
        numeric_ids_labels = {
            col_id: label
            for col_id, label in all_ids_labels.items()
            if col_id in numeric_column_ids
        }
        ui.update_selectize(
            "columns_selectize",
            label=None,
            choices=numeric_ids_labels,
        )

    @reactive.effect
    @reactive.event(input.groups_selectize)
    def _on_groups_change():
        group_ids_selected = input.groups_selectize()
        column_ids_to_names = csv_ids_names_calc()
        group_column_names.set([column_ids_to_names[id] for id in group_ids_selected])

    @render.ui
    def analysis_requirements_warning_ui():
        return hide_if(
            is_dataset_selected(),
            warning_md_box(
                """
                Please select your dataset on the previous tab
                before defining your analysis.
                """
            ),
        )

    @render.ui
    def analysis_release_warning_ui():
        return hide_if(
            not is_released(),
            warning_md_box(
                """
                After making a differentially private release,
                changes to the analysis will constitute a new release,
                and an additional epsilon spend.
                """
            ),
        )

    @reactive.calc
    def text_only_synthesis():
        return product() == Product.SYNTHETIC_DATA and not weights()

    @render.ui
    def previous_summary_ui():
        return dataset_summary(state)

    @render.ui
    def select_columns_message_ui():
        match product():
            case Product.STATISTICS:
                message = "Select numeric columns to calculate statistics on."
            case Product.SYNTHETIC_DATA:
                message = (
                    "Select numeric columns, or use only text columns from Grouping."
                )
        return ui.markdown(message)

    @render.ui
    def select_groups_message_ui():
        match product():
            case Product.STATISTICS:
                message = """
                Select columns to group by, or leave empty
                to calculate statistics across the entire dataset.

                Groups aren't applied to the previews on this page
                but will be used in the final release.
                """

            case Product.SYNTHETIC_DATA:
                message = """
                Select the text columns to include in the synthetic data.
                When using text columns alone, the Known values fields are required.
                List every possible value once, using only public information.
                Commas separate values.
                """
        return ui.markdown(message)

    @render.ui
    def privacy_budget_message_ui():
        return ui.markdown(
            f"""
            What is your privacy budget for this release?
            Many factors including the sensitivity of your data,
            the frequency of DP releases,
            and the regulatory landscape can be considered.
            Consider how your budget compares to that of
            <a href="{registry_url}"
                target="_blank">other projects</a>.
            """
        )

    @reactive.effect
    @reactive.event(input.columns_selectize)
    def _on_columns_change():
        column_ids_selected = input.columns_selectize()
        # We only clean up the weights, and everything else is left in place,
        # so if you restore a column, you see the original values.
        # (Except for weight, which goes back to the default.)
        _cleanup_reactive_dict(weights, column_ids_selected)

    @render.ui
    def groups_selectize_tutorial_ui():
        return tutorial_box(
            is_tutorial_mode(),
            """
            You can group numeric statistics by text columns.
            Synthetic data can also use text columns alone.
            """,
            is_demo_csv,
            """
            With `demo.csv` you can select `class_year_str`
            to group results by class year.
            """,
            responsive=False,
        )

    @render.ui
    def columns_selectize_tutorial_ui():
        return tutorial_box(
            is_tutorial_mode(),
            """
            For each column you select here, a panel will appear below
            where you can configure the analysis for the column.
            Note that with more columns selected,
            each column has a smaller share of the privacy budget,
            and the accuracy of results will decline.
            """,
            is_demo_csv,
            """
            Not all columns need analysis.
            With `demo.csv`, you could just select `grade`.
            """,
            responsive=False,
        )

    @render.ui
    def simulation_card_ui():
        help = (
            tutorial_box(
                is_tutorial_mode(),
                """
                Unlike the other settings on this page,
                this estimate **is not used** in the final calculation.

                Until you make a release, your data source will not be
                read except to determine the names of columns,
                but the number of rows does have implications for the
                accuracy which DP can provide with a given privacy budget.
                """,
                responsive=False,
            ),
        )
        if public_path():
            row_count_str = str(get_csv_row_count(Path(public_path())))
            return [
                ui.markdown(
                    f"""
                    Because you've provided public data,
                    it *will be read* to generate previews.

                    The confidence interval depends on the number of rows.
                    Your public data has {row_count_str} rows,
                    but if you believe the private data will be
                    much larger or smaller, please update.
                    """
                ),
                ui.input_select(
                    "row_count",
                    "Estimated Rows",
                    choices=[row_count_str, "100", "1000", "10000"],
                    selected=row_count_str,
                ),
                help,
            ]
        else:
            return [
                ui.markdown(
                    """
                    What is the approximate number of rows in the dataset?
                    This number is only used for the simulation
                    and not the final calculation.
                    """
                ),
                ui.input_select(
                    "row_count",
                    "Estimated Rows",
                    choices=["100", "1000", "10000"],
                    selected="100",
                ),
                help,
            ]

    @render.ui
    def columns_ui():
        column_ids = input.columns_selectize()
        column_ids_to_names = csv_ids_names_calc()
        for column_id in column_ids:
            column_server(
                column_id,
                product=product,
                public_path=public_path(),
                name=column_ids_to_names[column_id],
                contributions=contributions,
                contributions_entity=contributions_entity,
                epsilon=epsilon,
                row_count=int(input.row_count()),
                groups=group_column_names,
                statistic_names=statistic_names,
                analysis_errors=analysis_errors,
                lower_bounds=lower_bounds,
                upper_bounds=upper_bounds,
                bin_counts=bin_counts,
                weights=weights,
                is_tutorial_mode=is_tutorial_mode,
                is_demo_csv=is_demo_csv,
                is_single_column=len(column_ids) == 1,
            )
        return [column_ui(column_id) for column_id in column_ids]

    @render.ui
    def groups_ui():
        groups_ids = input.groups_selectize()
        groups_ids_to_names = csv_ids_names_calc()
        for group_id in groups_ids:
            group_server(
                group_id,
                name=groups_ids_to_names[group_id],
                group_keys=group_keys,
                schema=csv_info().get_schema(),
            )
        return [group_ui(group_id) for group_id in groups_ids]

    @reactive.calc
    def csv_ids_names_calc():
        return id_names_dict_from_schema(csv_info().get_schema())

    @reactive.calc
    def csv_ids_labels_calc():
        return id_labels_dict_from_schema(csv_info().get_schema())

    @reactive.effect
    @reactive.event(input.log_epsilon_slider)
    def _set_epsilon():
        epsilon.set(_trunc_pow(input.log_epsilon_slider()))

    @render.ui
    def epsilon_ui():
        e_value = epsilon()
        optional_warning = None
        if e_value >= 5:
            optional_warning = warning_md_box(
                """
                The use of a value this large is discouraged
                because high accuracy may compromise privacy.
                """
            )
        if e_value <= 0.2:
            optional_warning = ui.markdown(
                """
                Small values will better preserve privacy,
                but as a consequence, statistics will be less accurate.
                """
            )
        return [
            ui.markdown(f"Privacy Budget (Epsilon): {e_value}"),
            optional_warning,
            tutorial_box(
                is_tutorial_mode(),
                """
                If you set epsilon above one, you'll see that the distribution
                becomes less noisy, and the confidence intervals become smaller...
                but increased accuracy risks revealing personal information.
                """,
                responsive=False,
            ),
        ]

    @render.ui
    def privacy_loss_python_ui():
        return code_sample(
            "Privacy Loss",
            make_privacy_loss_block(
                pure=False, epsilon=epsilon(), max_rows=int(max_rows())
            ),
        )

    @reactive.effect
    @reactive.event(input.go_to_results)
    def go_to_results():
        ui.update_navs("top_level_nav", selected="results_panel")

    @render.ui
    def download_results_button_ui():
        is_enabled = is_analysis_defined()
        button = nav_button(
            "go_to_results", "Download Results", disabled=not is_enabled
        )

        if is_enabled:
            return button
        if text_only_synthesis():
            return [
                button,
                "Select a numeric column or choose text columns and enter "
                "each publicly known value once per column.",
            ]
        return [
            button,
            "Select one or more columns before proceeding.",
        ]
