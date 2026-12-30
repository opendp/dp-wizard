column_name = COLUMN_NAME
print(
    f"DP medians for {column_name} "
    f"assuming {contributions} contributions per individual"
)

if groups:
    print(f"(grouped by {'/'.join(groups)})")

print(STATS_NAME)
