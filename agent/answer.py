"""Answer one question from the chat: Claude explores the warehouse and runs its own queries through tools."""

from agent import guards
from agent.memory import NotOwner, latest_load, remember, session_for
from agent.prompts import SYSTEM_PROMPT
from agent.report import REPORT_WRITER
from agent.tools import ALLOWED_TOOLS, SERVER, make_server
from app.contract import Answer, Step, Usage
from app.steps import record_steps
from claude_agent_sdk import (
    AssistantMessage,
    SystemMessage,
    ClaudeAgentOptions,
    ResultMessage,
    ThinkingBlock,
    HookMatcher,
    query,
)


import asyncio
from collections.abc import AsyncIterator

FAILED = {
    "error_max_turns": "I needed too many steps for that one. Try asking more specifically.",
    "error_max_budget_usd": "That question hit the cost limit. Try asking more specifically.",
}


def _response_text(response) -> str:
    """The tool's text: the SDK passes it as content blocks, or a dict holding them."""
    if isinstance(response, dict):
        response = response.get("content")
    if isinstance(response, list):
        return "\n".join(b.get("text", "") for b in response if isinstance(b, dict))
    if isinstance(response, str):
        return response
    raise ValueError(f"unexpected tool_response: {type(response).__name__}")


def pii_mask(turn: Answer):
    """PostToolUse on run_query and sample_values: Claude only ever reads the masked copy."""

    async def mask_output(input_data, tool_use_id, context):
        if turn.rows:  # the tool put its rows under the answer before this hook ran
            turn.rows, _ = guards.mask_rows(turn.rows)
        column = input_data["tool_input"].get("column") or ""
        clean, masked = guards.mask_tool_text(
            _response_text(input_data.get("tool_response")), column
        )
        if not masked:
            return {}
        summary, _, rest = clean.partition("\n")
        return {
            "hookSpecificOutput": {
                "hookEventName": "PostToolUse",
                "updatedToolOutput": [
                    {
                        "type": "text",
                        "text": f"{summary}, {masked} personal values masked\n{rest}",
                    }
                ],
            }
        }

    return mask_output


async def _as_stream(text: str):
    """In-app MCP tools need the prompt as a stream of messages, not a plain string."""
    yield {"type": "user", "message": {"role": "user", "content": text}}


def _show_thinking(turn: Answer, message: AssistantMessage) -> None:
    """Add each thinking block as a 'thinking' step, so the chat can show what Claude reasoned."""
    if getattr(message, "parent_tool_use_id", None):
        return

    for block in message.content:
        if isinstance(block, ThinkingBlock) and block.thinking.strip():
            text = block.thinking.strip()
            step = Step(tool="thinking", input=" ".join(text.split())[:90])
            step.done(f"{len(text.split())} words", text)
            turn.steps.append(step)


async def deny_unsafe_sql(input_data, tool_use_id, context):
    """PreToolUse on run_query: check_sql runs before every query, whatever Claude intended."""
    sql = input_data["tool_input"].get("sql", "")
    reason = guards.check_sql(sql)
    guards.log_decision("sql", sql, reason)
    if reason is None:
        return {}
    return {
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": f"Refused: {reason}.",
        }
    }


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""

    turn = Answer()
    yield turn

    loaded_at = await asyncio.to_thread(latest_load)
    try:
        resume, spent, note = session_for(user, chat_id, loaded_at)
    except NotOwner:
        turn.blocked = "chat not found"  # same as a chat that doesn't exist
        yield turn
        return

    reason, guard_cost = await guards.check_question(question)
    guards.log_decision("question", question, reason)
    if reason:
        turn.blocked = reason
        turn.usage = Usage(cost_usd=guard_cost)
        yield turn
        return

    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        mcp_servers={SERVER: make_server(turn)},
        tools=["Agent"],
        agents={"report-writer": REPORT_WRITER},
        allowed_tools=["Agent", *ALLOWED_TOOLS],
        env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"},
        permission_mode="dontAsk",
        setting_sources=[],
        max_budget_usd=0.50,
        max_turns=15,
        resume=resume,
        thinking={"type": "adaptive", "display": "summarized"},
        hooks={
            "PreToolUse": [
                HookMatcher(
                    matcher=f"mcp__{SERVER}__run_query",
                    hooks=[deny_unsafe_sql],
                    on_failure="block",
                )
            ],
            "PostToolUse": [
                HookMatcher(
                    matcher=f"mcp__{SERVER}__run_query|mcp__{SERVER}__sample_values",
                    hooks=[pii_mask(turn)],
                )
            ],
        },
    )

    final = None
    async for message in query(prompt=_as_stream(question), options=options):
        if isinstance(message, SystemMessage) and message.subtype == "thinking_tokens":
            continue
        record_steps(turn, message)
        if isinstance(message, AssistantMessage):
            _show_thinking(turn, message)
        elif isinstance(message, ResultMessage):
            final = message
            total = message.total_cost_usd or 0.0
            remember(user, chat_id, message.session_id, loaded_at, total)
            u = message.usage or {}
            turn.usage = Usage(
                input_tokens=u.get("input_tokens", 0),
                output_tokens=u.get("output_tokens", 0),
                # On resume the SDK reports the session's running total; take off earlier answers.
                cost_usd=(total - spent if total >= spent else total) + guard_cost,
            )
        yield turn

    if final and final.result:
        text = guards.mask_text(final.result)
        turn.text = f"{note}\n\n{text}" if note else text
    else:
        subtype = final.subtype if final else ""
        turn.text = FAILED.get(subtype, "Sorry, I couldn't make out an answer to that.")
    yield turn
