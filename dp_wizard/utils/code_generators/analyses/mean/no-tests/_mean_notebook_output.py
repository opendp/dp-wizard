if groups:
    column_name = COLUMN_NAME
    title = (
        f"DP means for {column_name}, "
        f"assuming {contributions} contributions per individual"
    )
    plot_bars(STATS_NAME, title=title)
