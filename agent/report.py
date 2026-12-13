"""The report writer: first as one focused call, then as a subagent the main agent calls."""

import json

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, ResultMessage, query

from agent.prompts import REPORT_WRITER_PROMPT


async def write_report(question: str, period: str, rows: list[dict]) -> str:
    """One call, no tools, one turn: the brief and the rows in, a report or an error line out."""
    options = ClaudeAgentOptions(
        system_prompt=REPORT_WRITER_PROMPT,
        tools=[],
        setting_sources=[],
        permission_mode="dontAsk",
        max_turns=1,
        max_budget_usd=0.10,
    )
    brief = f"Question: {question}\nPeriod: {period}\nRows:\n{json.dumps(rows, default=str)}"
    report = ""
    async for message in query(prompt=brief, options=options):
        if isinstance(message, ResultMessage):
            report = (message.result or "").strip()
    return (
        report or "error empty_report: the writer returned nothing"
    )  # never an empty success


REPORT_WRITER = AgentDefinition(
    description="Writes a short sales report from rows you already fetched. Use it for any summary, "
    "report or overview of a period. Hand it the question, the period (exact dates) and the exact "
    "rows from run_query as JSON, not a summary of them.",
    prompt=REPORT_WRITER_PROMPT,
    tools=[],
)
