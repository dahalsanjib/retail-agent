# Metric definitions

The business's own definitions. Use these formulas exactly. Columns are on `ANALYTICS.VW_FACT_SALES`
unless stated. Each definition sits on one line.

## Base measures

- **Gross Sales**: `SUM(GROSS_SALES_AMT)`.
- **Discount**: `SUM(DISCOUNT_AMT)`.
- **Net Sales**: `SUM(NET_SALES_AMT)` (equal to Gross Sales minus Discount; see rules.md).
- **Units**: `SUM(UNITS)`.
- **Transactions**: `COUNT(DISTINCT TXN_ID)`.
- **Active Locations**: count of distinct `LOCATION_ID` with non-zero Net Sales in the period.

## Derived measures

- **ABV** (Average Basket Value): Net Sales ÷ Transactions.
- **UPT** (Units per Transaction): Units ÷ Transactions.
- **ASP** (Average Selling Price): Net Sales ÷ Units.
- **Discount %**: Discount ÷ Gross Sales × 100. A rise is usually bad news.
- **Sales per Location**: Net Sales ÷ Active Locations.
- **Running Total in Quarter**: cumulative Net Sales from the first day of the quarter (`YEAR_QUARTER`).
- **Contribution %**: a row's Net Sales ÷ Net Sales of all rows at the total level × 100.

## Prior year

- **PY**: the same metric one year earlier, matched on ISO week and day of week (`ISO_YEAR - 1`, same `ISO_WEEK`, same `DAY_OF_WEEK` on `VW_DIM_DATE`), so 1 Jan 2026 compares with 2 Jan 2025.
- **YoY**: this year minus PY.
- **YoY %**: YoY ÷ PY × 100.
- **Like for Like**: for a period still in progress, compare only the days that have happened this year (up to the latest `TRANSACTION_DATE`).

## Item performance bands

- **Performance Band**: rank items by Net Sales over the period, highest first, and take a running share of total Net Sales. Band A is the first 80%, Band B the next 15%, Band C the last 5%, and Band D items with zero Net Sales.
- **Band recalculation**: bands are recalculated for whatever is filtered, so an item can be Band A for the chain and Band C in one district.
- **Sales Mix %**: a band's Net Sales ÷ Net Sales of all bands in the same group × 100.
- **Units Mix %**: the same as Sales Mix %, on Units.
- **Discount Penetration**: Net Sales on lines with `DISCOUNT_AMT > 0` ÷ Net Sales × 100.
