import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from game_engine import GameEngine, TurnConflict


class GreetingModel:
    def __init__(self):
        self.heard = []

    def call(self, messages, model, **options):
        raise AssertionError("A bound action must not consult the DM model")

    def call_stream(self, messages, model, **options):
        self.heard.append(json.loads(messages[-1]["content"]))
        yield "你好。"


@pytest.fixture
def tidepost(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for path in source.glob("*.json"):
        shutil.copy(path, tmp_path)
    model = GreetingModel()
    return GameEngine(str(tmp_path), llm=model, action_secret="fixture"), model


def option_id(engine, kind, target_id=None):
    return next(option["id"] for option in engine.get_world_view()["action_options"]
                if option["kind"] == kind and (target_id is None or option["target_id"] == target_id))


def test_forged_cross_archive_and_stale_options_leave_no_dirty_write(tidepost):
    engine, model = tidepost
    move = option_id(engine, "move", "shed")
    before = engine.snapshot_path.read_bytes()
    foreign = GameEngine(str(engine.story_dir), llm=model, action_secret="fixture")
    foreign_move = option_id(foreign, "move", "shed")
    assert move != foreign_move
    for token in (foreign_move, "f" * len(move)):
        with pytest.raises(TurnConflict, match="不可用"):
            engine.process_turn(action_id=token, expected_turn=0, request_id="bad")
    with pytest.raises(ValueError, match="格式"):
        engine.process_turn("我去帆布棚。", action_id=move, expected_turn=0, request_id="bad")
    assert engine.snapshot_path.read_bytes() == before

    result = engine.process_turn(action_id=move, expected_turn=0, request_id="good")
    after = engine.snapshot_path.read_bytes()
    assert result["world_view"]["location"]["id"] == "shed"
    assert {"kind": "location", "op": "update", "id": "shed", "label": "移步至帆布棚"} in result["changes"]
    assert any(change["kind"] == "time" for change in result["changes"])
    assert all(change["kind"] != "npc" for change in result["changes"])
    assert result["trace"]["world_diff"]["npcs_entered"] == result["trace"]["world_diff"]["npcs_left"] == []
    for turn in (0, 1):
        with pytest.raises(TurnConflict):
            engine.process_turn(action_id=move, expected_turn=turn, request_id="stale")
    assert engine.snapshot_path.read_bytes() == after
    replay = engine.replay_turn(1)
    assert replay["trace"]["dm"]["intent_source"] == "rule"
    assert replay["trace"]["world_diff"]["location_to"] == "帆布棚"
    assert engine.snapshot_path.read_bytes() == after


def test_concurrent_action_retry_returns_one_response_and_identical_changes(tidepost):
    engine, model = tidepost
    other = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=model, action_secret="fixture")
    token = option_id(engine, "move", "shed")
    assert other.get_world_view() == engine.get_world_view()

    def submit(game):
        return game.process_turn(action_id=token, expected_turn=0, request_id="shared")

    with ThreadPoolExecutor(max_workers=2) as workers:
        a, b = workers.map(submit, (engine, other))

    assert a == b and a["changes"]
    assert engine.turn_counter == other.turn_counter == 1
    with pytest.raises(TurnConflict, match="其他行动"):
        engine.process_turn("我前往帆布棚。", expected_turn=0, request_id="shared")
