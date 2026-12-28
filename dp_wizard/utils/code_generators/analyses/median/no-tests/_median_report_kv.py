NAME: {
    "median": (
        dict(zip(*df_to_columns(IDENTIFIER_STATS)))
        if IDENTIFIER_STATS.width > 1
        else IDENTIFIER_STATS.item()
    ),
}
