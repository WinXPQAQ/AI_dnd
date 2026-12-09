"""Exercise story selection and the active-archive debug endpoints over HTTP."""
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
    assert client.get("/api/session/traces").json == {"session_id": None, "traces": []}
    assert client.post("/api/turn/replay", json={"turn": 1}).status_code == 400
    archive = client.post("/api/session/start", json={}).json["session_id"]
    engine = main._engines[archive]
    monkeypatch.setattr(engine, "history_traces", lambda *, include_details: [{"details": include_details}],
                        raising=False)
    captured = []

    def replay(turn, **options):
        captured.append(options)
        return {"dry_run": True, "turn": turn, "entries": [], "trace": {}}

    monkeypatch.setattr(engine, "replay_turn", replay, raising=False)
    assert client.get("/api/session/traces").json == {"session_id": archive, "traces": [{"details": False}]}
    for invalid in ({"turn": True}, {"turn": 0}, {"turn": 1, "player_text": " "},
                    {"turn": 1, "override_config": []}):
        assert client.post("/api/turn/replay", json=invalid).status_code == 400
    assert client.post("/api/turn/replay", json={"turn": 1, "session_id": "different"}).status_code == 409
    assert not captured
    monkeypatch.setenv("AIDND_TRACE_DETAILS", "1")
    assert client.get("/api/session/traces").json["traces"] == [{"details": True}]
    response = client.post("/api/turn/replay", json={
        "turn": 1, "player_text": " 说句话 ", "override_config": {"narrator_mode": "llm"},
    })
    assert response.status_code == 200 and response.json["dry_run"]
    assert captured[0]["include_details"] and captured[0]["player_text"] == "说句话"
    assert captured[0]["runtime"].narrator_mode == "llm"
