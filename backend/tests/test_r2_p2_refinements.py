"""Regression tests for Seraphine R2 final review P2 refinements across blood_key and ember_road."""
from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine


STORIES = Path(__file__).resolve().parents[1] / "data" / "stories"


class NoStoryModel:
    def call(self, *args, **kwargs):
        pytest.fail("P2 refinement regression test should resolve without LLM calls")

    call_stream = call


def _engine(tmp_path, story_id):
    for path in (STORIES / story_id).glob("*.json"):
        copy2(path, tmp_path)
    return GameEngine(str(tmp_path), llm=NoStoryModel(), action_secret=f"p2-{story_id}")


def test_p2_1_blood_key_stage_free_phrases_map_to_call_witness(tmp_path):
    engine = _engine(tmp_path, "blood_key")
    world = engine.world_state
    world.state["clock"] = 130
    world.state["location"] = "cabin_2"
    world.state.setdefault("relocations", {})["shen"] = "cabin_2"
    world.flags["shen_trust"] = True
    world.learn("f_shen_witness_plant", "player", "测试前置")
    engine._store(world, [], 0)

    for phrase in ("我没说话，只是转头看向沈微。", "转头看向沈微", "让她说", "请她作证", "我抬眼望向沈微。"):
        assert engine.world_state.deadline_proposal(phrase) == {
            "action": "deadline_choice",
            "choice": "call_witness",
        }

    for phrase in ("我没有望向沈微。", "我能不能望向沈微？", "如果我望向沈微。"):
        assert engine.world_state.deadline_proposal(phrase)["choice"] is None
    result = engine.process_turn("我抬眼望向沈微。", include_details=True)
    assert engine.world_state.flags.get("shen_testified_police") is True
    assert "沈微" in result["narration"]


def test_p2_2_blood_key_torn_note_epilogue_comes_before_afterward(tmp_path):
    engine = _engine(tmp_path, "blood_key")
    world = engine.world_state
    world.flags["zhao_exposed"] = True
    world.learn("f_torn_note", "player", "测试前置")
    world._finish()
    ending = world.state["ending"]

    assert ending["title"] == "隧道尽头的证人"
    assert "便签残片一并封进了证物袋" in ending["scene"]
    assert "便签残片一并封进了证物袋" not in ending["afterword"]["text"]
    assert ending["afterword"]["text"].rstrip().endswith("阳光落在你手上，纸页还有一点潮。")


def test_p2_5_blood_key_hide_key_text_is_tool_neutral(tmp_path):
    engine = _engine(tmp_path, "blood_key")
    result = engine.process_turn("我拿手帕把钥匙血迹擦净，塞进床垫暗缝里。", include_details=True)
    assert engine.world_state.flags.get("key_hidden") is True
    assert "湿毛巾" not in result["narration"]
    assert "把3号黄铜钥匙齿槽里的干涸血渍一寸寸擦净" in result["narration"]
    assert "湿毛巾" not in engine.world_state.description()


def test_p2_3_ember_road_release_bell_after_0530_uses_seven_then_two_headlights(tmp_path):
    engine = _engine(tmp_path, "ember_road")
    world = engine.world_state
    world.state["location"] = "peak"
    world.state["clock"] = 335  # 05:35 (>= 05:30)
    world.flags.update({"trail_marked": True, "scout_ready": True, "echo_released": True})
    engine._store(world, [], 0)

    option = next(
        row for row in engine.get_world_view()["action_options"]
        if row["kind"] == "inspect" and row["target_id"] == "release_bell"
    )
    result = engine.process_turn(action_id=option["id"], expected_turn=0, request_id="p2-3-bell")
    assert "七盏车灯一盏接一盏地动起来。过了一会儿，雾里又亮起两盏。" in result["narration"]
    assert "九盏车灯" not in result["narration"]


def test_p2_4_ember_road_backtracking_uses_short_revisit_views(tmp_path):
    engine = _engine(tmp_path, "ember_road")
    engine.process_turn("领走灰玻璃灯。")
    world = engine.world_state
    world.flags.update({"forest_open": True, "scout_ready": True, "winch_free": True})
    world.learn("keeper_record", "player", "测试前置")

    world.state["location"] = "forest"
    forest_desc = world.description()
    assert "最后一截桥板在身后响了一下" not in forest_desc
    assert "被落枝堵住" not in forest_desc

    world.state["location"] = "post"
    assert "正把灰玻璃灯擦干" not in world.description()

    world.state["location"] = "camp"
    assert "立刻攥住一把短刀" not in world.description()

    world.state["location"] = "archive"
    assert "把半块饼掰给你" not in world.description()

    world.state["location"] = "under_tower"
    assert "最细的一股还紧绷着" not in world.description()
