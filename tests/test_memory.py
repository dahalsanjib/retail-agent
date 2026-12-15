"""Chat sessions: resume for the owner, refuse others, start fresh after a reload. No Snowflake needed.

    docker compose exec app python -m pytest tests/test_memory.py -q
"""

import uuid

import pytest

from agent import memory

OWNER, OTHER, LOAD = str(uuid.uuid4()), str(uuid.uuid4()), "2026-12-10 06:00:00"


@pytest.fixture
def chat(tmp_path, monkeypatch):
    """A saved chat with a fake SDK transcript, in a temporary store."""
    monkeypatch.setattr(memory, "STORE", tmp_path / "chat_sessions.json")
    monkeypatch.setattr(memory, "TRANSCRIPTS", tmp_path)
    chat_id, sid = str(uuid.uuid4()), str(uuid.uuid4())
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / f"{sid}.jsonl").write_text("{}")
    memory.remember(OWNER, chat_id, sid, LOAD, 0.07)
    return chat_id, sid


def test_owner_resumes_with_the_running_cost(chat):
    assert memory.session_for(OWNER, chat[0], LOAD) == (chat[1], 0.07, None)


def test_another_browser_gets_not_owner(chat):
    with pytest.raises(memory.NotOwner):
        memory.session_for(OTHER, chat[0], LOAD)


def test_a_newer_load_starts_fresh_with_a_note(chat):
    assert memory.session_for(OWNER, chat[0], "2026-12-11 06:00:00") == (None, 0.0, memory.RELOADED)


def test_an_unreadable_load_time_still_resumes(chat):
    assert memory.session_for(OWNER, chat[0], None)[0] == chat[1]
