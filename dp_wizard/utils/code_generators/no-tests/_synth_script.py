# TITLE
#
# CUSTOM_NOTE

# Install the following dependencies, if you haven't already:
# WINDOWS_COMMENT_BLOCK
#
# $ pip install DEPENDENCIES

from argparse import ArgumentParser

IMPORTS_BLOCK

UTILS_BLOCK


def get_synth_context_contributions(path):
    SYNTH_CONTEXT_BLOCK
    # CSV_COMMENT_BLOCK
    return synth_context, contributions


if __name__ == "__main__":
    parser = ArgumentParser(
        description="Creates a differentially private release from a csv"
    )
    parser.add_argument(
        "--csv", required=True, help="Path to csv containing private data"
    )
    args = parser.parse_args()
    synth_context, contributions = get_synth_context_contributions(path=args.csv)

    # Use only categories known independently of the private data.
    # An empty list in keys gives only nulls for that synthetic column.
    SYNTH_QUERY_BLOCK
    import sys

    synthetic_data.write_csv(sys.stdout)
