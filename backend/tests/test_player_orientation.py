from pathlib import Path
from shutil import copy
from unittest.mock import Mock

from game_engine import GameEngine
from orientation import player_orientation


class ModelNarration:
    narrator_mode = "llm"

    def registry(self, base_registry):
        return base_registry


def adventure(tmp_path, story="tidepost"):
    library = Path(__file__).resolve().parents[1] / "data" / "stories"
    for file in (library / story).glob("*.json"):
        copy(file, tmp_path)
    engine = GameEngine(tmp_path, action_secret="test")
    engine.registry.get_agent_runtime = Mock(side_effect=AssertionError("orientation called a model"))
    return engine


def test_start_and_direct_confusion_explain_the_public_choice_without_advancing_world(tmp_path):
    engine = adventure(tmp_path)
    opening = engine.play_opening_scene()
    assert all(detail in opening for detail in ("林舟", "潮尺邮所", "五点", "哪件先走", "帆布棚"))
    before = engine.world_state.to_dict()
    request = {"expected_turn": 0, "request_id": "orientation", "runtime": ModelNarration()}

    result = engine.process_turn("我在哪要干嘛", **request)

    assert result["turn_counter"] == 1
    assert result["trace"]["dm"]["proposed_steps"] == ["orientation"]
    assert result["trace"]["narrator"]["mode"] == "template"
    assert all(detail in result["narration"] for detail in ("林舟", "潮尺邮所", "16:10", "17:00", "药筐和邮袋送到对岸", "货签"))
    assert not any(secret in result["narration"] for secret in ("六封", "青岬诊所", "冰柜", "旧堤"))
    assert not result["npc_lines"] and not result["changes"]
    assert engine.world_state.to_dict() == before
    assert engine.process_turn("我在哪要干嘛", **request) == result
    saved = engine.snapshot_path.read_bytes()
    replay = engine.replay_turn(1, runtime=ModelNarration())
    assert [entry["text"] for entry in replay["entries"]] == ["我在哪要干嘛", result["narration"]]
    assert engine.snapshot_path.read_bytes() == saved
    engine.registry.get_agent_runtime.assert_not_called()


def test_orientation_uses_current_location_and_keeps_previous_turn_trace(tmp_path):
    engine = adventure(tmp_path)
    option = next(option for option in engine.get_world_view()["action_options"] if option["target_id"] == "shed")
    engine.process_turn(action_id=option["id"], expected_turn=0, request_id="move")
    before = engine.world_state.to_dict()

    result = engine.process_turn("我现在在哪？接下来该做什么？")

    assert "你在帆布棚" in result["narration"]
    assert "先去帆布棚" not in result["narration"]
    assert result["world_view"]["minute"] == before["clock"]
    assert engine.world_state.to_dict() == before


def test_recap_keeps_priorities_current_after_the_last_boat_arrives(tmp_path):
    engine = adventure(tmp_path)
    state = engine.world_state
    state.state.update(clock=1028, location="opposite", follow_through={"until": 1040, "checked": {}})
    engine._store(state, engine.get_transcript_entries(), 0)

    result = engine.process_turn("我是谁？我现在该做什么？")

    assert all(detail in result["narration"] for detail in ("林舟", "交班簿", "17:20"))
    assert "只能装一件大货" not in result["narration"]
    assert "先去帆布棚" not in result["narration"]


def test_recap_points_to_closing_after_all_register_receipts_are_checked(tmp_path):
    from test_landing import split_delivery

    engine = adventure(tmp_path)
    world = split_delivery()
    world.apply({"action": "wait", "until_minute": 1020}, "等到十七点。")
    check = {"action": "inspect_receipts", "item": "meds"}
    world.apply(check, "我在窗口翻开交班簿，查看药筐的收件章。")
    engine._store(world, [], 0)
    partial = engine.process_turn("我现在该做什么？")
    assert "你可以查交班簿" in partial["narration"]

    world.apply({"action": "inspect_receipts", "item": "mail"}, "我翻交班簿核对邮袋的签收记录。")
    engine._store(world, [], 0)
    complete = engine.process_turn("我现在该做什么？")
    assert "可以合上簿子，结束今晚值班" in complete["narration"]
    assert "你可以查交班簿" not in complete["narration"]


def test_successful_cart_repair_breaks_a_stalled_turn_sequence(tmp_path):
    engine = adventure(tmp_path)
    model = Mock()
    model.call.side_effect = ['{"action":"inspect"}', '{"action":"story_rule","rule":"repair"}']
    engine.registry.get_agent_runtime.side_effect = None
    engine.registry.get_agent_runtime.return_value = (model, "unit-test")
    world = engine.world_state
    world.state["location"] = "shed"
    engine._store(world, [], 0)
    first = engine.process_turn("看看四周。")
    assert first["trace"]["stalled"]

    repaired = engine.process_turn("来，我帮着搭把手，把你这推车扶正、把轮子修好吧！")
    assert engine.world_state.flags["cart"]
    assert not repaired["trace"]["stalled"] and "orientation" not in repaired["trace"]
    assert not any(change["kind"] != "time" for change in repaired["changes"])


def test_emberlight_orientation_uses_its_own_assignment_and_respects_actual_actions(tmp_path):
    engine = adventure(tmp_path, "emberlight_demo_v1")
    result = engine.process_turn("我想知道我是谁、我为什么来这里")
    assert all(detail in result["narration"] for detail in ("赛伦·弧光", "星辉学院", "灯芯", "次日18:00"))
    view = engine.world_state.player_view()
    setup = engine.seed["world_meta"]["orientation"]
    for text in ("我问村长：我在哪要干嘛？", "我在哪？我去铁匠铺。", "我问他来这里做什么。",
                 "我在哪？我是谁？我完全没听懂现在到底要干嘛？我前往铁匠铺。"):
        assert player_orientation(text, engine.player_display_name, view, setup) is None


def test_confusion_in_playtest_gets_a_recap_and_the_stakes(tmp_path):
    engine = adventure(tmp_path)
    for text in ("我在哪？我是谁？我完全没听懂现在到底要干嘛？", "没听懂。",
                 "我是谁？我在哪？我没听懂。现在该做什么？我为什么来这里？不管会怎样？",
                 "关我什么事啊？为什么非要我来管这两件货，不管会怎样？"):
        result = engine.process_turn(text)
        assert result["trace"]["orientation"] == "requested"
        assert not result["changes"]
        assert all(detail in result["narration"] for detail in ("林舟", "潮尺邮所", "17:00", "货签"))
    stakes = engine.seed["world_meta"]["orientation"]["stakes"]["末船收缆"]
    assert stakes in result["narration"]
    engine.registry.get_agent_runtime.assert_not_called()


def test_second_stalled_turn_gets_current_orientation_and_replays_it(tmp_path):
    engine = adventure(tmp_path)
    model = Mock()
    model.call.return_value = '{"action":"inspect"}'
    engine.registry.get_agent_runtime.return_value = (model, "unit-test")
    engine.registry.get_agent_runtime.side_effect = None

    first = engine.process_turn("留在这儿，看看周围。")
    second = engine.process_turn("再看看四周。")
    third = engine.process_turn("我还是看看周围。")

    assert first["trace"]["stalled"] and "orientation" not in first["trace"]
    assert second["trace"]["orientation"] == "two_stalled_turns"
    assert "先去帆布棚" in second["narration"]
    assert "orientation" not in third["trace"]
    saved = engine.snapshot_path.read_bytes()
    replay = engine.replay_turn(2)
    assert replay["trace"]["orientation"] == "two_stalled_turns"
    assert replay["entries"][-1]["text"] == second["turn_entries"][-1]["text"]
    assert engine.snapshot_path.read_bytes() == saved
