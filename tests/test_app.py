from pathlib import Path

import pytest
from playwright.sync_api import Page, expect
from shiny.pytest import create_app_fixture
from shiny.run import ShinyAppProc

from dp_wizard import package_root
from dp_wizard.shiny.panels.results_panel.download_options import (
    DownloadOption,
    _download_options,
)

bp = "BREAKPOINT()".lower()
if bp in Path(__file__).read_text():
    raise Exception(  # pragma: no cover
        f"Instead of `{bp}`, use `page.pause()` in playwright tests. "
        "See https://playwright.dev/python/docs/debug"
        "#run-a-test-from-a-specific-breakpoint"
    )

local_app = create_app_fixture(package_root / "app.py")

test_apps = Path(__file__).parent / "apps"
demo_app = create_app_fixture(test_apps / "app_demo.py")
qa_app = create_app_fixture(test_apps / "app_qa.py")


def test_qa_app(page: Page, qa_app: ShinyAppProc):  # pragma: no cover
    page.goto(qa_app.url)

    page.locator("#max_rows").fill("10000")
    page.locator("#contributions").fill("10")
    page.get_by_role("button", name="Define Analysis").click()

    page.locator(".selectize-input").nth(0).click()
    page.get_by_text(": grade").click()
    page.get_by_label("Lower").fill("0")
    page.get_by_label("Upper").fill("10")

    page.get_by_role("button", name="Download Results").click()
    page.get_by_role("link", name="Notebook (.ipynb)").click()
    expect(page.get_by_text('raise Exception("qa_mode!")')).to_be_visible()


def test_local_app_validations(page: Page, local_app: ShinyAppProc):  # pragma: no cover
    pick_dataset_text = "How many rows of your data"
    perform_analysis_text = "Select numeric columns to calculate statistics on"
    download_results_text = "You can now make a differentially private release"

    # -- Select Dataset --
    page.goto(local_app.url)
    expect(page).to_have_title("DP Wizard")
    page.locator("#max_rows").fill("10000")
    page.locator("#contributions").fill("10")
    expect(page.get_by_text(pick_dataset_text)).to_be_visible()
    expect(page.get_by_text(perform_analysis_text)).not_to_be_visible()
    expect(page.get_by_text(download_results_text)).not_to_be_visible()
    page.locator("#contributions").fill("123")
    page.get_by_text("Code Sample: Unit of Protection").click()
    expect(page.get_by_text("123")).to_have_class("hljs-number")
    expect(page.locator(".shiny-output-error")).not_to_be_attached()

    # Button disabled until upload:
    define_analysis_button = page.get_by_role("button", name="Define Analysis")
    assert define_analysis_button.is_disabled()

    # Now upload:
    path = package_root.parent / "tests/fixtures/fake.tsv"
    page.get_by_label("Choose Public Data").set_input_files(path.resolve())

    # Toggle tutorial: (CSV should not clear!)
    page.locator("#tutorial_mode").click()

    # Check validation of contributions:
    # Playwright itself won't let us fill non-numbers in this field.
    # "assert define_analysis_button.is_enabled()" has spurious errors.
    # https://github.com/opendp/dp-wizard/issues/221
    page.locator("#contributions").fill("0")
    expect(
        page.get_by_text(
            "Rows per contributor should not be less than 1: "
            "This value is an upper bound on contributions."
        )
    ).to_be_visible()
    expected_error = (
        "Specify data source, unit of protection, "
        "and maximum row count before proceeding."
    )
    expect(page.get_by_text(expected_error)).to_be_visible()

    page.locator("#contributions").fill("2")
    expect(
        page.get_by_text("Rows per contributor should not be less than 1")
    ).not_to_be_visible()
    expect(page.get_by_text(expected_error)).not_to_be_visible()

    expect(page.locator(".shiny-output-error")).not_to_be_attached()

    # -- Define Analysis --
    define_analysis_button.click()
    expect(page.get_by_text(pick_dataset_text)).not_to_be_visible()
    expect(page.get_by_text(perform_analysis_text)).to_be_visible()
    expect(page.get_by_text(download_results_text)).not_to_be_visible()
    # Epsilon slider:
    expect(page.get_by_text("(Epsilon): 1.0")).to_be_visible()
    page.locator(".irs-bar").click()
    expect(page.get_by_text("(Epsilon): 0.3")).to_be_visible()
    page.locator(".irs-bar").click()
    expect(page.get_by_text("(Epsilon): 0.2")).to_be_visible()
    # Simulation
    expect(page.get_by_text("Because you've provided public data")).to_be_visible()

    # Button disabled until column selected:
    download_results_button = page.get_by_role("button", name="Download Results")
    assert download_results_button.is_disabled()

    # Currently the only change when the estimated rows changes is the plot,
    # but we could have the confidence interval in the text...
    page.get_by_label("Estimated Rows").select_option("1000")

    # Pick columns:
    page.locator(".selectize-input").nth(0).click()
    page.get_by_text(": grade").click()
    # Pick grouping:
    page.locator(".selectize-input").nth(1).click()
    page.get_by_text(": class year").nth(2).click()

    # Check that default is set correctly:
    # (Explicit "float()" because sometimes returns "10", sometimes "10.0".
    #  Weird, but not something to spend time on.)
    assert page.get_by_label("Upper").input_value() == ""

    # Input validation:
    page.get_by_label("Number of Bins").fill("-1")
    expect(page.get_by_text("Number should be a positive integer.")).to_be_visible()
    # Changing epsilon should not reset column details:
    page.locator(".irs-bar").click()
    expect(page.get_by_text("Number should be a positive integer.")).to_be_visible()
    page.get_by_label("Number of Bins").fill("10")

    page.get_by_label("Upper").fill("")
    expect(page.get_by_text("Upper bound is required")).to_be_visible()
    page.get_by_label("Upper").fill("nan")
    expect(page.get_by_text("Upper bound should be a number")).to_be_visible()
    page.get_by_label("Lower").fill("0")
    page.get_by_label("Upper").fill("-1")
    expect(
        page.get_by_text("Lower bound should be less than upper bound")
    ).to_be_visible()

    new_value = "20"
    page.get_by_label("Upper").fill(new_value)
    assert float(page.get_by_label("Upper").input_value()) == float(new_value)
    expect(page.get_by_text("The 95% confidence interval is ±60.4")).to_be_visible()
    page.get_by_text("Data Table").click()
    expect(
        page.get_by_text(f"({new_value}, inf]")
    ).to_be_visible()  # Because values are well above the bins.

    # Add a second column:
    page.locator(".selectize-input").nth(0).click()
    page.get_by_text(": hw-number").first.click()
    # Previous setting should not be cleared.
    expect(page.get_by_role("textbox", name="Upper Bound")).to_have_value("20")
    expect(page.locator(".shiny-output-error")).not_to_be_attached()

    # Switching products updates the guidance without clearing public group keys.
    keys = page.get_by_label("Known values for")
    hint = page.get_by_text("column null, even if you increase epsilon")
    expect(hint).not_to_be_visible()
    keys.fill("1\n2")
    page.get_by_role("tab", name="Select Dataset").click()
    page.get_by_label("DP Synthetic Data").click()
    define_analysis_button.click()
    expect(hint).to_be_visible()
    expect(keys).to_have_value("1\n2")

    # A separate test spends less time on parameter validation
    # and instead exercises all downloads.
    # Splitting the end-to-end tests minimizes the total time
    # to run tests in parallel.


@pytest.fixture(scope="session")
def browser_context_args(browser_context_args):
    # Resize browser narrower than default for screenshots.
    return {
        **browser_context_args,
        "viewport": {
            "width": 900,
            "height": 600,
        },
    }


@pytest.mark.parametrize(
    "download_option",
    _download_options.values(),
    ids=lambda opt: f"{opt.name}{opt.ext}",
)
def test_local_app_downloads(
    page: Page, local_app: ShinyAppProc, download_option: DownloadOption
):  # pragma: no cover

    def screenshot(page, name):
        from os import environ
        from shutil import copyfile
        from time import sleep

        from diffimg import diff
        from PIL import Image

        sleep(1)  # Might not be fully updated initially.

        def img_path(name, ext=""):
            return f"{package_root.parent}/docs/screenshots/{name}{ext}.png"

        tmp_path = img_path(name, ".tmp")
        new_path = img_path(name, ".new")
        diff_path = img_path(name, ".diff")
        old_path = img_path(name)

        page.screenshot(path=tmp_path, full_page=True)

        img = Image.open(tmp_path)
        img = img.quantize(colors=16)
        img.save(new_path, optimize=True)
        if environ.get("SCREENSHOTS"):
            copyfile(new_path, old_path)
        else:
            # TODO: When screenshot doesn't include timestamp, diff should be zero.
            # https://github.com/opendp/dp-wizard/issues/717
            assert (
                diff(new_path, old_path, diff_img_file=diff_path) < 0.01
            ), f"Screenshots changed! {diff_path}"

    dataset_release_warning = "changes to the dataset will constitute a new release"
    analysis_release_warning = "changes to the analysis will constitute a new release"
    analysis_requirements_warning = "select your dataset on the previous tab"
    results_requirements_warning = "define your analysis on the previous tab"

    page.goto(local_app.url)

    # For more compact screenshots:
    page.evaluate("document.body.style.zoom=0.66")

    # Turn off tutorial:
    # TODO: Right now the test instance is using the local installation's config,
    # so the tutorial mode might be on or off. Would be better if tests and
    # local installation were isolated.
    # https://github.com/opendp/dp-wizard/issues/717
    try:
        expect(page.get_by_text("DP Wizard makes it easier")).not_to_be_visible()
    except AssertionError:
        page.locator("#tutorial_mode").click()

    page.locator("#max_rows").fill("10000")
    page.locator("#contributions").fill("10")
    expect(page.get_by_text(dataset_release_warning)).not_to_be_visible()
    page.get_by_role("tab", name="Define Analysis").click()
    expect(page.get_by_text(analysis_requirements_warning)).to_be_visible()
    page.get_by_role("tab", name="Download Results").click()
    expect(page.get_by_text(results_requirements_warning)).to_be_visible()

    # -- Select Dataset --
    page.get_by_role("tab", name="Select Dataset").click()
    screenshot(page, "select-dataset")

    path = package_root.parent / "tests/fixtures/fake.tsv"
    page.get_by_label("Choose Public Data").set_input_files(path.resolve())

    page.get_by_label("DP Synthetic Data").click()

    # -- Define Analysis --
    page.get_by_role("button", name="Define Analysis").click()
    screenshot(page, "define-analysis")

    expect(page.get_by_text(analysis_release_warning)).not_to_be_visible()
    expect(page.get_by_text(analysis_requirements_warning)).not_to_be_visible()

    # Pick columns:
    page.locator(".selectize-input").nth(0).click()
    page.get_by_text(": grade").nth(0).click()
    # Pick grouping:
    page.locator(".selectize-input").nth(1).click()
    page.get_by_text(": class year").nth(2).click()
    # Fill inputs:
    page.get_by_label("Lower").fill("0")
    page.get_by_label("Upper").fill("10")

    expect(page.get_by_text(results_requirements_warning)).not_to_be_visible()

    # -- Download Results --
    page.get_by_role("button", name="Download Results").click()
    # TODO: Replace custom note, so the screen shot is stable.
    # https://github.com/opendp/dp-wizard/issues/717
    screenshot(page, "download-results")

    expected_stem = "dp_synthetic_data_for_grade_grouped_by_class_year"

    link_text = f"{download_option.name} ({download_option.ext})"
    with page.expect_download() as download_info:
        # .first because the script link is included in both columns.
        page.get_by_text(link_text).first.click()

    download_name = download_info.value.suggested_filename
    assert download_name.endswith(download_option.ext)
    if not download_name.startswith("README"):
        assert download_name.startswith(expected_stem)

    download_path = download_info.value.path()
    content = download_path.read_bytes()
    assert content  # Could add assertions for different document types.

    # Check that download name can be changed:
    stem_locator = page.locator("#custom_download_stem")
    expect(stem_locator).to_have_value(expected_stem)
    new_stem = "¡C1ean me!"
    stem_locator.fill(new_stem)
    expect(stem_locator).to_have_value(new_stem)

    warning_expected = download_option.requires_release

    # -- Define Analysis --
    page.get_by_role("tab", name="Define Analysis").click()
    expect(page.get_by_text(analysis_release_warning)).to_be_visible(
        visible=warning_expected
    )

    # -- Select Dataset --
    page.get_by_role("tab", name="Select Dataset").click()
    expect(page.get_by_text(dataset_release_warning)).to_be_visible(
        visible=warning_expected
    )


def _select_grade_and_group(
    page: Page, local_app: ShinyAppProc, product: str, group: str
):  # pragma: no cover
    page.goto(local_app.url)
    page.locator("#max_rows").fill("500")
    page.locator("#contributions").fill("1")
    page.get_by_label("Choose Public Data").set_input_files(
        {
            "name": "grades.csv",
            "mimeType": "text/csv",
            "buffer": b"grade,year\n65,1.5\n91,2.5\n",
        }
    )
    page.get_by_label(product).click()
    page.get_by_role("button", name="Define Analysis").click()
    page.locator(".selectize-input").first.click()
    page.get_by_text(": grade").first.click()
    page.locator(".selectize-input").nth(1).click()
    page.locator(".selectize-dropdown:visible").get_by_text(f": {group}").click()
    page.get_by_label("Lower").fill("0")
    page.get_by_label("Upper").fill("100")


@pytest.mark.parametrize("product", ["DP Statistics", "DP Synthetic Data"])
def test_public_categories_must_be_finite(
    page: Page, local_app: ShinyAppProc, product: str
):  # pragma: no cover
    _select_grade_and_group(page, local_app, product, "year")
    keys = page.get_by_label("Known values for")
    download = page.get_by_role("button", name="Download Results")
    warning = page.get_by_text("Use finite numbers for the public categories in year")
    expect(download).to_be_enabled()
    for value in ("NaN", "Inf", "-Inf", "1e500"):
        keys.fill(f"1.5\n{value}\n2.5")
        keys.press("Tab")
        expect(warning).to_be_visible()
        expect(download).to_be_disabled()
        keys.fill("1.5\n2.5")
        keys.press("Tab")
        expect(warning).not_to_be_visible()
        expect(download).to_be_enabled()


@pytest.mark.parametrize("product", ["DP Statistics", "DP Synthetic Data"])
def test_column_roles(
    page: Page, local_app: ShinyAppProc, product: str
):  # pragma: no cover
    _select_grade_and_group(page, local_app, product, "grade")
    download = page.get_by_role("button", name="Download Results")
    warning = page.get_by_text("Remove grade from Columns or Group by")
    synthetic = product == "DP Synthetic Data"
    expect(warning).to_be_visible(visible=synthetic)
    expect(download).to_be_enabled(enabled=not synthetic)

    page.locator(".selectize-input").nth(1).get_by_role("link").click()
    expect(warning).not_to_be_visible()
    expect(download).to_be_enabled()
