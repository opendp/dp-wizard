PRIVACY_UNIT_BLOCK
PRIVACY_LOSS_BLOCK
OPTIONAL_CSV_BLOCK
OPTIONAL_CONVERT_TO_CSV_BLOCK
# See the OpenDP Library docs for more on Context:
# https://docs.opendp.org/en/OPENDP_V_VERSION/api/user-guide/context/index.html#context
synth_context = dp.Context.compositor(
    data=pl.scan_csv(
        CSV_PATH,
        encoding="utf8-lossy",
        ignore_errors=True,
        infer_schema_length=INFER_LENGTH,
        schema_overrides=SYNTH_SCHEMA,
    ),
    privacy_unit=privacy_unit,
    privacy_loss=privacy_loss,
    # The release of the contingency table will be a single query,
    # so we don't need to split our budget across multiple queries.
    split_by_weights=[1],
)
