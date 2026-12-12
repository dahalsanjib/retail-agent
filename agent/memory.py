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

STORE = Path.home() / "chat_sessions.json"
TRANSCRIPTS = Path.home() / ".claude" / "projects"
MAX_AGE = 7 * 24 * 3600  # forget a chat after 7 days without questions
_lock = threading.Lock()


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


def session_for(user: str, chat_id: str) -> str | None:
    """The Claude session to resume for this chat, or None to start a fresh one."""
    key = _key(user, chat_id)
    if key is None:
        return None
    with _lock:
        entry = _load().get(key)
    if not entry:
        return None
    session_id = entry["session"]
    # If the transcript is gone, resuming would fail, so start a fresh conversation instead.
    if not any(TRANSCRIPTS.glob(f"*/{session_id}.jsonl")):
        return None
    return session_id


def remember(user: str, chat_id: str, session_id: str) -> None:
    """Save the chat's latest session ID."""
    key = _key(user, chat_id)
    if key is None or not _is_uuid(session_id):
        return
    with _lock:
        data = _load()
        data[key] = {"session": session_id, "at": time.time()}
        _save(data)
