"""The shape of pass 1: a SQL query with an explanation, or a plain reply."""

from pydantic import BaseModel, Field


class SqlReply(BaseModel):
    """Claude's structured answer to one question."""

    sql: str | None = Field(
        default=None,
        description="One read-only Snowflake SELECT that answers the question. "
        "Empty when no query is needed.",
    )
    explanation: str | None = Field(
        default=None,
        description="One sentence naming the metric and the exact period the query covers. "
        "Only set together with sql.",
    )
    reply: str | None = Field(
        default=None,
        description="A short plain answer when no query is needed: questions about the "
        "warehouse, declining out-of-scope questions, or explaining why the data can't "
        "answer. Empty when sql is set.",
    )
