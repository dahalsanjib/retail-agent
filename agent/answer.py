"""Answer one question from the chat; day 1 connects Claude here."""

import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    TextBlock,
    query,
)

from agent import db
from agent.prompts import SYSTEM_PROMPT
from agent.reply import SqlReply
from app.contract import Answer, Step, Usage
from app.steps import record_steps

RETRIES = 3


def _add_usage(turn: Answer, result: ResultMessage) -> None:
    """Add one pass's tokens and cost to the answer's running total."""
    u = result.usage or {}
    total = turn.usage or Usage()
    turn.usage = Usage(
        input_tokens=total.input_tokens + u.get("input_tokens", 0),
        output_tokens=total.output_tokens + u.get("output_tokens", 0),
        cost_usd=total.cost_usd + (result.total_cost_usd or 0.0),
    )


async def _ask(
    prompt: str, options: ClaudeAgentOptions, turn: Answer
) -> tuple[ResultMessage | None, str]:
    """Run one Claude pass; log its messages on the turn and return its result and text."""

    result, texts = None, []
    async for message in query(prompt=prompt, options=options):
        record_steps(turn, message)
        if isinstance(message, AssistantMessage):
            texts += [b.text for b in message.content if isinstance(b, TextBlock)]
        elif isinstance(message, ResultMessage):
            result = message
            _add_usage(turn, message)
    return result, "\n\n".join(texts).strip()


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""

    turn = Answer()
    out = SqlReply()
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        tools=[],
        permission_mode="dontAsk",
        setting_sources=[],
        max_budget_usd=0.50,
        output_format={"type": "json_schema", "schema": SqlReply.model_json_schema()},
    )

    prompt = question

    for _ in range(RETRIES):
        result, _text = await _ask(prompt, options, turn)
        if result is None or not result.structured_output:
            turn.text = (
                "Sorry, I couldn't work out an answer to that. Please try rephrasing."
            )
            yield turn
            return

        out = SqlReply.model_validate(result.structured_output)
        options = dataclasses.replace(options, resume=result.session_id)

        if not out.sql:
            turn.text = out.reply or "Sorry, I couldn't work out an answer to that."
            yield turn
            return

        step = Step(
            tool="run SQL",
            input=" ".join(out.sql.split())[:90],
            full_input={"sql": out.sql},
            by="app",
        )
        turn.steps.append(step)
        turn.sql = out.sql
        yield turn

        try:
            rows = await asyncio.to_thread(db.run, out.sql)
        except db.Blocked as error:
            step.done(str(error), ok=False)
            turn.blocked = str(error)
            turn.text = "I can only read data frm the warehouse, so I didn't run that."
            yield turn
            return
        except db.QueryError as error:
            step.done(str(error), ok=False)
            prompt = (
                f"That query failed in Snowflake with this error:\n{error}\n"
                "Fix the SQL and send the corrected query."
            )
            yield turn
            continue
        except db.WarehouseUnavailable as error:
            step.done(str(error), ok=False)
            turn.text = (
                "The warehouse can't be reached right now, so I couldn't run the query."
            )
            yield turn
            return

        step.done(f"{len(rows)} rows", rows)
        break
    else:
        turn.text = (
            f"Sorry, I couldn't write a working query after {RETRIES} tries. "
            "Try asking in a different way."
        )
        yield turn
        return

    turn.rows = rows
    cut = f" (only the first {db.MAX_ROWS})" if len(rows) == db.MAX_ROWS else ""
    prompt = (
        f"The query returned these rows{cut}:\n{json.dumps(rows, default=str)}\n\n"
        "Answer the manager's question in one to three sentences, using only these numbers. "
        "Follow the answering part of <format>."
    )
    _result, text = await _ask(
        prompt,
        dataclasses.replace(options, output_format=None, resume=result.session_id),
        turn,
    )
    turn.text = text or "The query ran; the rows are below."
    yield turn


# TODO: settingssources, max_budget_usd, max_turns, system_prompt (role, domain), user_prompt, caching, prompting techniques, formatting of prompting, sql codes
