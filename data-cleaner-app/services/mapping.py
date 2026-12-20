from fastapi import HTTPException
from services.i18n import tr
from services.schema import ALL_FIELDS, SALES_SCHEMA

def apply_column_mapping(df, mapping):
    """mapping = {original_column: canonical_field}. Unassigned columns are kept."""
    # Only known fields are accepted, and each field only once
    mapping = {col: field for col, field in mapping.items() if field in ALL_FIELDS and col in df.columns}
    if len(set(mapping.values())) != len(mapping):
        raise HTTPException(400, tr("Each field must be assigned to a single column."))

    missing = [tr(SALES_SCHEMA["labels"][f]) for f in SALES_SCHEMA["required"] if f not in mapping.values()]
    if missing:
        raise HTTPException(400, tr("Required columns are missing: {columns}.", columns=", ".join(missing)))

    # An unassigned column that is already named like a field (e.g. "price" or "profit") is renamed:
    # this way it does not clash with the chosen one and "Don't use" is respected even if the name matches
    renames = {}
    for col in df.columns:
        if col in mapping:
            renames[col] = mapping[col]
        elif col in ALL_FIELDS:
            renames[col] = f"{col}_original"

    return df.rename(columns=renames)
