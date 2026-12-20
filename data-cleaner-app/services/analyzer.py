# Sales analysis: executive summary, rankings, trend, breakdowns and insights.
# The texts it generates are in English and translated with tr() for the current language.

import numpy as np
import pandas as pd

from services.i18n import tr

def to_decimal(value):
    return round(float(value), 2)

def share_pct(part, total):
    return to_decimal(part / total * 100) if total else 0.0

MONTHS = ["January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December"]

def format_money(value):
    return f"-${abs(value):,.2f}" if value < 0 else f"${value:,.2f}"

def plural(count, singular, plural_form):
    """"3 products" / "1 product": the words are English texts translated with tr()."""
    return f"{count:,} {tr(singular if count == 1 else plural_form)}"

def month_name(month):
    return tr(MONTHS[month - 1])

def date_text(date, with_year=True):
    if with_year:
        return tr("{month} {day}, {year}", month=month_name(date.month), day=date.day, year=date.year)
    return tr("{month} {day}", month=month_name(date.month), day=date.day)

def month_text(period):
    return tr("{month} {year}", month=month_name(period.month), year=period.year)

def revenue_of(df):
    # Net sales already discount promotions; without it, quantity × price is used
    gross = df["quantity"] * df["price"]
    if "net_sales" in df.columns:
        return df["net_sales"].fillna(gross)
    return gross

def profit_of(df):
    if "profit" in df.columns:
        return df["profit"]
    if "total_cost" in df.columns:
        return df["total"] - df["total_cost"]
    if "unit_cost" in df.columns:
        return df["total"] - df["quantity"] * df["unit_cost"]
    return None

def breakdown(df, key, has_profit, label=None):
    """Sales (and profit) by category, store or city, from highest to lowest."""
    columns = {"revenue": ("total", "sum")}
    if has_profit:
        columns["profit"] = ("profit", "sum")
    grouped = df.groupby(key).agg(**columns).sort_values("revenue", ascending=False)

    total = grouped["revenue"].sum()
    rows = []
    for name, row in grouped.iterrows():
        item = {
            "name": label(name) if label else str(name),
            "revenue": to_decimal(row["revenue"]),
            "share_pct": share_pct(row["revenue"], total),
        }
        if has_profit:
            item["profit"] = to_decimal(row["profit"])
            item["margin_pct"] = share_pct(row["profit"], row["revenue"])
        rows.append(item)
    return rows

def analyze_sales_data(df: pd.DataFrame):

    df = df.copy()

    # Revenue per row (net sales if present) and profit if there is cost data
    df["total"] = revenue_of(df)
    profit = profit_of(df)
    has_profit = profit is not None
    if has_profit:
        df["profit"] = profit

    # =========================
    # 1. EXECUTIVE SUMMARY
    # =========================

    total_sold = df["total"].sum()
    total_transactions = len(df)
    avg_ticket = total_sold / total_transactions if total_transactions else 0

    product_revenue = (
        df.groupby("product")["total"]
        .sum()
        .sort_values(ascending=False)
    )

    top_product = product_revenue.index[0]
    top_product_value = product_revenue.iloc[0]

    df["year_month"] = df["date"].dt.to_period("M")

    monthly_sales = (
        df.groupby("year_month")["total"]
        .sum()
        .sort_index()
    )

    best_month = monthly_sales.idxmax()
    best_month_value = monthly_sales.max()

    total_profit = df["profit"].sum() if has_profit else None

    executive_summary = {
        "total_sold": to_decimal(total_sold),
        "total_transactions": int(total_transactions),
        "top_product": {
            "name": top_product,
            "revenue": to_decimal(top_product_value)
        },
        "best_month": {
            "month": str(best_month),
            "revenue": to_decimal(best_month_value)
        },
        "avg_ticket": to_decimal(avg_ticket),
        "total_profit": to_decimal(total_profit) if has_profit else None,
        "margin_pct": share_pct(total_profit, total_sold) if has_profit else None
    }

    # =========================
    # 2. RANKINGS
    # =========================

    top5_revenue = product_revenue.head(5)

    top5_quantity = (
        df.groupby("product")["quantity"]
        .sum()
        .sort_values(ascending=False)
        .head(5)
    )

    top5_months = (
        monthly_sales
        .sort_values(ascending=False)
        .head(5)
    )

    rankings = {
        "top5_products_revenue": {k: to_decimal(v) for k, v in top5_revenue.items()},
        "top5_products_quantity": {k: to_decimal(v) for k, v in top5_quantity.items()},
        "top5_months": {str(k): to_decimal(v) for k, v in top5_months.items()},
        "top5_products_profit": {}
    }

    if has_profit:
        top5_profit = df.groupby("product")["profit"].sum().sort_values(ascending=False).head(5)
        rankings["top5_products_profit"] = {k: to_decimal(v) for k, v in top5_profit.items()}

    # =========================
    # 3. TREND
    # =========================

    monthly_df = monthly_sales.reset_index()
    monthly_df["year_month"] = monthly_df["year_month"].astype(str)
    monthly_df["total"] = monthly_df["total"].astype(float)
    # A $0 month followed by sales would give infinity, which cannot be sent as JSON
    monthly_df["pct_change"] = (monthly_df["total"].pct_change() * 100).replace([np.inf, -np.inf], np.nan)

    trend = monthly_df.fillna(0).round(2).to_dict(orient="records")

    # =========================
    # 4. BREAKDOWNS (only if the file has those columns)
    # =========================

    by_category = breakdown(df, "category", has_profit) if "category" in df.columns else []

    by_store = []
    by_city = []
    if "store_id" in df.columns:
        cities = df.groupby("store_id")["store_city"].first() if "store_city" in df.columns else {}
        by_store = breakdown(
            df, "store_id", has_profit,
            label=lambda s: f"{s} · {cities[s]}" if s in cities and pd.notna(cities[s]) else str(s)
        )
    if "store_city" in df.columns:
        # With one store per city, the city breakdown would repeat the store one
        if "store_id" not in df.columns or df["store_city"].nunique() < df["store_id"].nunique():
            by_city = breakdown(df, "store_city", has_profit)

    # =========================
    # 5. REPORT DESCRIPTION
    # =========================

    overview = build_overview(df, executive_summary, best_month, monthly_sales, has_profit)

    # =========================
    # 6. INSIGHTS
    # =========================

    insights = generate_insights(product_revenue, monthly_sales, total_sold, by_category, by_store, has_profit)

    return {
        "overview": overview,
        "executive_summary": executive_summary,
        "rankings": rankings,
        "trend": trend,
        "by_category": by_category,
        "by_store": by_store,
        "by_city": by_city,
        "has_profit": has_profit,
        "insights": insights
    }

def build_overview(df, summary, best_month, monthly_sales, has_profit):
    """Paragraph that introduces the report (scope, period and result) and a note on how it was calculated."""
    start, end = df["date"].min(), df["date"].max()
    if start.date() == end.date():
        period = tr("on {date}", date=date_text(start))
    else:
        period = tr("between {start} and {end}", start=date_text(start, start.year != end.year), end=date_text(end))

    scope = [plural(df["product"].nunique(), "product", "products")]
    if "category" in df.columns:
        scope.append(plural(df["category"].nunique(), "category", "categories"))
    if "store_id" in df.columns:
        scope.append(plural(df["store_id"].nunique(), "store", "stores"))
    scope_text = tr("{items} and {last}", items=", ".join(scope[:-1]), last=scope[-1]) if len(scope) > 1 else scope[0]

    months = len(monthly_sales)
    text = tr(
        "This report summarizes {transactions} {period} ({months}), covering {scope}. "
        "Over the period, {sold} was sold",
        transactions=plural(summary["total_transactions"], "recorded transaction", "recorded transactions"),
        period=period,
        months=plural(months, "month", "months"),
        scope=scope_text,
        sold=format_money(summary["total_sold"]),
    )
    if has_profit:
        text += tr(", with a profit of {profit} and a margin of {margin}%",
                   profit=format_money(summary["total_profit"]), margin=f"{summary['margin_pct']:.2f}")
    text += tr(". The product with the highest revenue was {product}", product=summary["top_product"]["name"])
    text += tr(" and the best month, {month}.", month=month_text(best_month)) if months > 1 else "."

    notes = []
    if "net_sales" in df.columns:
        notes.append(tr("Sales are net sales, after discounts."))
    else:
        notes.append(tr("Sales are calculated as quantity × unit price."))
    if has_profit:
        notes.append(tr("Profit is sales minus cost, and margin is profit over sales."))
    notes.append(tr("The data was cleaned before the analysis; the detail is at the end of the report."))

    return {"text": text, "note": " ".join(notes)}

def generate_insights(product_revenue, monthly_sales, total_sold, by_category, by_store, has_profit):

    insights = []

    # Concentration: share of revenue from the top 2 products
    top2 = product_revenue.head(2)
    top2_share = top2.sum() / total_sold if total_sold else 0

    if len(top2) == 2 and top2_share > 0.4:
        names = ", ".join(top2.index.tolist())

        insights.append(
            tr("{pct}% of your revenue comes from just 2 products: {products}.",
               pct=f"{top2_share * 100:.2f}", products=names)
        )

    # Growth between the first and last month
    if len(monthly_sales) >= 2:
        first = monthly_sales.iloc[0]
        last = monthly_sales.iloc[-1]

        growth = (last - first) / first if first != 0 else 0

        if growth > 0:
            insights.append(
                tr("Your sales grew {pct}% between the first and last month.", pct=f"{growth * 100:.2f}")
            )
        elif growth < 0:
            insights.append(
                tr("Your sales fell {pct}% over the analyzed period.", pct=f"{abs(growth) * 100:.2f}")
            )

    # Categories: the one that leaves the most profit and the one with the lowest margin
    if has_profit and len(by_category) >= 2:
        best = max(by_category, key=lambda c: c["profit"])
        total_profit = sum(c["profit"] for c in by_category)
        if total_profit > 0:
            insights.append(
                tr("“{name}” is the category that leaves the most profit: {pct}% of the total.",
                   name=best["name"], pct=f"{best['profit'] / total_profit * 100:.2f}")
            )

        lowest = min(by_category, key=lambda c: c["margin_pct"])
        if lowest["name"] != best["name"]:
            insights.append(
                tr("“{name}” has the lowest margin ({pct}%): review prices or costs.",
                   name=lowest["name"], pct=f"{lowest['margin_pct']:.2f}")
            )

    # Stores: the one that sells the most
    if len(by_store) >= 2:
        top_store = by_store[0]
        insights.append(
            tr("The store with the most sales is {name}, with {pct}% of the total.",
               name=top_store["name"], pct=f"{top_store['share_pct']:.2f}")
        )

    return insights
