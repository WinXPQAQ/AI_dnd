"""Exercise the normal browser entry points, including streaming and restart recovery."""
import json
import shutil
from pathlib import Path

import pytest


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-archive-cookie")
    import main

    seed = Path(__file__).resolve().parents[1] / "data" / "stories" / "emberlight_demo_v1"
    for file in seed.glob("*.json"):
        shutil.copy(file, tmp_path)
    monkeypatch.setattr(main, "STORY_DIR", tmp_path)
    monkeypatch.setattr(main, "_engines", {})
    return main, main.app.test_client()


def test_archive_load_uses_saved_history_and_bookmark_after_restart(web):
    main, client = web
    assert client.get("/api/session").json["initialized"] is False
    first = client.post("/api/session/start", json={"session_name": "雨夜存档"}).json
    assert first["initialized"] and first["entries"]
    assert first["world_view"]["location"]["name"]
    archive = first["session_id"]
    assert client.get("/api/session/archives").json["archives"][0]["name"] == "雨夜存档"
    main._engines.clear()
    restored = client.get("/api/session").json
    assert restored["entries"] == first["entries"]
    assert restored["world_view"] == first["world_view"]
    reopened = client.post("/api/session/start", json={"dialogue_id": archive}).json
    assert not reopened["opening"]
    assert reopened["entries"] == restored["entries"]
    second = client.post("/api/reset", json={"session_name": "雨夜存档"}).json
    assert second["session_id"] != archive
    assert len(client.get("/api/session/archives").json["archives"]) == 2


def test_stream_writes_each_delta_before_requesting_another(web, monkeypatch):
    main, client = web
    archive = client.post("/api/session/start", json={}).json["session_id"]
    consumed = []

    def live_turn(text, **options):
        assert text == "抬灯" and options == {"request_id": "t1", "expected_turn": 0}
        consumed.append("start")
        yield {"type": "narration_chunk", "text": "灯芯"}
        consumed.append("next")
        yield {"type": "narration_chunk", "text": "亮了。"}
        yield {"type": "complete", "session_id": archive, "turn_counter": 1}

    monkeypatch.setattr(main._engines[archive], "stream_turn", live_turn)
    response = client.post("/api/turn/stream", json={
        "player_text": "抬灯", "expected_turn": 0, "request_id": "t1",
    }, buffered=False)
    assert response.mimetype == "text/event-stream"
    events = (json.loads(chunk.decode().removeprefix("data: ")) for chunk in response.response)
    assert next(events)["type"] == "status"
    assert next(events)["text"] == "灯芯" and consumed == ["start"]
    assert next(events)["text"] == "亮了。" and consumed == ["start", "next"]
    assert next(events)["type"] == "complete"
    response.close()


def test_invalid_turn_and_archive_are_recoverable(web):
    _, client = web
    for bad in ([], {"player_text": {}}, {"player_text": "等", "expected_turn": -1}):
        assert client.post("/api/turn", json=bad).status_code == 400
    assert client.post("/api/turn/stream", json={"player_text": "等"}).status_code == 400
    assert client.post("/api/session/start", json={"dialogue_id": "不存在"}).status_code == 400
    assert client.get("/api/session").json["session_id"] is None

def test_tab_cannot_write_into_newly_selected_archive(web):
    _, client = web
    old = client.post("/api/session/start", json={}).json
    new = client.post("/api/session/start", json={}).json
    reply = client.post("/api/turn/stream", json={
        "session_id": old["session_id"], "player_text": "等等", "expected_turn": 0,
    })
    assert reply.status_code == 409
    state = client.get("/api/session").json
    assert state["session_id"] == new["session_id"] and state["turn_counter"] == 0
