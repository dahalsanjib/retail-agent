"""Remember which Claude session belongs to each chat, so follow-up questions have context.

Only IDs and a timestamp are stored (never questions or answers), in HOME, which is
/app/.home in Docker: git-ignored, next to the transcripts the SDK keeps.
"""

import json
import os
import threading
import time
import uuid
from pathlib import Path

from agent import db

STORE = Path.home() / "chat_sessions.json"
TRANSCRIPTS = Path.home() / ".claude" / "projects"
MAX_AGE = 7 * 24 * 3600  # forget a chat after 7 days without questions
RELOADED = (
    "The warehouse has loaded new data since this chat started, so I started fresh: "
    "numbers from earlier in this chat may be out of date."
)
_lock = threading.Lock()


class NotOwner(Exception):
    """The chat belongs to another browser. Shown as "chat not found"."""


def latest_load() -> str | None:
    """When the pipeline last finished a step; None if it can't be read."""
    # shortcut: one small query per question, and any step counts; cache it or filter STATUS if that matters
    try:
        return db.run("SELECT TO_VARCHAR(MAX(END_TS)) AS t FROM CTL.C_BATCH_LOG")[0]["t"]
    except (db.QueryError, db.WarehouseUnavailable):
        return None


def _is_uuid(value: str) -> bool:
    try:
        return str(uuid.UUID(value)) == value.lower()
    except (ValueError, AttributeError, TypeError):
        return False


def _key(user: str, chat_id: str) -> str | None:
    """One entry per browser and chat; anything that isn't a UUID is never stored or looked up."""
    return f"{user}:{chat_id}" if _is_uuid(user) and _is_uuid(chat_id) else None


def _load() -> dict:
    """Read the saved sessions, dropping chats older than MAX_AGE."""
    try:
        data = json.loads(STORE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}
    cutoff = time.time() - MAX_AGE
    return {k: v for k, v in data.items() if v.get("at", 0) > cutoff}


def _save(data: dict) -> None:
    """Write to a temp file readable only by you, then swap it in, so the file is never half-written."""
    tmp = STORE.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, STORE)


def session_for(
    user: str, chat_id: str, loaded_at: str | None
) -> tuple[str | None, float, str | None]:
    """(session to resume, what it has cost so far, note); raises NotOwner for another browser."""
    key = _key(user, chat_id)
    if key is None:
        return None, 0.0, None
    with _lock:
        data = _load()
    if any(k.endswith(f":{chat_id}") and k != key for k in data):
        raise NotOwner(chat_id)
    entry = data.get(key)
    if not entry:
        return None, 0.0, None
    if loaded_at and entry.get("loaded_at") and entry["loaded_at"] != loaded_at:
        return None, 0.0, RELOADED
    # If the transcript is gone, resuming would fail, so start a fresh conversation instead.
    if not any(TRANSCRIPTS.glob(f"*/{entry['session']}.jsonl")):
        return None, 0.0, None
    return entry["session"], entry.get("spent", 0.0), None


def remember(
    user: str, chat_id: str, session_id: str, loaded_at: str | None, spent: float
) -> None:
    """Save the chat's session, the load it is on, and the session's running cost."""
    key = _key(user, chat_id)
    if key is None or not _is_uuid(session_id):
        return
    with _lock:
        data = _load()
        data[key] = {
            "session": session_id,
            "at": time.time(),
            "loaded_at": loaded_at,
            "spent": spent,
        }
        _save(data)
