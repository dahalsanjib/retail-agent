# Warehouse Schema

The reporting layer of the retail warehouse, in the `ANALYTICS` schema of Snowflake (`RETAIL_DW` database), built on top of the Gold (`TGT`) dimensional star schema. Read `rules.md` before writing SQL against it.

## ANALYTICS.VW_FACT_SALES

One row per valid transaction line: one item, at one location, on one day.

| Column             | Meaning                                                                                      |
| ------------------ | -------------------------------------------------------------------------------------------- |
| `DATE_KEY`         | Joins `VW_DIM_DATE.DATE_KEY` (YYYYMMDD)                                                      |
| `TRANSACTION_DATE` | Calendar date of the transaction                                                             |
| `ITEM_KY`          | Joins `VW_DIM_ITEM.ITEM_KY`: the item version active on `TRANSACTION_DATE`                   |
| `LOCN_KY`          | Joins `VW_DIM_LOCATION.LOCN_KY`: the location version active on `TRANSACTION_DATE`           |
| `TXN_ID`           | The basket. One transaction can have several lines                                           |
| `TXN_LINE_NO`      | Line number within the transaction                                                           |
| `UNITS`            | Units sold (positive integer; invalid/negative/zero lines are rejected to `CTL.C_REJ_TABLE`) |
| `UNIT_PRICE`       | Selling price per unit                                                                       |
| `GROSS_SALES_AMT`  | `UNITS * UNIT_PRICE`, before discount                                                        |
| `DISCOUNT_AMT`     | Discount on the line                                                                         |
| `NET_SALES_AMT`    | Gross minus discount, as loaded; see `rules.md`                                              |

## ANALYTICS.VW_DIM_DATE

One row per calendar day.
`DATE_KEY`, `CALENDAR_DATE`, `DAY_OF_WEEK`, `DAY_NAME`, `ISO_WEEK`, `ISO_YEAR`, `ISO_WEEK_YEAR`, `MONTH`, `MONTH_NAME`, `QUARTER`, `YEAR`, `YEAR_QUARTER`, `YEAR_MONTH`, `WEEKEND_FLAG`.

## ANALYTICS.VW_DIM_ITEM

One row per item **version** (SCD Type 2, denormalized with subclass). Hierarchy: `DEPARTMENT` → `CLASS` → `SUBCLASS_NAME` (`SUBCLASS_ID`) → item. `SIZE`, `COLOUR`, `BRAND`, `UNIT_COST`, `UNIT_PRICE`, and `STATUS` sit on the item.
`ITEM_KY` (surrogate), `ITEM_ID` (the business item), `ITEM_NAME`, `ITEM_DESCRIPTION`, `DEPARTMENT`, `CLASS`, `SUBCLASS_ID`, `SUBCLASS_NAME`, `SIZE`, `COLOUR`, `BRAND`, `UNIT_COST`, `UNIT_PRICE`, `STATUS`, `EFF_FROM_DT`, `EFF_TO_DT`, `CURR_FLG` (`'Y'` / `'N'`).

## ANALYTICS.VW_DIM_LOCATION

One row per location **version** (SCD Type 2, denormalized with district). Hierarchy: `REGION` → `DISTRICT_NAME` (`DISTRICT_ID`) → location. `LOCATION_TYPE` is `'Physical Store'` or `'Web Store'`; the web store belongs to a district like any other location.
`LOCN_KY` (surrogate), `LOCATION_ID`, `LOCATION_NAME`, `LOCATION_TYPE`, `CITY`, `DISTRICT_ID`, `DISTRICT_NAME`, `REGION`, `EFF_FROM_DT`, `EFF_TO_DT`, `CURR_FLG` (`'Y'` / `'N'`).

## CTL.C_BATCH_LOG

One row per pipeline step execution:
`BATCH_ID`, `STEP_NAME`, `SOURCE_NAME`, `TARGET_NAME`, `FILE_DATE`, `STATUS`, `ROWS_READ`, `ROWS_LOADED`, `ROWS_REJECTED`, `START_TS`, `END_TS`, `ELAPSED_SEC`, `FAILURE_REASON`, `REC_INS_TS`.

## CTL.C_REJ_TABLE

One row per record rejected by Silver quality gates:
`FEED_NAME`, `SRC_FILE_NM`, `FILE_DATE`, `SRC_ROW_NUM`, `RULE_ID`, `REASON_CODE`, `RAW_ROW`, `ROW_HASH`, `BATCH_ID`, `REC_INS_TS`.
