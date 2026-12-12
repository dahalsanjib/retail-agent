"""Answer one question from the chat: Claude explores the warehouse and runs its own queries through tools."""

from collections.abc import AsyncIterator

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ResultMessage,
    ThinkingBlock,
    query,
)

from agent.prompts import SYSTEM_PROMPT
from agent.memory import remember, session_for
from agent.tools import ALLOWED_TOOLS, SERVER, make_server
from app.contract import Answer, Step, Usage
from app.steps import record_steps

FAILED = {
    "error_max_turns": "I needed too many steps for that one. Try asking more specifically.",
    "error_max_budget_usd": "That question hit the cost limit. Try asking more specifically.",
}


async def _as_stream(text: str):
    """In-app MCP tools need the prompt as a stream of messages, not a plain string."""
    yield {"type": "user", "message": {"role": "user", "content": text}}


def _show_thinking(turn: Answer, message: AssistantMessage) -> None:
    """Add each thinking block as a 'thinking' step, so the chat can show what Claude reasoned."""
    for block in message.content:
        if isinstance(block, ThinkingBlock) and block.thinking.strip():
            text = block.thinking.strip()
            step = Step(tool="thinking", input=" ".join(text.split())[:90])
            step.done(f"{len(text.split())} words", text)
            turn.steps.append(step)


async def answer(question: str, chat_id: str, user: str) -> AsyncIterator[Answer]:
    """Yield the answer as it grows; the UI redraws on every yield."""

    turn = Answer()
    options = ClaudeAgentOptions(
        system_prompt=SYSTEM_PROMPT,
        mcp_servers={SERVER: make_server(turn)},
        tools=[],
        allowed_tools=ALLOWED_TOOLS,
        permission_mode="dontAsk",
        setting_sources=[],
        max_budget_usd=0.50,
        max_turns=15,
        resume=session_for(user, chat_id),
        # Claude decides how much to think; "summarized" makes the SDK send the thinking text.
        thinking={"type": "adaptive", "display": "summarized"},
    )

    yield turn

    final = None
    async for message in query(prompt=_as_stream(question), options=options):
        record_steps(turn, message)
        if isinstance(message, AssistantMessage):
            _show_thinking(turn, message)
        elif isinstance(message, ResultMessage):
            final = message
            remember(user, chat_id, message.session_id)
            u = message.usage or {}
            turn.usage = Usage(
                input_tokens=u.get("input_tokens", 0),
                output_tokens=u.get("output_tokens", 0),
                cost_usd=message.total_cost_usd or 0.0,
            )
        yield turn

    if final and final.result:
        turn.text = final.result
    else:
        subtype = final.subtype if final else ""
        turn.text = FAILED.get(subtype, "Sorry, I couldn't make out an answer to that.")
    yield turn


# TODO: settingssources, max_budget_usd, max_turns, system_prompt (role, domain), user_prompt, caching, prompting techniques, formatting of prompting, sql codes
