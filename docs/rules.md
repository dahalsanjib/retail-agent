# Rules for querying the warehouse

Each rule comes with the reason, so you can tell when it applies.

1. **Use the transaction date.** Join `ANALYTICS.VW_FACT_SALES.DATE_KEY` to `ANALYTICS.VW_DIM_DATE.DATE_KEY` (or filter on `TRANSACTION_DATE`). Trading is always reported by the day the sale happened, never by `REC_INS_TS` or `FILE_DATE`.
2. **Weeks are ISO weeks.** A week starts on Monday and belongs to the year that holds its Thursday, so use `ISO_WEEK` with `ISO_YEAR`, never `YEAR`. Quarters (`QUARTER`) and months (`MONTH`, `MONTH_NAME`) use the calendar `YEAR` (or `YEAR_QUARTER` / `YEAR_MONTH`).
3. **Pick the right version of an item or location (SCD Type 2).**
   - Joining `VW_FACT_SALES.ITEM_KY = VW_DIM_ITEM.ITEM_KY` and `VW_FACT_SALES.LOCN_KY = VW_DIM_LOCATION.LOCN_KY` gives the version that was active on `TRANSACTION_DATE`. Use this for historical "as-was" questions (e.g. "what was sold under that brand/district at the time").
   - To group by today's current hierarchy (the usual case for a report), join on the business ID with `CURR_FLG = 'Y'`: `VW_DIM_ITEM` on `ITEM_ID` with `CURR_FLG = 'Y'`, and `VW_DIM_LOCATION` on `LOCATION_ID` with `CURR_FLG = 'Y'`.
   - Never join `VW_FACT_SALES` to `VW_DIM_ITEM` or `VW_DIM_LOCATION` on `ITEM_ID` / `LOCATION_ID` without `CURR_FLG = 'Y'`: totals by department or region will double-count items/stores with multiple SCD versions.
4. **No negative return lines in `VW_FACT_SALES`.** Silver quality gates reject `QTY <= 0` and `UNIT_PRICE < 0` into `CTL.C_REJ_TABLE` (`NEGATIVE_QTY`, `ZERO_QTY`, `NEGATIVE_PRICE`). All rows in `ANALYTICS.VW_FACT_SALES` are valid positive sales lines.
5. **Net Sales matches Gross minus Discount.** Silver quality gates reject `NET_MISMATCH` rows into `CTL.C_REJ_TABLE`, so `NET_SALES_AMT` in `ANALYTICS.VW_FACT_SALES` equals `GROSS_SALES_AMT - DISCOUNT_AMT`. Use `SUM(NET_SALES_AMT)` (or `SUM(GROSS_SALES_AMT - DISCOUNT_AMT)`).
6. **Check data freshness via `VW_FACT_SALES` and `CTL.C_BATCH_LOG`.** There is no `etl.load_runs` table. Use `SELECT MAX(TRANSACTION_DATE) FROM ANALYTICS.VW_FACT_SALES` to see the latest trading date loaded, and `CTL.C_BATCH_LOG` for pipeline run status (`STATUS`, `FILE_DATE`).
7. **Keep queries in `ANALYTICS` (and `CTL` for pipeline/rejects).** Never query `STG` (unvalidated Bronze) or `TMP` (intermediate Silver) for business metrics; use `CTL.C_REJ_TABLE` only when asked about rejected or bad records.
