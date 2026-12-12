"""Check the warehouse tools on the real warehouse before Claude gets them.

Run inside the app container:
    docker compose exec app python -m pytest tests/test_tools.py -q
"""

import asyncio

import pytest

from agent.tools import ALLOWED_TOOLS, make_tools
from app.contract import Answer


@pytest.fixture
def turn():
    return Answer()


@pytest.fixture
def tools(turn):
    return {t.name: t for t in make_tools(turn)}


def call(tools, name, **args) -> tuple[str, bool]:
    """Call one tool the way the SDK would and return (text, is_error)."""
    result = asyncio.run(tools[name].handler(args))
    return result["content"][0]["text"], result.get("is_error", False)


# ── The tools are well described ──────────────────────────────────────────────────────────


def test_every_tool_and_input_is_described(tools):
    for t in tools.values():
        assert len(t.description) > 100, f"{t.name}: description too short"
        for field, spec in t.input_schema["properties"].items():
            assert spec.get("description"), f"{t.name}.{field} has no description"


def test_only_warehouse_tools_are_allowed(tools):
    assert sorted(ALLOWED_TOOLS) == sorted(f"mcp__warehouse__{name}" for name in tools)


# ── describe_table ────────────────────────────────────────────────────────────────────────


def test_describe_lists_every_table(tools):
    text, error = call(tools, "describe_table")
    assert not error
    assert "ANALYTICS.VW_FACT_SALES" in text and "ANALYTICS.VW_DIM_ITEM" in text


def test_describe_one_table_forgives_case_and_schema(tools):
    text, error = call(tools, "describe_table", table="dim_item")
    assert not error
    assert "DEPARTMENT" in text and "CURR_FLG" in text


def test_describe_unknown_table_hints(tools):
    text, error = call(tools, "describe_table", table="VW_DIM_ITEMS")
    assert error
    assert "VW_DIM_ITEM" in text and "describe_table" in text


# ── sample_values ─────────────────────────────────────────────────────────────────────────


def test_sample_values_finds_the_stored_spelling(tools):
    text, error = call(
        tools,
        "sample_values",
        table="VW_DIM_ITEM",
        column="DEPARTMENT",
        search="womens wear",
    )
    assert not error and "Womenswear" in text


def test_sample_values_without_search_lists_values(tools):
    text, error = call(
        tools, "sample_values", table="VW_DIM_LOCATION", column="LOCATION_TYPE"
    )
    assert not error and "Web Store" in text


def test_sample_values_unknown_column_hints(tools):
    text, error = call(tools, "sample_values", table="VW_DIM_ITEM", column="DEPT")
    assert error and "describe_table" in text


def test_sample_values_refuses_sql_in_names(tools):
    text, error = call(
        tools, "sample_values", table="VW_DIM_ITEM; DROP TABLE X", column="DEPARTMENT"
    )
    assert error


# ── run_query ─────────────────────────────────────────────────────────────────────────────


def test_run_query_returns_rows_and_fills_the_turn(tools, turn):
    text, error = call(
        tools, "run_query", sql="SELECT COUNT(*) AS lines FROM ANALYTICS.VW_FACT_SALES"
    )
    assert not error and text.startswith("1 rows")
    assert turn.rows and turn.sql


def test_run_query_caps_at_100_rows(tools, turn):
    text, error = call(
        tools, "run_query", sql="SELECT DATE_KEY FROM ANALYTICS.VW_DIM_DATE"
    )
    assert not error and "cut at 100" in text
    assert len(turn.rows) == 100


def test_run_query_blocks_writes(tools, turn):
    text, error = call(tools, "run_query", sql="DELETE FROM ANALYTICS.VW_FACT_SALES")
    assert error and turn.blocked


def test_run_query_bad_column_hints(tools):
    text, error = call(
        tools, "run_query", sql="SELECT NOPE FROM ANALYTICS.VW_FACT_SALES"
    )
    assert error and "describe_table" in text


def test_run_query_wrong_spelling_hints(tools):
    sql = (
        "SELECT SUM(f.NET_SALES_AMT) AS net_sales FROM ANALYTICS.VW_FACT_SALES f "
        "JOIN ANALYTICS.VW_DIM_ITEM i ON i.ITEM_KY = f.ITEM_KY WHERE i.DEPARTMENT = 'Womens wear'"
    )
    text, error = call(tools, "run_query", sql=sql)
    assert not error and "sample_values" in text


def test_missing_input_is_a_fixable_error(tools):
    text, error = call(tools, "run_query")
    assert error and "sql" in text
