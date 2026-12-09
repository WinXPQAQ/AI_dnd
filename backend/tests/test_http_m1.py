"""Exercise story selection and the active-archive debug endpoints over HTTP."""
import json
from pathlib import Path
import shutil

import pytest


@pytest.fixture
def web_library(tmp_path, monkeypatch):
    import main

    bundled = Path(__file__).resolve().parents[1] / "data" / "stories"
    for story_id in ("emberlight_demo_v1", "tidepost"):
        target = tmp_path / story_id
        target.mkdir()
        for file in (bundled / story_id).glob("*.json"):
            shutil.copy(file, target)
    monkeypatch.setattr(main, "STORY_LIBRARY", tmp_path)
    monkeypatch.setattr(main, "STORY_DIR", tmp_path / "emberlight_demo_v1")
    monkeypatch.setattr(main, "_engines", {})
    monkeypatch.delenv("AIDND_DEBUG_TOKEN", raising=False)
    monkeypatch.delenv("AIDND_TRACE_DETAILS", raising=False)
    return main, main.app.test_client()


def test_story_list_switch_and_old_bookmarks(web_library):
    main, client = web_library
    catalog = client.get("/api/stories").json
    assert catalog["current_story_id"] == "emberlight_demo_v1"
    assert {story["id"]: story["engine"] for story in catalog["stories"]} == {
        "emberlight_demo_v1": "emberlight", "tidepost": "scenario_world",
    }
    tide = client.post("/api/session/start", json={"story_id": "tidepost", "session_name": "末班邮路"}).json
    assert tide["story_id"] == "tidepost" and tide["world_view"]["location"]["id"] == "office"
    assert tide["reader"]["title"] == "潮门末班邮"
    other_client = main.app.test_client()
    assert other_client.get("/api/session").json["story_id"] == "emberlight_demo_v1"
    old = client.post("/api/session/start", json={"session_name": "灯节"}).json
    assert old["story_id"] == "emberlight_demo_v1"
    assert client.post("/api/turn/stream", json={
        "player_text": "等等", "session_id": tide["session_id"], "expected_turn": 0,
    }).status_code == 409
    with client.session_transaction() as bookmark:
        bookmark.pop("game_story_id")  # Signed bookmarks from the original single-story app.
    assert client.get("/api/session").json["session_id"] == old["session_id"]
    main._engines.clear()
    reopened = client.post("/api/session/start", json={"dialogue_id": tide["session_id"]}).json
    assert reopened["story_id"] == "tidepost" and reopened["entries"] == tide["entries"]
    archives = client.get("/api/session/archives").json["archives"]
    assert {row["id"]: row["story_id"] for row in archives} == {
        tide["session_id"]: "tidepost", old["session_id"]: "emberlight_demo_v1",
    }


def test_unknown_story_and_mismatched_archive_keep_selection(web_library):
    _, client = web_library
    archive = client.post("/api/session/start", json={"story_id": "tidepost"}).json
    for identity in ("../tidepost", "unpublished", ["tidepost"]):
        assert client.post("/api/session/start", json={"story_id": identity}).status_code == 400
    assert client.post("/api/session/start", json={
        "story_id": "emberlight_demo_v1", "dialogue_id": archive["session_id"],
    }).status_code == 400
    assert client.get("/api/session").json["session_id"] == archive["session_id"]


def test_trace_and_replay_are_scoped_to_the_active_archive(web_library, monkeypatch):
    main, client = web_library
    token = {"X-Debug-Token": "test-debug-token"}
    monkeypatch.setenv("AIDND_TRACE_DETAILS", "1")
    assert client.get("/api/session/traces", headers=token).status_code == 404
    assert client.post("/api/turn/replay", json={"turn": 1}, headers=token).status_code == 404
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", token["X-Debug-Token"])
    monkeypatch.delenv("AIDND_TRACE_DETAILS")
    assert client.get("/api/session/traces").status_code == 401
    assert client.post("/api/turn/replay", json={"turn": 1}).status_code == 401
    assert client.get("/api/session/traces", headers=token).json == {"session_id": None, "traces": []}
    assert client.post("/api/turn/replay", json={"turn": 1}, headers=token).status_code == 400
    archive = client.post("/api/session/start", json={}).json["session_id"]
    engine = main._engines[archive]
    monkeypatch.setattr(engine, "history_traces", lambda *, include_details: [{"details": include_details}],
                        raising=False)
    captured = []

    def replay(turn, **options):
        captured.append(options)
        return {"dry_run": True, "turn": turn, "entries": [], "trace": {}}

    monkeypatch.setattr(engine, "replay_turn", replay, raising=False)
    assert client.get("/api/session/traces", headers=token).json == {"session_id": archive, "traces": [{"details": False}]}
    for invalid in ({"turn": True}, {"turn": 0}, {"turn": 1, "player_text": " "},
                    {"turn": 1, "override_config": []}):
        assert client.post("/api/turn/replay", json=invalid, headers=token).status_code == 400
    assert client.post("/api/turn/replay", json={"turn": 1, "session_id": "different"}, headers=token).status_code == 409
    assert not captured
    monkeypatch.setenv("AIDND_TRACE_DETAILS", "1")
    assert client.get("/api/session/traces", headers=token).json["traces"] == [{"details": True}]
    response = client.post("/api/turn/replay", json={
        "turn": 1, "player_text": " 说句话 ", "override_config": {"narrator_mode": "llm"},
    }, headers=token)
    assert response.status_code == 200 and response.json["dry_run"]
    assert captured[0]["include_details"] and captured[0]["player_text"] == "说句话"
    assert captured[0]["runtime"].narrator_mode == "llm"


def test_player_turns_never_publish_debug_trace(web_library, monkeypatch):
    main, client = web_library
    token = {"X-Debug-Token": "test-debug-token"}
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", token["X-Debug-Token"])
    monkeypatch.setenv("AIDND_TRACE_DETAILS", "1")
    archive = client.post("/api/session/start", json={}).json["session_id"]
    engine = main._engines[archive]
    trace = {"memory_tail": ["hidden memory"], "blocked_fact_ids": ["hidden fact"]}

    def turn(text, **options):
        assert text == "看看" and "include_details" not in options
        return {"trace": trace, "turn_counter": 1}

    def stream(text, **options):
        yield {"type": "trace", "trace": trace}
        yield {"type": "complete", **turn(text, **options)}

    monkeypatch.setattr(engine, "process_turn", turn)
    monkeypatch.setattr(engine, "stream_turn", stream)
    assert client.post("/api/turn", json={"player_text": "看看"}, headers=token).json == {"turn_counter": 1}
    response = client.post("/api/turn/stream", json={"player_text": "看看"}, headers=token)
    events = [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines() if line.startswith("data: ")]
    assert events == [{"type": "status", "message": "processing"}, {"type": "complete", "turn_counter": 1}]


def test_director_v1_requires_token_and_the_selected_archive(web_library, monkeypatch):
    main, client = web_library
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", "test-debug-token")
    token = {"X-Debug-Token": "test-debug-token"}
    first = client.post("/api/session/start", json={}).json["session_id"]
    engine = main._engines[first]
    trace = {
        "turn": 1, "request_id": "request", "player_text": "你好",
        "dm": {"model": "example", "intent_source": "llm", "latency_ms": 10, "proposed_steps": ["talk"],
               "director_cues": [{"npc_id": "a", "gate_status": "blocked", "blocked_fact_ids": ["invalid"]}]},
        "world_diff": {"committed_facts": ["钟响了一声。"]},
        "narrator": {"mode": "template"},
        "npcs": [{"npc_id": "a", "npc_name": "甲", "model": "example", "latency_ms": 20,
                  "guardrail": {"status": "passed"}, "raw_output": "raw reply secret",
                  "context_summary": {"allowed_facts": ["f"], "memory_count": 1, "memory_tail": ["private text"]}}],
    }

    def history(*, include_details):
        assert include_details
        return [trace]

    monkeypatch.setattr(engine, "history_traces", history)
    route = f"/api/dev/sessions/{first}/turns/1/trace"
    assert client.get(route, headers={"X-Debug-Token": "wrong"}).status_code == 401
    preflight = client.options(route, headers={"Origin": "http://localhost:5173",
                                                "Access-Control-Request-Headers": "X-Debug-Token"})
    assert "X-Debug-Token" in preflight.headers["Access-Control-Allow-Headers"]
    reply = client.get(route, headers=token)
    assert reply.headers["Cache-Control"] == "no-store"
    assert reply.json["cues"][0]["reason"] == "fact_unavailable"
    assert reply.json["model_calls"][1]["allowed_fact_ids"] == ["f"]
    assert reply.json["events"][-1] == {"kind": "fact_committed", "text": "钟响了一声。"}
    assert "raw reply secret" not in reply.get_data(as_text=True) and "private text" not in reply.get_data(as_text=True)
    client.post("/api/session/start", json={})
    assert client.get(route, headers=token).status_code == 404


def test_action_ids_require_a_bookmark_revision_and_request(web_library):
    _, client = web_library
    start = client.post("/api/session/start", json={"story_id": "tidepost"}).json
    action = next(option for option in start["world_view"]["action_options"] if option["kind"] == "move")
    payload = {"action_id": action["id"], "session_id": start["session_id"], "expected_turn": 0, "request_id": "a"}
    for field in ("session_id", "expected_turn", "request_id"):
        assert client.post("/api/turn", json={key: value for key, value in payload.items() if key != field}).status_code == 400
    assert client.post("/api/turn", json={**payload, "player_text": "去东栈桥"}).status_code == 400
    assert client.post("/api/turn", json={**payload, "action_id": " "}).status_code == 400
    assert client.post("/api/turn", json={**payload, "request_id": " "}).status_code == 400
    assert client.post("/api/turn", json={**payload, "session_id": "wrong"}).status_code == 409
    assert client.post("/api/turn", json={**payload, "action_id": "forged"}).status_code == 409
    result = client.post("/api/turn", json=payload)
    assert result.status_code == 200 and result.json["world_view"]["location"]["id"] == action["target_id"]
    assert any(row["kind"] == "location" for row in result.json["changes"])
    assert "trace" not in result.json
