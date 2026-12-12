"""Model calls are replaced here so streaming, privacy, and disk commits are observable."""
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from game_engine import AdventureError, GameEngine, TurnConflict


class ScriptedModel:
    def __init__(self):
        self.proposal = {"action": "inspect", "destination": "forge"}
        self.plans = 0
        self.voices = []
        self.fail = False

    def call(self, messages, model, **kwargs):
        self.plans += 1
        return json.dumps(self.proposal, ensure_ascii=False)

    def call_stream(self, messages, model, **kwargs):
        payload = json.loads(messages[-1]["content"])
        if "角色视角" in payload:
            self.voices.append(payload)
        yield "一声"
        if self.fail:
            raise AdventureError("测试断流")
        yield "轻响。"


@pytest.fixture
def adventure(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "emberlight_demo_v1"
    for path in source.glob("*.json"):
        shutil.copy(path, tmp_path)
    model = ScriptedModel()
    engine = GameEngine(str(tmp_path), conversation_id="20261126_123000_test", llm=model)
    return engine, model


def test_disconnect_and_provider_error_leave_exact_previous_save(adventure):
    engine, model = adventure
    before = engine.snapshot_path.read_bytes()
    model.proposal = {"action":"ask", "destination":"forge", "target":"mira_blacksmith",
                      "utterance":"锁眼有过划痕吗"}
    stream = engine.stream_turn("去铁匠铺问米拉，锁眼有过划痕吗？", request_id="abc")
    assert next(stream)["type"] == "narration"  # authoritative event, already settled
    assert next(stream)["type"] == "npc_chunk"
    assert next(stream)["text"] == "轻响。"
    stream.close()
    assert engine.snapshot_path.read_bytes() == before
    model.fail = True
    with pytest.raises(AdventureError):
        engine.process_turn("去铁匠铺问米拉，锁眼有过划痕吗？", request_id="abc")
    assert engine.snapshot_path.read_bytes() == before
    model.fail = False
    result = engine.process_turn("去铁匠铺问米拉，锁眼有过划痕吗？", request_id="abc")
    assert result["world_view"]["location"]["id"] == "forge"
    assert result["turn_counter"] == 1


def test_old_and_new_engine_share_exactly_once_commit(adventure):
    engine, model = adventure
    intro = engine.play_opening_scene()
    assert intro and engine.get_transcript_entries()[0]["text"] == intro
    other = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=model)
    assert other.play_opening_scene() is None
    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(x.process_turn, "去铁匠铺", request_id="also-mine", expected_turn=0)
                    for x in (engine, other)]
        one, two = [r.result(timeout=8) for r in requests]
    assert model.plans == 1
    assert one == two and one["turn_counter"] == 1
    assert other.session_payload() == engine.session_payload()
    with pytest.raises(TurnConflict):
        engine.process_turn("换个行动", request_id="also-mine")
    with pytest.raises(TurnConflict):
        other.process_turn("换个行动", request_id="new", expected_turn=0)


def test_legacy_archive_imports_recorded_lines_once(adventure):
    source, model = adventure
    old = source.story_dir / "20251217_221703_old"
    (old / "logs").mkdir(parents=True)
    (old / "npcs").mkdir()
    legacy = {"current_scene": {"location": {"id": "forge"}, "time": "黄昏"}}
    (old / "logs" / "initial_world_state.json").write_text(json.dumps(legacy))
    log = [{"type":"dm_intro", "text":"旧开场。", "timestamp":100},
           {"type":"player", "text":"门闩呢？", "timestamp":101},
           {"type":"npc_speak", "who":"mira_blacksmith", "text":"在内侧。", "timestamp":102}]
    (old / "app.log").write_text("\n".join(f"world_event[{row['type']}]: {row!r}" for row in log))
    (old / "npcs" / "mira_blacksmith.state.json").write_text(json.dumps(
        {"npc_id":"mira_blacksmith","memory":["赛伦记下了门闩的位置。"]}, ensure_ascii=False))
    engine = GameEngine(str(source.story_dir), conversation_id=old.name, llm=model)
    assert not engine.play_opening_scene()
    assert engine.turn_counter == 1
    assert [e["text"] for e in engine.get_transcript_entries()] == [e["text"] for e in log]
    assert engine.get_world_view()["location"]["id"] == "forge"
    assert "门闩" in json.dumps(engine.world_state.npc_view("mira_blacksmith"), ensure_ascii=False)
    assert not GameEngine(str(source.story_dir), conversation_id=old.name, llm=model).play_opening_scene()
