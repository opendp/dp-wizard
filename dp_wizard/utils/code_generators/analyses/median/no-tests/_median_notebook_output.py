if groups:
    title = (
        f"DP medians for COLUMN_NAME, "
        f"assuming {contributions} contributions per {contribution_unit}"
    )
    plot_bars(STATS_NAME, title=title)
