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


def get_synth_context_contributions(path, identifier=None):
    SYNTH_CONTEXT_BLOCK
    # CSV_COMMENT_BLOCK
    return synth_context, limit


if __name__ == "__main__":
    parser = ArgumentParser(
        description="Creates a differentially private release from a csv"
    )
    parser.add_argument(
        "--csv", required=True, help="Path to csv containing private data"
    )
    parser.add_argument(
        "--identifier",
        help="Column with one unique, stable identifier per contributor. "
        "Sample up to the configured row limit per identifier before synthesis. "
        "Leave this unset if the input already satisfies the limit.",
    )
    args = parser.parse_args()
    identifier = args.identifier
    synth_context, limit = get_synth_context_contributions(args.csv, identifier)

    SYNTH_QUERY_BLOCK
    import sys

    synthetic_data.write_csv(sys.stdout)
