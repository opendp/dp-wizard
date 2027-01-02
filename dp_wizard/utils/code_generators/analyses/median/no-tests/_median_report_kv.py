NAME: {
    "median": (
        # Leave the value blank in the report if no groups were released.
        dict(zip(*df_to_columns(IDENTIFIER_STATS))) or None
        if IDENTIFIER_STATS.width > 1
        else IDENTIFIER_STATS.item()
    ),
}
