if groups:
    title = (
        f"DP means for COLUMN_NAME, "
        f"assuming {contributions} contributions per individual"
    )
    plot_bars(STATS_NAME, title=title, allow_negative=True)
