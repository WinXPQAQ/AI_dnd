import shutil
from pathlib import Path

import pytest

import game_engine
from game_engine import GameEngine
from turn_trace import visible_trace


class Model:
    def __init__(self):
        self.destination = "forge"

    def call(self, messages, model, **options):
        return f'{{"action":"move","destination":"{self.destination}"}}'


@pytest.fixture
def adventure(tmp_path):
    story = Path(__file__).resolve().parents[1] / "data" / "stories" / "emberlight_demo_v1"
    for path in story.glob("*.json"):
        shutil.copy(path, tmp_path)
    model = Model()
    return GameEngine(str(tmp_path), llm=model), model


def test_replay_uses_historical_world_without_writing_any_archive_file(adventure):
    engine, model = adventure
    first = engine.process_turn("我去铁匠铺。", request_id="first")
    model.destination = "tavern"
    second = engine.process_turn("我去酒馆。", request_id="second")
    files = {path: path.read_bytes() for path in engine.conversation_root.iterdir()}

    model.destination = "chapel"
    replay = engine.replay_turn(1, player_text="我去余烬礼拜堂。")

    assert replay["dry_run"] and replay["turn"] == 1
    assert replay["trace"]["world_diff"]["location_from"] == first["trace"]["world_diff"]["location_from"]
    assert replay["trace"]["world_diff"]["location_to"] != first["trace"]["world_diff"]["location_to"]
    assert replay["entries"][0]["text"] == "我去余烬礼拜堂。"
    assert engine.get_world_view() == second["world_view"]
    assert {path: path.read_bytes() for path in engine.conversation_root.iterdir()} == files


def test_traces_persist_and_retries_return_the_same_result(adventure):
    engine, model = adventure
    assert engine.history_traces() == []
    with pytest.raises(ValueError, match="没有可重放"):
        engine.replay_turn(1)

    first = engine.process_turn("我去铁匠铺。", request_id="once", expected_turn=0)
    reopened = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=model)
    assert reopened.history_traces() == [first["trace"]]
    assert reopened.process_turn("我去铁匠铺。", request_id="once", expected_turn=0) == first


def test_narrator_receives_facts_after_archiving_and_keeps_canonical_text(adventure, monkeypatch):
    engine, _ = adventure
    initial_narrator = game_engine.Narrator

    class InspectingNarrator(initial_narrator):
        def render(self, public_view, committed_facts, mode, **options):
            if mode == "llm":
                assert engine.turn_counter == 1
                assert engine.get_world_view()["location"]["id"] == "forge"
                assert engine.history_traces()[0]["world_diff"]["committed_facts"] == committed_facts
                assert "facts" not in public_view and "memories" not in public_view
                return {"mode": "llm", "input_facts": committed_facts, "output_text": "雨沿着檐角落下来。"}
            return super().render(public_view, committed_facts, mode, **options)

    class Runtime:
        narrator_mode = "llm"

        def registry(self, base_registry):
            return base_registry

    monkeypatch.setattr(game_engine, "Narrator", InspectingNarrator)
    result = engine.process_turn("我去铁匠铺。", runtime=Runtime())
    assert result["trace"]["narrator"]["mode"] == "llm"
    assert result["trace"]["world_diff"]["committed_facts"]
    assert all(fact in result["narration"] for fact in result["trace"]["world_diff"]["committed_facts"])
    assert result["narration"].endswith("雨沿着檐角落下来。")
    assert engine.get_transcript_entries()[-1]["text"] == "雨沿着檐角落下来。"


def test_trace_projection_hides_private_prompt_data_and_keeps_gate_verdict():
    cue = {"npc_id": "npc-a", "gate_status": "blocked", "focus_fact_ids": ["secret"],
           "blocked_fact_ids": ["secret"], "gate_reason": "secret exists"}
    trace = {"dm": {"director_cues": [cue]}, "npcs": [{"context_summary": {
        "memory_count": 1, "memory_tail": ["secret"], "allowed_facts": ["secret"]},
        "received_cue": cue, "raw_output": "secret", "proposed_action": "secret",
        "guardrail": {"status": "fallback", "reason": "secret"}}]}

    public = visible_trace(trace)

    assert "secret" not in str(public)
    assert public["dm"]["director_cues"][0]["gate_status"] == "blocked"
    assert "secret" in str(visible_trace(trace, include_details=True))
