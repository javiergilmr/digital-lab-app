import logging
import re
import unicodedata

import pandas as pd
from fastapi import HTTPException

from services.i18n import tr
from services.schema import SALES_SCHEMA

log = logging.getLogger(__name__)

REQUIRED = list(SALES_SCHEMA["required"])
NUMERIC_FIELDS = ["quantity", "price", "net_sales", "unit_cost", "total_cost", "profit"]
LABELS = SALES_SCHEMA["labels"]

# Difference in cents accepted as rounding before a total is recalculated
TOLERANCE = 0.02

# To fix a value by majority (e.g. the category of a product), at least 2 rows
# must agree and they must be more than half
MIN_MAJORITY_ROWS = 2


# =========================
# CONVERSIONS
# =========================

def parse_number(value):
    """Converts '19,99', '1.500,75' or '$1,500.75' to a number. Returns the text if it is not a number."""
    if not isinstance(value, str):
        return value

    text = re.sub(r"[\s$€£]", "", value)
    last_comma, last_dot = text.rfind(","), text.rfind(".")

    if last_comma >= 0 and last_dot >= 0:
        # With both separators, the last one is the decimal
        thousands, decimal = (".", ",") if last_comma > last_dot else (",", ".")
        text = text.replace(thousands, "").replace(decimal, ".")
    elif text.count(",") > 1 or text.count(".") > 1:
        # A repeated separator can only be a thousands separator: 1.500.000
        text = text.replace(",", "").replace(".", "")
    elif last_comma >= 0:
        # A single comma followed by 3 digits is taken as thousands: 1,500
        digits_after = len(text) - last_comma - 1
        text = text.replace(",", "" if digits_after == 3 else ".")

    try:
        return float(text)
    except ValueError:
        return value

def parse_numbers(series):
    return pd.to_numeric(series.map(parse_number), errors="coerce")

def parse_dates(series):
    """Invalid dates (e.g. 2026-13-05) become empty instead of breaking the whole column."""
    parsed = pd.to_datetime(series, errors="coerce")
    if len(parsed) and parsed.notna().mean() < 0.8:
        parsed = pd.to_datetime(series, errors="coerce", format="mixed")
    return parsed

def text_key(value):
    """'Credit Card ' and 'credit  card' (or 'Café' and 'cafe') share the same key."""
    text = unicodedata.normalize("NFKD", str(value).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.split())


# =========================
# REPORT
# =========================

ROWS = ("row", "rows")
VALUES = ("value", "values")

class CleaningReport:
    def __init__(self, rows_initial):
        self.rows_initial = rows_initial
        self.actions = []
        # Indexes of the touched rows: a row with several fixes counts only once
        self.fixed_rows = set()
        self.removed_rows = set()

    def add(self, mask, message, removed=False, values=None):
        """mask = affected rows (boolean Series); values = changed cells, if counted by value.
        message must already be translated (use tr()). "Action: N rows" agrees in singular and plural
        without conjugating verbs."""
        (self.removed_rows if removed else self.fixed_rows).update(mask[mask].index)
        count, unit = (int(mask.sum()), ROWS) if values is None else (int(values), VALUES)
        if count:
            self.actions.append({
                "count": count,
                "message": f"{message}: {count} {tr(unit[count != 1])}",
                "kind": "removed" if removed else "fixed",
            })

    def to_dict(self, rows_final):
        return {
            "rows_initial": int(self.rows_initial),
            "rows_final": int(rows_final),
            "rows_removed": int(self.rows_initial - rows_final),
            "rows_fixed": len(self.fixed_rows - self.removed_rows),
            "actions": self.actions,
        }


# =========================
# STEPS
# =========================

def _is_text(series):
    return pd.api.types.is_string_dtype(series) or pd.api.types.is_object_dtype(series)

def _label(col):
    return tr(LABELS[col]) if col in LABELS else col

def _trim_text(df, report):
    rows = pd.Series(False, index=df.index)
    changed = 0
    for col in [c for c in df.columns if _is_text(df[c])]:
        original = df[col]
        cleaned = original.map(lambda v: " ".join(v.split()) or None if isinstance(v, str) else v)
        mask = original.notna() & (cleaned.astype(object) != original.astype(object))
        changed += int(mask.sum())
        rows |= mask
        df[col] = cleaned
    report.add(rows, tr("Extra spaces removed"), values=changed)
    return df

def _unify_spellings(df, report):
    """Unifies variants that only differ in case, accents or spaces."""
    for col in [c for c in df.columns if _is_text(df[c])]:
        values = df[col].dropna()
        # Nearly unique columns (transaction or customer ids) have no variants to unify
        if values.empty or values.nunique() > 0.5 * len(values):
            continue

        keys = values.map(text_key)
        preferred = values.groupby(keys).agg(lambda s: s.value_counts().idxmax())
        unified = df[col].map(lambda v: preferred.get(text_key(v), v) if isinstance(v, str) else v)

        mask = df[col].notna() & (unified.astype(object) != df[col].astype(object))
        df[col] = unified
        report.add(mask, tr("Spelling unified in “{column}” (case, accents or spacing)", column=_label(col)), values=mask.sum())
    return df

def _fix_by_majority(df, key_col, value_col):
    """Each key (e.g. product code) takes the most frequent value of value_col if there is a clear majority."""
    fixed = pd.Series(False, index=df.index)
    pairs = df[[key_col, value_col]].dropna()
    if pairs.empty:
        return df, fixed

    counts = pairs.groupby([key_col, value_col]).size()
    for key, group in counts.groupby(level=0):
        top = group.max()
        if top < MIN_MAJORITY_ROWS or top / group.sum() <= 0.5:
            continue
        top_value = group.idxmax()[1]
        values = df[value_col].astype(object)
        mask = (df[key_col].astype(object) == key) & (values.isna() | (values != top_value))
        fixed |= mask
        df.loc[mask, value_col] = top_value
    return df, fixed

def _drop(df, mask, report, message):
    report.add(mask, message, removed=True)
    return df[~mask]

def _fix_prices(df, report):
    """Negative or empty price: the usual price (median) of the same product is used."""
    bad = df["price"].isna() | (df["price"] < 0)
    if not bad.any():
        return df

    usual = df.loc[~bad].groupby("product")["price"].median()
    replacement = df.loc[bad, "product"].map(usual)
    fixable = replacement.notna()

    df.loc[replacement[fixable].index, "price"] = replacement[fixable]
    report.add(fixable, tr("Negative or empty price replaced by the product's usual price"))

    still_bad = df["price"].isna() | (df["price"] < 0)
    return _drop(df, still_bad, report, tr("Removed: invalid price that could not be deduced"))

def _fix_quantities(df, report):
    """Quantity 0, empty or with a sign opposite to the sale: deduced from total cost ÷ unit cost."""
    qty = df["quantity"]
    bad = qty.isna() | (qty == 0)
    if "net_sales" in df.columns:
        bad |= (qty < 0) & (df["net_sales"] > 0)
    if not bad.any():
        return df

    if {"total_cost", "unit_cost"} <= set(df.columns):
        derived = (df["total_cost"] / df["unit_cost"]).where(df["unit_cost"] > 0)
        # Only accepted if it gives a whole number (or nearly): so quantities are not made up
        exact = (derived - derived.round()).abs() < 0.01
        fixable = bad & derived.notna() & exact & (derived.round() > 0)
        df.loc[fixable, "quantity"] = derived[fixable].round()
        report.add(fixable, tr("Quantity 0 or invalid fixed with total cost ÷ unit cost"))
        bad &= ~fixable

    return _drop(df, bad, report, tr("Removed: quantity 0 or invalid that could not be deduced"))

def _fix_totals(df, report):
    """Total cost = quantity × unit cost; profit = net sales − total cost."""
    cols = set(df.columns)

    if {"total_cost", "unit_cost"} <= cols:
        expected = (df["quantity"] * df["unit_cost"]).round(2)
        wrong = expected.notna() & (df["total_cost"].isna() | ((df["total_cost"] - expected).abs() > TOLERANCE))
        df.loc[wrong, "total_cost"] = expected[wrong]
        report.add(wrong, tr("Total cost recalculated (quantity × unit cost)"))

    if "net_sales" in cols:
        empty = df["net_sales"].isna()
        df.loc[empty, "net_sales"] = (df["quantity"] * df["price"]).round(2)[empty]
        report.add(empty, tr("Empty net sales estimated as quantity × price"))

    if {"profit", "net_sales", "total_cost"} <= cols:
        expected = (df["net_sales"] - df["total_cost"]).round(2)
        wrong = expected.notna() & (df["profit"].isna() | ((df["profit"] - expected).abs() > TOLERANCE))
        df.loc[wrong, "profit"] = expected[wrong]
        report.add(wrong, tr("Profit recalculated (net sales − total cost)"))

    return df


# =========================
# CLEANING
# =========================

def clean_sales_data(df, schema):
    # Clean index so each fixed row can be counted only once
    df = df.reset_index(drop=True)
    report = CleaningReport(len(df))

    # 1. Completely empty rows
    df = _drop(df, df.isna().all(axis=1), report, tr("Empty rows removed"))

    if df.empty:
        raise HTTPException(
            status_code=400,
            detail=tr("The file is empty after removing empty rows.")
        )

    # 2. Text: extra spaces and spelling variants
    df = _trim_text(df, report)
    df = _unify_spellings(df, report)

    # 3. Impossible dates (e.g. month 13): they cannot be deduced, so they are removed
    original_dates = df["date"]
    df["date"] = parse_dates(df["date"])
    df = _drop(df, df["date"].isna() & original_dates.notna(), report,
               tr("Removed: invalid date"))

    # 4. Numbers (accepts '19,99', '$1,500.75'...)
    for col in [c for c in NUMERIC_FIELDS if c in df.columns]:
        original = df[col]
        df[col] = parse_numbers(original)
        if col not in REQUIRED:
            invalid = df[col].isna() & original.notna()
            report.add(invalid, tr("Non-numeric values in “{column}” left blank", column=_label(col)), values=invalid.sum())

    # 5. Consistency between columns: the most frequent value for the same product or store
    for key_col, value_col, message in [
        ("product", "category", tr("Category fixed according to the product")),
        ("store_id", "store_city", tr("City fixed according to the store")),
    ]:
        if {key_col, value_col} <= set(df.columns):
            df, fixed = _fix_by_majority(df, key_col, value_col)
            report.add(fixed, message)

    # 6. Price and quantity
    df = _fix_prices(df, report)
    df = _fix_quantities(df, report)

    # 7. Totals that must add up
    df = _fix_totals(df, report)

    # 8. Empty required data
    df = _drop(df, df[REQUIRED].isna().any(axis=1), report,
               tr("Removed: missing date, product, quantity or price"))

    # 9. Exact duplicates
    df = _drop(df, df.duplicated(), report, tr("Duplicate rows removed"))

    if df.empty:
        raise HTTPException(
            status_code=422,
            detail=tr("No valid rows were left after cleaning the data.")
        )

    result = report.to_dict(len(df))
    log.debug("Cleaning report: %s", result)

    return df.reset_index(drop=True), result
