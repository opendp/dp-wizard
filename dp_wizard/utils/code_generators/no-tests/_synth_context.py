# Maximum rows per CONTRIBUTIONS_ENTITY
limit = CONTRIBUTIONS
PRIVACY_LOSS_BLOCK
OPTIONAL_CSV_BLOCK
OPTIONAL_CONVERT_TO_CSV_BLOCK
data = pl.scan_csv(
    CSV_PATH,
    encoding="utf8-lossy",
    ignore_errors=True,
    # Keep identifiers like "007" and "7" distinct.
    schema_overrides={identifier: pl.String} if identifier is not None else None,
)
if identifier is None:
    privacy_unit = dp.unit_of(contributions=limit)
else:
    if not identifier or identifier not in data.collect_schema():
        raise ValueError("Choose an existing identifier column.")
    output_columns = OUTPUT_COLUMNS
    if identifier in output_columns:
        raise ValueError("The identifier cannot be an output column.")
    if any(
        pl.col(name).meta.has_multiple_outputs()
        for name in [identifier, *output_columns]
    ):
        raise ValueError("Use literal column names when bounding rows by identifier.")
    # One identifier per contributor, up to limit rows per identifier.
    privacy_unit = dp.unit_of(identifier=identifier, contributions=1)

# See the OpenDP Library docs for more on Context:
# https://docs.opendp.org/en/OPENDP_V_VERSION/api/user-guide/context/index.html#context
synth_context = dp.Context.compositor(
    data=data,
    privacy_unit=privacy_unit,
    privacy_loss=privacy_loss,
    # The release of the contingency table will be a single query,
    # so we don't need to split our budget across multiple queries.
    split_by_weights=[1],
)
