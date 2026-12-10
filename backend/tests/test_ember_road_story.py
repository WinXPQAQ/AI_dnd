from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine


class NoStoryModel:
    def call(self, *args, **kwargs):
        pytest.fail("Authored Ember Road route should resolve without a model")

    call_stream = call


@pytest.fixture
def ember_road(tmp_path):
    authored = Path(__file__).resolve().parents[1] / "data" / "stories" / "ember_road"
    for path in authored.glob("*.json"):
        copy2(path, tmp_path)
    return GameEngine(str(tmp_path), llm=NoStoryModel(), action_secret="ember-road-test")


def choose(engine, kind, target):
    option = next(row for row in engine.get_world_view()["action_options"]
                  if row["kind"] == kind and row["target_id"] == target)
    turn = engine.turn_counter
    turn_result = engine.process_turn(action_id=option["id"], expected_turn=turn,
                                     request_id=f"ember-road-{turn}", include_details=True)
    assert turn_result["trace"]["world_diff"]["rejected_actions"] == []
    return turn_result


def actions(engine, *choices):
    for kind, target in choices:
        choose(engine, kind, target)


def reach_the_peak_without_combat(engine):
    opening = engine.get_world_view()
    assert opening["location"]["id"] == "post"
    assert not opening["location"]["connections"]
    assert not engine.world_state.knows("player", "rescuer")
    assert not engine.world_state.knows("brin", "rescuer")
    actions(engine, ("inspect", "take_lamp"), ("talk", "brin"), ("move", "bridge"),
            ("inspect", "inspect_bridge"), ("inspect", "bypass_bridge"), ("move", "forest"),
            ("inspect", "inspect_staff"), ("inspect", "clear_forest"), ("move", "camp"))
    choose(engine, "talk", "nira")
    assert engine.world_state.knows("player", "rescuer")
    assert not engine.world_state.knows("brin", "rescuer")
    assert not engine.world_state.knows("taren", "rescuer")
    actions(engine, ("inspect", "tend_scout"), ("move", "forest"), ("move", "mirror"),
            ("inspect", "inspect_sluice"), ("inspect", "open_sluice"), ("move", "archive"),
            ("talk", "taren"), ("inspect", "read_note"), ("inspect", "take_gate_key"),
            ("move", "workshop"), ("inspect", "inspect_guard"), ("inspect", "pass_guard"),
            ("inspect", "open_shutter"), ("move", "under_tower"), ("inspect", "inspect_winch"),
            ("inspect", "release_winch"), ("move", "tower"), ("inspect", "hear_echo"),
            ("inspect", "calm_echo"), ("move", "peak"), ("inspect", "mark_trail"))


@pytest.mark.parametrize(("decision", "other", "title"), [
    ("release_bell", "bind_bell", "最后一次白钟"),
    ("bind_bell", "release_bell", "钟声还会响"),
])
def test_ember_road_authored_journey_survives_reload_and_has_distinct_endings(ember_road, decision, other, title):
    reach_the_peak_without_combat(ember_road)
    assert ember_road.turn_counter >= 25
    reloaded = GameEngine(str(ember_road.story_dir), conversation_id=ember_road.session_id,
                          llm=NoStoryModel(), action_secret="ember-road-test")
    assert reloaded.get_world_view() == ember_road.get_world_view()
    choose(reloaded, "inspect", decision)
    assert other not in {row["target_id"] for row in reloaded.get_world_view()["action_options"]}
    final = choose(reloaded, "appointment", "peak")["world_view"]
    assert final["finished"] and final["ending"]["title"] == title
    assert final["ending"]["afterword"]["label"] == "后来"
