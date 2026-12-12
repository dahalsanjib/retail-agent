import asyncio

from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, query


async def main():
    async for message in query(
        prompt="Can you check how the just check works like how it is verified whether the task is complete or not. explain shortly and simply.",
        options=ClaudeAgentOptions(
            allowed_tools=["Read", "Glob", "WebSearch", "WebFetch", "Bash"],
            permission_mode="acceptEdits",
            system_prompt="You are a professional python developer and a pro md file creator as well as a tutor who can teach his students simply, clearly and easily.",
        ),
    ):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if hasattr(block, "text"):
                    print(block.text)  # Claude's reasoning
                elif hasattr(block, "name"):
                    print(f"Tool called: {block.name}")
        elif isinstance(message, ResultMessage):
            print(f"Done: {message.subtype}")


asyncio.run(main())
