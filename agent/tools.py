"""The warehouse tools Claude uses from day 4, served from an MCP server inside the app."""

import asyncio
import difflib
import json
from functools import lru_cache
from typing import Annotated, Literal

from claude_agent_sdk import create_sdk_mcp_server, tool
from pydantic import BaseModel, Field, ValidationError

from agent import db, guards
from app.contract import Answer, Chart

SERVER = "warehouse"
MAX_VALUES = 20
MAX_CHART_ROWS = 60
TOOL_NAMES = ("describe_table", "sample_values", "run_query", "show_chart", "ask_user")
ALLOWED_TOOLS = [f"mcp__{SERVER}__{name}" for name in TOOL_NAMES]


class Hint(Exception):
    """A problem Claude can fix by itself; the message says what to do or which tool to call."""


class DescribeTableInput(BaseModel):
    table: Annotated[
        str | None,
        Field(
            description="Table or view name, e.g. 'VW_DIM_ITEM' or 'ANALYTICS.VW_DIM_ITEM'. "
            "Case doesn't matter. Leave it out to list every table you can use."
        ),
    ] = None


class SampleValuesInput(BaseModel):
    table: Annotated[
        str,
        Field(
            description="Table or view that holds the column, e.g. 'VW_DIM_ITEM' or 'ANALYTICS.VW_DIM_ITEM'. "
        ),
    ]
    column: Annotated[
        str,
        Field(
            description="Column to list values from e.g. 'DEPARTMENT' or 'DISTRICT_NAME'."
        ),
    ]
    search: Annotated[
        str | None,
        Field(
            description="Optional: the word as the manager typed it, e.g. 'womens wear'. "
            "Matching ignores case, spaces and punctuation. Leave it out to see the first 20 values."
        ),
    ] = None


class RunQueryInput(BaseModel):
    sql: Annotated[
        str,
        Field(
            description=f"One read-only Snowflake SELECT (WITH ... SELECT is fine) using fully qualified names such as ANALYTICS.VW_FACT_SALES. Aggregate in SQL: at most {db.MAX_ROWS} rows come back."
        ),
    ]


class ShowChartInput(BaseModel):
    type: Annotated[
        Literal["bar", "line"],
        Field(
            description="'line' for a trend over time (days, weeks, months); "
            "'bar' to compare categories (departments, regions, stores)."
        ),
    ]
    x: Annotated[
        str,
        Field(
            description="Column of your last run_query result for the x-axis, e.g. 'month' "
            "or 'region'. Rows are drawn in the order the query returned them."
        ),
    ]
    y: Annotated[
        str,
        Field(
            description="Numeric column of your last run_query result to plot, e.g. 'net_sales'."
        ),
    ]
    partial_last: Annotated[
        bool,
        Field(
            description="True when the last period isn't complete yet (e.g. the current month "
            "so far); it is drawn dashed."
        ),
    ] = False


class AskUserInput(BaseModel):
    question: Annotated[str, Field(description="The short clarifying question.")]
    choices: Annotated[
        list[str],
        Field(
            min_length=2,
            max_length=3,
            description="2 or 3 choices, each a complete question "
            "naming the metric and period, e.g. 'What are total net sales for Q4 2026 so far?'",
        ),
    ]


DESCRIBE_TABLE = (
    "List the warehouse tables, or the columns of one table. "
    "Returns: with no table, every table and view you can query as SCHEMA.NAME with its type; "
    "with a table, each column's name and data type (plus its comment when it has one). "
    "Use it when you aren't sure which table holds what you need or what a column is called, "
    "before writing SQL that depends on it."
)
SAMPLE_VALUES = (
    "List up to 20 distinct values stored in one column, to check spelling before you filter. "
    "Returns the values exactly as stored, e.g. ['Womenswear'] for a search of 'womens wear'. "
    "Use it whenever the question names a department, class, subclass, brand, colour, size, "
    "location, district, region or location type, then filter on the exact value it returns."
)
RUN_QUERY = (
    "Run one read-only Snowflake SELECT on the warehouse. "
    f"Returns the row count on the first line, then up to {db.MAX_ROWS} rows as JSON with lowercase column "
    "names. A failed query comes back as an error with a hint saying what to fix. "
    "Use it once you know the tables, columns and exact values. The rows of your last successful "
    "call are shown to the manager under your answer."
)
SHOW_CHART = (
    "Draw a bar or line chart of your last run_query result under your answer. "
    "Returns 'Chart ready' or an error saying what to fix. "
    "Use it when the answer compares 3 or more categories or shows a trend over 3 or more "
    "periods; skip it for single numbers. Call it after the run_query whose rows it charts."
)
ASK_USER = (
    "Ask the manager one clarifying question with 2 or 3 clickable choices. Returns a "
    "confirmation. Use it when the question could mean different things (which metric, period "
    "or part of the business) and the conversation doesn't settle it. Run no queries first."
)


# Helpers
def _kind(message: str) -> str:
    """The kind of Snowflake error, so Claude picks the right next step."""
    m = message.lower()
    if "timeout" in m or "canceled" in m:
        return "timeout"
    if "insufficient privileges" in m:
        return "permission"
    return "validation"


def _text(text: str) -> dict:
    return {"content": [{"type": "text", "text": text}]}


def _error(text: str) -> dict:
    return {
        "content": [{"type": "text", "text": guards.mask_text(text)}],
        "is_error": True,
    }


async def _rows(
    sql: str, params: tuple | None = None, limit: int = db.MAX_ROWS
) -> list[dict]:
    """Run blocking Snowflake work in a thread so the app stays responsive."""
    return await asyncio.to_thread(db.run, sql, params, limit)


@lru_cache(maxsize=1)
def _catalog() -> dict[str, str]:
    """Every table and view the agent's role can read: {'ANALYTICS.VW_FACT_SALES': 'VIEW', …}."""
    rows = db.run(
        "SELECT table_schema, table_name, table_type FROM INFORMATION_SCHEMA.TABLES "
        "WHERE table_schema IN ('ANALYTICS', 'CTL') ORDER BY table_schema, table_name",
        limit=500,
    )
    return {f"{r['table_schema']}.{r['table_name']}": r["table_type"] for r in rows}


@lru_cache(maxsize=64)
def _columns(table: str) -> tuple[dict, ...]:
    """The columns of one known table, in order."""
    schema, name = table.split(".")
    rows = db.run(
        "SELECT column_name, data_type, comment FROM INFORMATION_SCHEMA.COLUMNS "
        "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
        (schema, name),
        limit=500,
    )
    return tuple(rows)


def _close(word: str, options: list[str]) -> str:
    matches = difflib.get_close_matches(word, options, n=3, cutoff=0.5)
    return f" Did you mean {', '.join(matches)}?" if matches else ""


def _resolve(name: str) -> str:
    """Turn the table name Claude typed into a known 'SCHEMA.TABLE', or raise a Hint."""
    catalog = _catalog()
    parts = name.replace('"', "").strip().upper().split(".")
    short, schema = parts[-1], (parts[-2] if len(parts) >= 2 else None)
    for candidate in (short, f"VW_{short}"):  # 'dim_item' finds VW_DIM_ITEM too
        found = [
            full
            for full in catalog
            if full.split(".")[1] == candidate
            and (schema is None or full.split(".")[0] == schema)
        ]
        if len(found) == 1:
            return found[0]
    shorts = [full.split(".")[1] for full in catalog]
    raise Hint(
        f"No table called '{name}'.{_close(short, shorts)} "
        "Call describe_table with no table to list every table you can use."
    )


def _column(table: str, column: str) -> str:
    """Turn the column name Claude typed into a real column of the table, or raise a Hint."""
    names = [c["column_name"] for c in _columns(table)]
    wanted = column.replace('"', "").strip().upper()
    if wanted in names:
        return wanted
    raise Hint(
        f"{table} has no column '{column}'.{_close(wanted, names)} "
        f"Call describe_table with table '{table}' to see its columns."
    )


def _sql_hint(message: str) -> str:
    """Turn a Snowflake error into the next step Claude should take."""
    m = message.lower()
    if "invalid identifier" in m:
        return "A column name is wrong. Call describe_table with that table to see its columns."
    if "does not exist or not authorized" in m:
        return "A table name is wrong or not allowed. Call describe_table with no table to list them."
    if "syntax error" in m:
        return "Fix the Snowflake SQL syntax and call run_query again."
    if "division by zero" in m:
        return "Divide with DIV0(a, b) and call run_query again."
    if "timeout" in m or "canceled" in m:
        return "Don't run the same query again: aggregate more in SQL or narrow the period."
    return "Read the error, fix the SQL and call run_query again."


def _failure(error: Exception, turn: Answer) -> dict:
    """Turn any problem into an is_error result: the kind first, then what to do next."""
    if isinstance(error, ValidationError):
        first = error.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "input"
        return _error(
            f"Error (validation): bad input: {where}: {first['msg']}. Check the parameters and call again."
        )
    if isinstance(error, Hint):
        return _error(f"Error (validation): {error}")
    if isinstance(error, db.Blocked):
        return _error(
            f"Error (permission): {error} Don't retry: tell the manager you can only read data."
        )
    if isinstance(error, db.QueryError):
        return _error(
            f"Error ({_kind(str(error))}): {error}\nHint: {_sql_hint(str(error))}"
        )
    if isinstance(error, db.WarehouseUnavailable):
        return _error(
            f"Error (unavailable): {error}\nDon't retry: tell the manager the data is unavailable."
        )
    raise error


# tools
def make_tools(turn: Answer) -> list:
    """Build the tools for one question; run_query puts its rows and SQL on that turn."""

    @tool("describe_table", DESCRIBE_TABLE, DescribeTableInput.model_json_schema())
    async def describe_table(args: dict) -> dict:
        try:
            inp = DescribeTableInput.model_validate(args)
            if not inp.table:
                catalog = await asyncio.to_thread(_catalog)
                lines = [f"{full} ({kind.lower()})" for full, kind in catalog.items()]
                return _text(
                    f"{len(lines)} tables you can query:\n"
                    + "\n".join(lines)
                    + "\nCall describe_table with one of them to see its columns."
                )
            table = await asyncio.to_thread(_resolve, inp.table)
            cols = await asyncio.to_thread(_columns, table)
        except Exception as error:
            return _failure(error, turn)
        lines = [
            f"{c['column_name']} {c['data_type']}"
            + (f": {c['comment']}" if c.get("comment") else "")
            for c in cols
        ]
        return _text(f"{table}: {len(cols)} columns\n" + "\n".join(lines))

    @tool("sample_values", SAMPLE_VALUES, SampleValuesInput.model_json_schema())
    async def sample_values(args: dict) -> dict:
        try:
            inp = SampleValuesInput.model_validate(args)
            table = await asyncio.to_thread(_resolve, inp.table)
            column = await asyncio.to_thread(_column, table, inp.column)

            sql = f'SELECT DISTINCT "{column}" AS value FROM {table} WHERE "{column}" IS NOT NULL'
            params = None

            if inp.search:
                key = "".join(ch for ch in inp.search.upper() if ch.isalnum())
                sql += f""" AND REGEXP_REPLACE(UPPER("{column}"::STRING), '[^A-Z0-9]', '') LIKE %s"""
                params = (f"%{key}%",)
            rows = await _rows(sql + " ORDER BY 1", params, limit=MAX_VALUES + 1)
        except Exception as error:
            return _failure(error, turn)

        values = [r["value"] for r in rows[:MAX_VALUES]]
        where = f"{table}.{column}" + (
            f" matching '{inp.search}'" if inp.search else ""
        )

        if not values:
            return _error(
                f"No values in {where}. Call sample_values without search to see what is stored, or try a shorter word."
            )

        more = (
            " (more exist; add or change search to narrow)"
            if len(rows) > MAX_VALUES
            else ""
        )
        return _text(
            f"{len(values)} values in {where}{more}:\n{json.dumps(values, default=str)}\n"
            "Filter on these exact spellings."
        )

    @tool("run_query", RUN_QUERY, RunQueryInput.model_json_schema())
    async def run_query(args: dict) -> dict:
        try:
            inp = RunQueryInput.model_validate(args)
            rows = await _rows(inp.sql, limit=db.MAX_ROWS + 1)
        except Exception as error:
            return _failure(error, turn)

        cut = len(rows) > db.MAX_ROWS
        rows = rows[: db.MAX_ROWS]
        # New rows replace any chart drawn from the previous query's rows.
        turn.rows, turn.sql, turn.chart = rows, inp.sql, None
        head = f"{len(rows)} rows" + (
            f" (cut at {db.MAX_ROWS}: aggregate more or add LIMIT)" if cut else ""
        )
        if all(
            value is None for row in rows for value in row.values()
        ):  # no rows, or only NULLs
            head += (
                "\nHint: nothing matched your filters. If you filtered on a name the manager "
                "typed, check its spelling with sample_values before saying there were no sales."
            )
        return _text(head + "\n" + json.dumps(rows, default=str))

    @tool("show_chart", SHOW_CHART, ShowChartInput.model_json_schema())
    async def show_chart(args: dict) -> dict:
        try:
            inp = ShowChartInput.model_validate(args)
        except ValidationError as error:
            return _failure(error, turn)

        rows = turn.rows or []
        if len(rows) < 2:
            return _error(
                "Nothing to chart: your last run_query returned fewer than 2 rows. "
                "Run a query with one row per category or period first."
            )
        columns = list(rows[0])
        for name in (inp.x, inp.y):
            if name not in columns:
                return _error(
                    f"'{name}' isn't a column of your last result ({', '.join(columns)}). "
                    "Use one of those names exactly."
                )
        values = [row[inp.y] for row in rows]
        if not all(v is None or isinstance(v, (int, float)) for v in values):
            return _error(f"'{inp.y}' isn't numeric. Pick a numeric column for y.")
        if any(v is not None and v < 0 for v in values):
            return _error(
                "The chart can't show negative values. Answer with the table only."
            )
        if len(rows) > MAX_CHART_ROWS:
            return _error(
                f"Too many rows for a readable chart (max {MAX_CHART_ROWS}). Aggregate further, "
                "e.g. by month, and run the query again, or skip the chart."
            )

        turn.chart = Chart(
            type=inp.type, x=inp.x, y=[inp.y], partial_last=inp.partial_last
        )
        return _text(
            f"Chart ready: {inp.type} of {inp.y} by {inp.x} over {len(rows)} rows. "
            "It shows under your answer."
        )

    @tool("ask_user", ASK_USER, AskUserInput.model_json_schema())
    async def ask_user(args: dict) -> dict:
        try:
            inp = AskUserInput.model_validate(args)
        except ValidationError as error:
            return _failure(error, turn)
        turn.choices = inp.choices
        return _text(
            "The choices are shown as buttons. End your turn: reply with the question only."
        )

    return [describe_table, sample_values, run_query, show_chart, ask_user]


def make_server(turn: Answer):
    """The in-app MCP server Claude reaches as mcp__warehouse__<tool>."""
    return create_sdk_mcp_server(name=SERVER, version="1.0.0", tools=make_tools(turn))
