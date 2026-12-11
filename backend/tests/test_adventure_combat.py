from copy import deepcopy

import pytest

from adventure_combat import explicit_intent
from test_scenario_framework import new_world


@pytest.fixture
def world():
    baseline = new_world("tidepost")
    seed = deepcopy(baseline.seed)
    seed["combat"] = {
        "player": {"hp": 16, "attack": 5, "defense": 2},
        "level_xp": [6, 14, 26],
        "encounters": {
            "wisp": {"name": "余烬妖", "location": "office", "hp": 7, "attack": 4, "defense": 1,
                     "xp": 6, "victory_flag": "wisp_felled"},
            "guard": {"name": "石像守卫", "location": "shed", "hp": 2, "attack": 1, "defense": 8,
                      "xp": 20, "requires": {"flag": ["wisp_felled", True]}},
        },
    }
    return type(baseline).new(seed, baseline.pc)


def attack(world, target="wisp"):
    return world.apply({"action": "combat_attack", "target": target}, "快捷攻击", typed=True)


def stats(world):
    return world.player_view()["combat"]


def test_legacy_story_does_not_project_combat():
    world = new_world("tidepost")
    assert "combat" not in world.player_view() and "combat" not in world.to_dict()
    assert explicit_intent(world, "攻击") is None


@pytest.mark.parametrize("words", ["攻击石像守卫", "攻击陌生影子"])
def test_named_unavailable_target_blocks_with_no_hint_or_world_change(words, world):
    before = world.to_dict()
    proposal = explicit_intent(world, words)
    assert proposal == {"action": "combat_attack", "target": None}
    ruling = world.apply(proposal, words)
    assert ruling["outcome"] == "blocked"
    assert words[2:] not in "".join(ruling["beats"])
    assert world.to_dict() == before
    assert explicit_intent(world, "如果攻击余烬妖呢？") is None
    assert explicit_intent(world, "攻击余烬妖会怎样？") is None


@pytest.mark.parametrize("words", [
    "如果我握紧兵刃迎上去攻击余烬妖呢？",
    "我握紧兵刃迎上去攻击余烬妖吗？",
    "我握紧兵刃但不攻击余烬妖。",
    "“我握紧兵刃迎上去攻击余烬妖！”",
    "我握紧兵刃迎上去攻击余烬妖，再退回帆布棚。",
    "我握紧兵刃迎上去攻击石像守卫。",
    "拔刀，但不攻击余烬妖。",
    "要是拔刀，攻击余烬妖？",
    "再砍一刀",
])
def test_described_attack_requires_an_affirmative_command_against_a_local_target(words, world):
    before = world.to_dict()
    assert explicit_intent(world, words) is None
    ruling = world.apply({"action": "combat_attack", "target": "wisp"}, words)
    assert ruling["outcome"] == "blocked"
    assert world.to_dict() == before


def test_rounds_and_retries_use_ledger_custody(world):
    clock = world.clock
    assert stats(world)["available_encounters"] == [
        {"id": "wisp", "name": "余烬妖", "hp": 7, "max_hp": 7, "attack": 4, "defense": 1},
    ]
    assert attack(world, "guard")["outcome"] == "blocked"
    assert world.clock == clock

    proposal = explicit_intent(world, "攻击 余烬妖！")
    assert proposal == {"action": "combat_attack", "target": "wisp"}
    assert world.apply(proposal, "攻击 余烬妖！")["outcome"] == "success"
    assert world.clock == clock + 1
    assert (stats(world)["hp"], stats(world)["encounter"]["hp"]) == (14, 3)

    saved = world.to_dict()
    world = type(world).from_dict(saved, world.seed, world.pc)
    assert explicit_intent(world, "再砍一刀！") == {"action": "combat_attack", "target": "wisp"}
    assert explicit_intent(world, "别再砍一刀") is None
    assert attack(world, "guard")["outcome"] == "blocked"
    assert world.apply({"action": "move", "destination": "shed"}, "逃往帆布棚。", typed=True)["outcome"] == "blocked"
    assert world.apply({"action": "combat_status"}, "查看属性")["outcome"] == "success"
    assert world.clock == clock + 1 and world.location == "office"
    assert world.apply({"action": "combat_attack", "target": "wisp"}, "我考虑要不要攻击余烬妖")["outcome"] == "blocked"

    assert attack(world)["outcome"] == "success"
    assert world.clock == clock + 2
    assert (stats(world)["hp"], stats(world)["xp"], stats(world)["level"]) == (14, 6, 2)
    assert stats(world)["unspent_points"] == 1 and stats(world)["next_level_xp"] == 14
    assert world.flags["wisp_felled"] and stats(world)["encounter"] is None
    assert attack(world)["outcome"] == "blocked"
    assert stats(world)["xp"] == 6 and world.clock == clock + 2


@pytest.mark.parametrize(("word", "key", "value"), [
    ("加攻击", "attack", 6), ("加防御", "defense", 3), ("加生命", "max_hp", 20),
])
def test_upgrade_spends_one_point_without_resetting_clock_or_hp(word, key, value, world):
    attack(world)
    attack(world)
    clock = world.clock
    request = explicit_intent(world, word)
    assert world.apply(request, word)["outcome"] == "success"
    assert stats(world)[key] == value
    assert stats(world)["hp"] == (18 if key == "max_hp" else 14)
    assert stats(world)["unspent_points"] == 0 and world.clock == clock
    assert world.apply(request, word)["outcome"] == "blocked"
    assert stats(world)[key] == value


def test_victory_opens_later_encounter_and_can_reach_multiple_xp_thresholds(world):
    world.apply({"action": "move", "destination": "shed"}, "前往帆布棚", typed=True)
    assert stats(world)["available_encounters"] == []
    world.apply({"action": "move", "destination": "office"}, "前往邮所", typed=True)
    attack(world)
    attack(world)
    world.apply({"action": "move", "destination": "shed"}, "前往帆布棚", typed=True)
    assert stats(world)["available_encounters"][0]["id"] == "guard"
    assert attack(world, "guard")["outcome"] == "success"
    assert (stats(world)["hp"], stats(world)["encounter"]["hp"]) == (13, 1)
    assert world.apply({"action": "combat_upgrade", "stat": "hp"}, "加生命")["outcome"] == "blocked"
    assert stats(world)["unspent_points"] == 1
    assert attack(world, "guard")["outcome"] == "success"
    assert (stats(world)["level"], stats(world)["xp"], stats(world)["unspent_points"]) == (4, 26, 3)
    assert stats(world)["next_level_xp"] is None


def test_one_hp_defeat_ends_without_rewards_or_story_settlement(world):
    world.state["combat"]["hp"] = 1
    ruling = attack(world)
    assert ruling["finished"]
    view = world.player_view()
    assert view["finished"] and view["ending"]["title"] == "旅程止步"
    assert (stats(world)["hp"], stats(world)["xp"], stats(world)["encounter"]) == (0, 0, None)
    assert stats(world)["available_encounters"] == [] and "wisp_felled" not in world.flags
    loaded = type(world).from_dict(world.to_dict(), world.seed, world.pc)
    assert loaded.player_view()["ending"] == view["ending"]
    assert loaded._holder("meds") == "shed"
