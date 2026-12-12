from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine
from scenario_world import ScenarioWorld


@pytest.fixture
def train(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "blood_key"
    for path in source.glob("*.json"):
        copy2(path, tmp_path)
    return GameEngine(str(tmp_path), llm=TrainModel(), action_secret="blood-key-test")


class TrainModel:
    def call(self, *args, **kwargs):
        pytest.fail("These scripted routes use signed actions or authored timing")

    def call_stream(self, *args, **kwargs):
        yield "我现在无话可说。"


def choose(engine, kind, target):
    option = next(row for row in engine.get_world_view()["action_options"]
                  if row["kind"] == kind and row["target_id"] == target)
    turn = engine.turn_counter
    result = engine.process_turn(action_id=option["id"], expected_turn=turn,
                                 request_id=f"blood-key-{turn}", include_details=True)
    assert not result["trace"]["world_diff"]["rejected_actions"]
    return result


def inspect(engine, rule):
    return choose(engine, "inspect", rule)


def move(engine, destination):
    return choose(engine, "move", destination)


def enter_crime_scene(train):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    inspect(train, "ask_chen_open_cabin3")
    move(train, "cabin_3")


def test_legacy_fact_text_is_refreshed_without_changing_sources_or_proof_ids(train):
    inspect(train, "inspect_letter")
    enter_crime_scene(train)
    inspect(train, "inspect_cabin3_window")
    inspect(train, "inspect_cabin3_medcase")
    world = train.world_state
    seen = world.to_dict()
    seen["facts"]["f_letter_linmu"]["text"] = "林牧 · 704次夜车3号厢，康宁劣药底片，速来。"
    seen["facts"]["f_window_escape"]["text"] = "林牧没死，负伤跳窗逃生。"
    seen["facts"]["f_velvet_thread"]["text"] = "这就是沈微大衣袖口的线头。"
    seen["facts"]["f_med_case"]["text"] = "现场物证和赵明远的手伤吻合。"

    restored = ScenarioWorld.from_dict(seen, world.seed, world.pc)
    cards = {row["id"]: row["text"] for row in restored.facts_for("player")}
    for key in ("f_letter_linmu", "f_window_escape", "f_velvet_thread", "f_med_case"):
        assert cards[key] == world.seed["facts"][key]["text"]
        assert restored.state["facts"][key]["sources"] == seen["facts"][key]["sources"]
        assert restored.knows("player", key)
    assert "沈微" not in cards["f_velvet_thread"]
    assert "赵明远" not in cards["f_med_case"]
    assert "林牧" not in cards["f_window_escape"]
    assert "林牧" not in cards["f_letter_linmu"]
