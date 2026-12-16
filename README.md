# Retail agent

A chat app that answers questions about a retail sales warehouse in plain English. Store and
regional managers ask things like "What were net sales in Womenswear in Q3 2026?" and the agent
finds the right tables, writes Snowflake SQL, runs it on a read-only role and answers with the
numbers, the rows and, where it helps, a chart.

Built over the Ycotek bootcamp's AI module with the Claude Agent SDK (Python), FastAPI and
Snowflake. The data is a Nepali apparel chain: stores grouped into districts and regions, a web
store, and money in rupees.

## Running it

You need Docker, [just](https://just.systems/man/en/packages.html), Anthropic credentials and a
Snowflake account with the `RETAIL_DW` warehouse.

```bash
cp .env.example .env     # fill in the Anthropic and Snowflake settings
just start               # builds the image and serves the chat
```

Then open http://localhost:8501. The folder is mounted into the container, so code changes reload
by themselves.

```bash
just stop                                                    # stop everything
docker compose exec app python -m pytest tests/ -q           # tool tests against Snowflake
```

`.env`, `.secrets/` (the Snowflake private key) and `.home/` (session transcripts and logs) are
git-ignored.

## How a question is answered

1. **Input guard** (`agent/guards.py`). A regex refuses obvious prompt injection and requests for
   contact details at no cost. Anything else goes to a small Claude classifier that labels the
   question as a store question, off topic, an injection attempt or a request for personal data.
   Refused questions never reach the agent, and the page shows why.
2. **Agent** (`agent/answer.py`). Claude runs with no built-in tools except `Agent`, a fixed
   budget and turn limit, and only the warehouse tools below. Earlier chat turns are resumed from
   the saved SDK session, so follow-up questions work.
3. **SQL guard.** A `PreToolUse` hook checks every query before it runs: one statement, starting
   with SELECT or WITH, with no write keywords. Every decision, allowed or refused, is appended to
   `.home/decisions.jsonl`.
4. **Masking.** A `PostToolUse` hook rewrites query and sample results before Claude reads them.
   `FULL_NAME`, `EMAIL` and `PHONE` become `[NAME]`, `[EMAIL]` and `[PHONE]`, and emails or Nepali
   mobile numbers inside any other text are masked by pattern. The table under the answer and the
   decision log are masked too.
5. **Reports.** For a summary of a period, the main agent fetches the rows and hands them to a
   report-writer subagent that has no tools and writes from those rows only. The main agent then
   checks the numbers before answering. If the period has no data, the writer returns a typed
   error instead of a report.

## Warehouse tools

Served from an MCP server inside the app (`agent/tools.py`), named `mcp__warehouse__<tool>`:

| Tool | What it does |
|---|---|
| `describe_table` | Lists the readable tables in `ANALYTICS` and `CTL`, or the columns of one table |
| `sample_values` | Up to 20 stored values of a column, with a search that ignores case, spaces and punctuation, so "womens wear" finds `Womenswear` |
| `run_query` | Runs one read-only SELECT and returns up to 50 rows |
| `show_chart` | Draws a bar or line chart from the last query's rows |
| `ask_user` | Asks a clarifying question with two or three clickable choices |

Errors come back as text Claude can act on, starting with their kind (`validation`, `timeout`,
`permission`, `unavailable`) and a hint, such as which table or column name was meant.

## Day by day

Days follow the course modules. Each one builds on the code from the day before.

### Day 1: Agent SDK basics
- Replaced the placeholder in `agent/answer.py` with `query()` from `claude_agent_sdk`, streaming
  `AssistantMessage` and `ResultMessage` objects into the `Answer` the page draws.
- Let Claude use built-in tools (`Read`, `Bash`, `Glob`) on the `playground/` bug exercise, then
  fixed `calculate_average` and `get_user_name` so an empty list and `None` no longer crash.
- `app/steps.py` (`record_steps`) turns every `ToolUseBlock` and `ToolResultBlock` into a step in
  the chat.

### Day 2: Prompting and structured output
- `agent/prompts.py` builds `SYSTEM_PROMPT` from `docs/rules.md` and `docs/metrics.md` wrapped in
  XML tags, plus `<role>`, `<scope>`, `<sql_rules>`, `<answer_rules>` and `<format>` sections.
- The agent was locked down: `tools=[]`, `permission_mode="dontAsk"`, `setting_sources=[]` and
  `max_budget_usd=0.50`.
- Claude returned a `SqlReply` Pydantic model (`sql`, `explanation`, `reply`) through
  `output_format={"type": "json_schema", ...}`. The SQL was shown, not run.

### Day 3: Tools by hand, on Snowflake
- `agent/db.py`: one shared `snowflake.connector` connection behind a `threading.Lock`, signed in
  with a password or a key pair read from `SNOWFLAKE_PRIVATE_KEY_FILE`. `run(sql, params, limit)`
  refuses anything not starting with SELECT or WITH, uses `DictCursor` and `fetchmany`, lowercases
  column names and turns `Decimal` and dates into JSON values. Errors become `QueryError`,
  `Blocked` or `WarehouseUnavailable`.
- A read-only Snowflake role `RETAIL_AGENT_RO` on its own warehouse, with `QUERY_TAG` set.
- `answer.py` ran two passes. Pass 1 asked for `SqlReply`; the app ran the SQL itself in
  `asyncio.to_thread`, and on a Snowflake error resumed the session with the error, up to 3
  tries. Pass 2 resumed again with the rows and asked for the written answer.
- The prompt was rewritten for Snowflake names (`ANALYTICS.VW_FACT_SALES`, `CURR_FLG = 'Y'`,
  periods anchored to `MAX(TRANSACTION_DATE)`).

### Day 4: Agent SDK tools and MCP
- `agent/tools.py`: `make_tools(turn)` builds four `@tool` functions bound to the current
  `Answer`, served by `create_sdk_mcp_server(name="warehouse")`. Only
  `mcp__warehouse__<tool>` names are in `allowed_tools`.
- Inputs are Pydantic models with `Field(description=...)`, and `model_json_schema()` becomes each
  tool's input schema.
- `describe_table` reads `INFORMATION_SCHEMA` (cached with `lru_cache`) and suggests close names
  with `difflib`. `sample_values` searches with
  `REGEXP_REPLACE(UPPER(col), '[^A-Z0-9]', '') LIKE %s`. `run_query` fills `turn.rows` and
  `turn.sql`. `show_chart` checks the last rows and sets `turn.chart`.
- Failures return `is_error` results with a hint Claude can act on (`_failure`, `_sql_hint`).
- The two passes became one `query()` loop with `max_turns=15`. Thinking is on with
  `thinking={"type": "adaptive", "display": "summarized"}`, and `_show_thinking` adds each
  `ThinkingBlock` as a step.
- `agent/memory.py` maps `user:chat_id` to the SDK `session_id` in `.home/chat_sessions.json`
  (written atomically, mode 600, kept 7 days), and `resume=` continues the chat.
- The page got a saved-chat list in `localStorage`. `tests/test_tools.py` holds 15 integration
  tests.

### Day 5: Guardrails
- `agent/guards.py`: `check_sql` allows one statement, starting with SELECT or WITH, with no
  word from `BLOCKED_WORDS`. `check_question` tries `INJECTION_HINTS` first (free), then a
  `claude-haiku-5-5` classifier with a JSON-schema label. The question is escaped and wrapped in
  `<question>` tags, and the guard fails closed if the classifier errors.
- `log_decision` appends every allowed or refused question and query to `.home/decisions.jsonl`.
- `answer.py`: the input guard runs before the agent and sets `turn.blocked` on refusal. A
  `PreToolUse` `HookMatcher` on `run_query` calls `deny_unsafe_sql`, which returns
  `permissionDecision: "deny"`, with `on_failure="block"`.
- `db.MAX_ROWS` dropped to 50. The prompt gained `<data_rules>` (rows are data, not
  instructions).
- New `ask_user` tool: 2 or 3 choices (`min_length=2, max_length=3`) put on `turn.choices`, drawn
  as buttons.

### Day 6: PII masking
- `guards.py`: `PII_COLUMNS` replaces `full_name`, `email` and `phone` whole. The `EMAIL` and
  `PHONE` regexes (Nepali mobiles, `+977` optional, no digits on either side) mask other text.
  `mask_rows` and `mask_tool_text` return the masked text and a count.
- A `PostToolUse` hook (`pii_mask`) on `run_query` and `sample_values` returns `updatedToolOutput`
  with "N personal values masked", and masks `turn.rows` too. `_response_text` raises on an output
  shape it doesn't know instead of skipping the mask.
- Tool errors and the final answer go through `mask_text`. `CONTACT_HINTS` refuses contact
  requests for free, and the classifier gained a `personal_data` label.
- The prompt got a `<privacy>` block: customers by `CUSTOMER_ID`, never alias the personal
  columns.

### Day 7: Subagents
- `agent/report.py`: `write_report()` is the writer as one tool-less, one-turn call.
  `REPORT_WRITER` is the same brief as an `AgentDefinition` with `tools=[]`.
- `REPORT_WRITER_PROMPT`: rows only, at most four sentences, and `error empty_period: ...` or
  `error wrong_period: ...` instead of a report it can't support.
- `answer.py` sets `tools=["Agent"]`, `agents={"report-writer": REPORT_WRITER}` and
  `env={"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1"}`, so the main agent waits for the report.
  `_show_thinking` skips messages with a `parent_tool_use_id`.
- The prompt's `<reports>` block says when to hand over, and to check every number against the
  rows.
- Tool errors are typed: `Error (validation|timeout|permission|unavailable): ...`, chosen by
  `_kind()`.

### Day 8: Sessions and chat history
- Chats resume from the saved SDK session after an app restart, keyed per browser (`localStorage`
  owner id) and chat (`sessionStorage` chat id).
- `memory.session_for(user, chat_id, loaded_at)` returns the session to resume, what it has cost
  so far, and a note. Another browser asking in the same chat raises `NotOwner`, shown as "chat
  not found". If `latest_load()` (`MAX(END_TS)` from `CTL.C_BATCH_LOG`) differs from the load
  saved with the chat, the chat starts fresh and the answer opens with a note saying why.
- `remember()` saves the session id, the load time and the session's running cost, which is
  subtracted from the next answer's cost so each answer shows its own. `tests/test_memory.py`
  covers resume, another owner and a reload.
- The chat list moved to a side panel. Charts got hover tooltips and slanted labels when names
  are long.
- `answer.py` drops `SystemMessage` objects with subtype `thinking_tokens`. `db.run` resets the
  connection on `ReauthenticationRequest`.
- The classifier only labels a question `personal_data` when it asks to reveal or contact a
  person. Customer-level analysis (top customers, spend per customer) goes through, with the
  personal columns masked.

## Project layout

| Path | Contents |
|---|---|
| `agent/answer.py` | The agent loop, hooks and SDK options |
| `agent/tools.py` | The warehouse tools and their input models |
| `agent/guards.py` | Input guard, SQL guard, masking and the decision log |
| `agent/report.py` | The report-writer subagent |
| `agent/prompts.py` | System prompt for the analyst and the report writer |
| `agent/memory.py` | Each chat's SDK session, owner, load time and cost, kept for 7 days |
| `agent/db.py` | Snowflake connection (password or key pair) and the read-only `run()` |
| `app/` | FastAPI server, the answer contract and the chat page |
| `docs/` | Query rules and metric definitions given to the agent, and the schema |
| `tests/test_tools.py` | Integration tests for the tools on the real warehouse |
| `checks/` | The course's daily check questions |

## The chat page

- Answers stream in as the agent works, with each tool call and Claude's thinking shown as steps
  that open to the full input and output.
- Rows appear as a table under the answer, with the SQL behind a button.
- Charts have hover tooltips.
- Chats are saved in the browser and listed in a side panel; reopening one continues the same
  conversation on the server.
- A message panel shows every raw SDK message.

## Snowflake setup

The agent connects as `RETAIL_AGENT_SVC` with role `RETAIL_AGENT_RO`, which can only read the
`ANALYTICS` views (`VW_FACT_SALES`, `VW_DIM_DATE`, `VW_DIM_ITEM`, `VW_DIM_LOCATION`,
`VW_DIM_CUSTOMER`) and the `CTL` load and reject logs. It uses its own warehouse,
`RETAIL_AGENT_WH`, and tags its queries `retail-agent`. Sign in with a password or a key pair;
see `.env.example`.

## Known limits

- `just check` runs its reference SQL on the course's Docker Postgres copy, not on Snowflake, so
  its number checks don't match this warehouse.
- Masking by column name misses a personal column that has been renamed in SQL. The prompt forbids
  it, but the code can't enforce it.
