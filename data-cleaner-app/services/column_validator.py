import pandas as pd
from fastapi import HTTPException
from services.i18n import tr
from services.schema import SALES_SCHEMA
from services.cleaner import parse_dates, parse_numbers
from services.auto_mapping import match_columns

# A column is accepted if at least this share of its values is valid;
# isolated rows with errors are fixed or removed by the cleaning and appear in the report
MIN_VALID_SHARE = 0.8

def valid_share(parsed) -> float:
    return parsed.notna().mean() if len(parsed) else 1.0

def detect_sales_columns(df):
    return match_columns(SALES_SCHEMA["required"], df.columns)

def validate_sales_file(df):

    if len(df.columns) < 4:
        raise HTTPException(
            400,
            tr("Make sure you upload a file with dates, products, quantities and prices.")
        )

    detected = detect_sales_columns(df)

    ratio = len(detected) / len(SALES_SCHEMA["required"])

    MIN_MATCH_RATIO = 0.7
    if ratio < MIN_MATCH_RATIO:
        raise HTTPException(
            400,
            tr("Make sure you upload a file with dates, products, quantities and prices.")
        )

    validate_column_types(df, detected)

    return detected

def validate_column_types(df, detected):
    errors = []

    for canonical, original_col in detected.items():
        series = df[original_col].dropna()

        if canonical == "date":
            if valid_share(parse_dates(series)) < MIN_VALID_SHARE:
                errors.append(tr("The date column does not contain valid dates."))

        elif canonical == "quantity":
            if valid_share(parse_numbers(series)) < MIN_VALID_SHARE:
                errors.append(tr("The quantity column must be numeric."))

        elif canonical == "price":
            if valid_share(parse_numbers(series)) < MIN_VALID_SHARE:
                errors.append(tr("The price column must be numeric."))

        elif canonical == "product":
            if pd.api.types.is_datetime64_any_dtype(series):
                errors.append(tr("The product column cannot be a date type."))

    if errors:
        raise HTTPException(400, " ".join(errors))
