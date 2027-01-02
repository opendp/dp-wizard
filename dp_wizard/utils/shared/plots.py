# These functions are used both in the application
# and in generated notebooks.
from polars import DataFrame


def get_interval_bottom(interval: str) -> float:
    """
    >>> get_interval_bottom("(10, 20]")
    10.0
    >>> get_interval_bottom("-10")
    -10.0
    >>> get_interval_bottom("unexpected")
    0.0
    """
    # Intervals from Polars default to open on the left,
    # so that's the only case we cover with replace().
    try:
        return float(interval.split(",")[0].replace("(", ""))
    except ValueError:
        return 0.0


delim = "; "


def get_group(merged):
    """
    >>> get_group("value")
    ''
    >>> get_group("group 1; value")
    'group 1'
    >>> get_group("group 1; group 2; value")
    'group 1; group 2'
    """
    return delim.join(merged.split(delim)[:-1])


def _format_key(key) -> str:
    # Reports use the label as a dictionary key and plots as a bar position.
    # Reserve \N for nulls and keep the separator between keys unambiguous.
    if key is None:
        return r"\N"
    return str(key).replace("\\", "\\\\").replace(delim, r";\ ")


def df_to_columns(df: DataFrame):
    """
    Transform a Dataframe into a format that is easier to plot,
    parsing the interval strings to sort them as numbers.
    """
    merged_key_rows = [
        (delim.join(_format_key(k) for k in keys), value)
        for (*keys, value) in df.rows()
    ]
    sorted_rows = sorted(merged_key_rows, key=lambda row: get_interval_bottom(row[0]))
    transposed = tuple(zip(*sorted_rows))
    return transposed if transposed else (tuple(), tuple())


def plot_bars(df: DataFrame, title: str, error: float = 0):  # pragma: no cover
    """
    Given a Dataframe, make a bar plot of the data in the last column,
    with labels from the prior columns.
    """
    import matplotlib.pyplot as plt

    plt.rcParams["figure.figsize"] = (12, 4)

    bins, values = df_to_columns(df)
    _figure, axes = plt.subplots()
    top_bins = list({get_group(b) for b in bins})
    cmap = plt.cm.tab10  # pyright: ignore[reportAttributeAccessIssue]
    bar_colors = [cmap(top_bins.index(get_group(b)) % cmap.N) for b in bins]
    axes.bar(bins, values, color=bar_colors, yerr=error)
    axes.set_xticks(bins, bins, rotation=45)
    axes.set_ylim(bottom=0)
    axes.set_title(title)
