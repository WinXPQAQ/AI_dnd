import json
from pathlib import Path

import pytest

from game_engine import GameEngine, TurnConflict


class NoModel:
    def call(self, *args, **kwargs):
        pytest.fail("Combat commands must use the world rules without consulting a model.")

    call_stream = call


class LlmNarratorRuntime:
    narrator_mode = "llm"

    def registry(self, current):
        return current


@pytest.fixture
def game(tmp_path):
    story = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost" / "story_seed.json"
    seed = json.loads(story.read_text())
    seed["combat"] = {
        "player": {"hp": 16, "attack": 5, "defense": 2},
        "level_xp": [6, 14, 26],
        "encounters": {
            "spirit": {"name": "石灵", "location": "office", "hp": 7, "attack": 4, "defense": 1, "xp": 6},
            "wolf": {"name": "灰狼", "location": "shed", "hp": 8, "attack": 3, "defense": 1, "xp": 8},
        },
    }
    (tmp_path / "story_seed.json").write_text(json.dumps(seed, ensure_ascii=False))
    return GameEngine(str(tmp_path), llm=NoModel(), action_secret="test-combat")


def option(view, kind, target):
    return next(row for row in view["action_options"] if row["kind"] == kind and row["target_id"] == target)


def test_signed_attack_retry_replay_and_stat_choice(game):
    view = game.session_payload()["world_view"]
    assert view["combat"]["level"] == 1 and view["combat"]["hp"] == 16
    assert [actor["id"] for actor in view["combat"]["available_encounters"]] == ["spirit"]
    first = option(view, "combat_attack", "spirit")
    assert first == view["action_options"][0] and "石灵" in first["label"]
    attack = {"action_id": first["id"], "expected_turn": 0, "request_id": "first-attack",
              "runtime": LlmNarratorRuntime()}

    turn = game.process_turn(**attack)
    archived = game.snapshot_path.read_bytes()
    assert game.process_turn(**attack) == turn
    assert turn["world_view"]["combat"]["hp"] == 14
    assert turn["world_view"]["combat"]["encounter"]["hp"] == 3
    second, = turn["world_view"]["action_options"]
    assert second["kind"] == "combat_attack" and second["id"] != first["id"]
    assert turn["trace"]["dm"]["proposed_steps"] == ["combat_attack"]
    assert turn["trace"]["dm"]["intent_source"] == "rule" and not turn["trace"]["stalled"]
    assert any(change["kind"] == "combat" and "14/16" in change["label"] for change in turn["changes"])
    replay = game.replay_turn(1, runtime=LlmNarratorRuntime())
    assert replay["trace"]["world_diff"]["committed_facts"] == turn["trace"]["world_diff"]["committed_facts"]
    with pytest.raises(TurnConflict, match="不可用"):
        game.process_turn(action_id=first["id"], expected_turn=1, request_id="stale-attack")
    assert game.snapshot_path.read_bytes() == archived

    victory = game.process_turn(action_id=second["id"], expected_turn=1, request_id="second-attack")
    stats = victory["world_view"]["combat"]
    assert stats["encounter"] is None and stats["available_encounters"] == []
    assert (stats["level"], stats["xp"], stats["unspent_points"]) == (2, 6, 1)
    upgrades = victory["world_view"]["action_options"][:3]
    assert [(row["kind"], row["target_id"]) for row in upgrades] == [
        ("combat_upgrade", "attack"), ("combat_upgrade", "defense"), ("combat_upgrade", "hp"),
    ]
    level_up = {"action_id": upgrades[0]["id"], "expected_turn": 2, "request_id": "level-up"}
    upgraded = game.process_turn(**level_up)
    assert game.process_turn(**level_up) == upgraded
    assert upgraded["world_view"]["combat"]["attack"] == 6
    assert upgraded["world_view"]["combat"]["unspent_points"] == 0
    assert all(row["kind"] != "combat_upgrade" for row in upgraded["world_view"]["action_options"])


def test_free_combat_turns_and_blocked_travel_are_deterministic(game):
    opening = game.get_world_view()
    offstage = game.process_turn("攻击灰狼。")
    assert offstage["world_view"]["combat"] == opening["combat"]
    assert offstage["world_view"]["minute"] == opening["minute"]
    assert offstage["trace"]["world_diff"]["rejected_actions"] == ["combat_attack (blocked)"]
    first = game.process_turn("攻击石灵。")
    focus = first["world_view"]["combat"]
    minute = first["world_view"]["minute"]
    blocked = game.process_turn("去帆布棚。")
    assert blocked["world_view"]["combat"] == focus
    assert blocked["world_view"]["minute"] == minute
    assert blocked["world_view"]["location"]["id"] == "office"
    assert "石灵" in blocked["narration"] and "没能" in blocked["narration"]
    assert blocked["trace"]["dm"]["intent_source"] == "dm_adjudicate"
    status = game.process_turn("查看属性")
    assert status["world_view"]["combat"] == focus and status["world_view"]["minute"] == minute
    assert "14/16" in status["narration"]
    victory = game.process_turn("攻击")
    assert victory["world_view"]["combat"]["xp"] == 6
    upgraded = game.process_turn("加生命")
    stats = upgraded["world_view"]["combat"]
    assert (stats["hp"], stats["max_hp"], stats["unspent_points"]) == (18, 20, 0)


@pytest.fixture
def ember_bridge(tmp_path):
    story = Path(__file__).resolve().parents[1] / "data" / "stories" / "ember_road"
    for source in story.glob("*.json"):
        (tmp_path / source.name).write_bytes(source.read_bytes())
    game = GameEngine(str(tmp_path), llm=NoModel(), action_secret="test-combat")
    view = game.get_world_view()
    lamp = option(view, "inspect", "take_lamp")
    lit = game.process_turn(action_id=lamp["id"], expected_turn=0, request_id="take-lamp")
    bridge = option(lit["world_view"], "move", "bridge")
    game.process_turn(action_id=bridge["id"], expected_turn=1, request_id="go-bridge")
    return game


@pytest.mark.parametrize("words", ["我握紧兵刃迎上去攻击灰脊狼！", "拔刀，攻击灰脊狼"])
def test_ember_road_typed_attacks_keep_stats_and_use_authored_beats(ember_bridge, words):
    arrived = ember_bridge.get_world_view()
    turn = ember_bridge.process_turn(words)
    view = turn["world_view"]
    assert turn["trace"]["dm"]["proposed_steps"] == ["combat_attack"]
    assert turn["trace"]["dm"]["intent_source"] == "rule"
    assert view["location"]["id"] == "bridge"
    assert view["minute"] == arrived["minute"] + 1
    assert (view["combat"]["hp"], view["combat"]["encounter"]["hp"]) == (14, 3)
    assert "爪尖刮过湿木板" in turn["narration"] and "肩头一沉" in turn["narration"]
    assert "点伤害" not in turn["narration"]

    victory = ember_bridge.process_turn("再砍一刀")
    stats = victory["world_view"]["combat"]
    assert (stats["hp"], stats["xp"], stats["level"], stats["unspent_points"]) == (14, 6, 2, 1)
    assert "它伏下去，没再扑来" in victory["narration"] and "掌根已经不抖了" in victory["narration"]
    assert "刚才用上了什么功夫" not in victory["narration"]
    assert "点经验" not in victory["narration"]

    upgraded = ember_bridge.process_turn("加攻击")
    assert upgraded["world_view"]["combat"]["attack"] == 6
    assert "手腕收得更稳" in upgraded["narration"] and "等级" not in upgraded["narration"]


def test_ember_road_unnamed_crossing_reuses_bridge_rules_without_a_recap(ember_bridge):
    minute = ember_bridge.get_world_view()["minute"]
    for _ in range(2):
        blocked = ember_bridge.process_turn("往前走，过桥")
        assert blocked["world_view"]["location"]["id"] == "bridge"
        assert blocked["world_view"]["minute"] == minute
        assert "桥钉上的红绳" in blocked["narration"] and "护路人" not in blocked["narration"]
        assert blocked["trace"]["world_diff"]["rejected_actions"] == ["move (blocked)"]
        assert "orientation" not in blocked["trace"]
    ember_bridge.process_turn("攻击灰脊狼")
    ember_bridge.process_turn("再砍一刀")
    crossed = ember_bridge.process_turn("往前走，过桥")
    assert crossed["world_view"]["location"]["id"] == "forest"
    assert crossed["world_view"]["minute"] == minute + 7
