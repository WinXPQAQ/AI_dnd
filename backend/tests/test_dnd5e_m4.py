"""M4 invariants for persistent hazards, action economy and public visibility."""

from copy import deepcopy
import json
from pathlib import Path

from dnd5e.compendium import DEFAULT_RULES
from dnd5e.kernel import from_seed, new_state, resolve, tactical_grid
from dnd5e.projection import project_view
from dnd5e.types import Command, DrawResult


class FixedDice:
    def __init__(self, *faces):
        self.faces = faces

    def draw(self, cursor, sides):
        face = self.faces[cursor]
        assert 1 <= face <= sides
        return DrawResult(face, cursor + 1)


def submit(state, kind, rng, actor="pc", **args):
    version = state["state_version"]
    return resolve(state, Command(kind, actor, args, f"m4-{version}", version), DEFAULT_RULES, rng)


def play(state, kind, rng, actor="pc", **args):
    result = submit(state, kind, rng, actor, **args)
    assert result.ok, (kind, args, result.reason)
    return result.state


def test_grease_saves_on_cast_first_entry_and_turn_end_and_never_ignites():
    state = new_state({
        "pc": {"name": "法师", "team": "party", "pos": [0, 0], "hp": 20, "ac": 12,
               "slots": {"1": 2}, "spells": ["grease", "fire_bolt"]},
        "scout": {"name": "斥候", "team": "party", "pos": [2, 0], "hp": 10, "ac": 12},
    }, {"cells": [[x, y] for x in range(6) for y in (0, 1)]},
       objects={"oil": {"holder": "pc", "equipment_id": "oil_flask"}})
    rng = FixedDice(18, 3, 1, 2, 18, 3)
    state = play(state, "enter_turn_based", rng)
    cast = submit(state, "cast_spell", rng, spell_id="grease", pos=[2, 0], slot_level=1)
    assert cast.ok and cast.state["actors"]["scout"]["conditions"] == ["prone"]
    assert [e.payload["trigger"] for e in cast.events if e.kind == "grease_save"] == ["cast"]
    assert tactical_grid(cast.state).step_cost_ft([1, 0], [2, 1]) == 10
    assert cast.state["actors"]["pc"]["slots"] == {"1": 1}

    state = play(cast.state, "end_turn", rng)
    stood = play(state, "combat_maneuver", rng, "scout", maneuver="stand")
    assert stood["actors"]["scout"]["resources"]["movement_ft"] == 15
    state = play(stood, "end_turn", rng, "scout")
    assert state["actors"]["scout"]["conditions"] == ["prone"]
    moved = submit(state, "move", rng, path=[[1, 0], [2, 1], [3, 1], [4, 1]])
    assert moved.ok and moved.state["actors"]["pc"]["resources"]["movement_ft"] == 0
    assert [e.payload["trigger"] for e in moved.events if e.kind == "grease_save"] == ["enter"]
    state = play(moved.state, "combat_maneuver", rng, maneuver="dash")
    returned = submit(json.loads(json.dumps(state)), "move", rng, to=[3, 1])
    assert returned.ok and not any(e.kind == "grease_save" for e in returned.events)
    ended = submit(returned.state, "end_turn", rng)
    assert ended.ok and [e.payload["trigger"] for e in ended.events if e.kind == "grease_save"] == ["turn_end"]

    state = play(ended.state, "exit_turn_based", rng)
    state = play(state, "end_encounter", rng)
    state = play(state, "wait", rng, seconds=6)
    refused = submit(state, "cast_spell", rng, spell_id="fire_bolt", pos=[3, 1])
    assert refused.reason == "no_unlit_oil" and refused.state == state
    state = play(state, "use_oil", rng, item_id="oil", action="pour", pos=[3, 1])
    state = play(state, "cast_spell", rng, spell_id="fire_bolt", pos=[3, 1])
    assert {area["kind"] for area in project_view(state)["tactical_map"]["areas"]} == {"grease", "burning_oil"}
    state = play(state, "wait", rng, seconds=60)
    assert state["actors"]["pc"]["conditions"] == ["prone"] and not state["effects"]
    assert tactical_grid(state).step_cost_ft([1, 0], [2, 1]) == 5


def test_fighter_extra_action_only_buys_non_magic_and_rest_recovers_correct_uses():
    state = new_state({
        "pc": {"name": "战士", "pos": [0, 0], "zone": "hall", "hp": 8, "max_hp": 28, "ac": 16, "level": 3,
               "spells": ["minor_illusion", "mage_hand", "grease"], "slots": {"1": 1},
               "features": {
                   "second_wind": {"name": "回气", "uses": 2, "max_uses": 2, "short_rest_recover": 1,
                                   "recharge": "long_rest"},
                   "action_surge": {"name": "动作如潮", "uses": 1, "max_uses": 1, "recharge": "short_rest"},
               }},
    }, {"cells": [[0, 0], [1, 0], [2, 0], [1, 1], [2, 1]]},
       zones={"hall": {"bounds": [[0, 0], [2, 1]]}})
    rng = FixedDice(16, 4, 5)
    state = play(state, "enter_turn_based", rng)
    surged = play(state, "use_feature", rng, feature_id="action_surge")
    dashed = play(surged, "combat_maneuver", rng, maneuver="dash")
    assert dashed["actors"]["pc"]["resources"]["action"]
    assert not dashed["actors"]["pc"]["resources"]["extra_action"]

    cast = play(surged, "cast_spell", rng, spell_id="minor_illusion", pos=[1, 0], form="image", subject="木箱")
    for spell, args, reason in (("mage_hand", {"pos": [1, 0], "action": "move"}, "magic_unavailable"),
                                ("grease", {"pos": [1, 0]}, "spell_unavailable")):
        refused = submit(cast, "cast_spell", rng, spell_id=spell, **args)
        assert refused.reason == reason and refused.state == cast
    first = play(cast, "use_feature", rng, feature_id="second_wind")
    assert first["actors"]["pc"]["hp"] == 15
    state = play(first, "end_turn", rng)
    assert not state["actors"]["pc"]["resources"].get("extra_action")
    second = play(state, "use_feature", rng, feature_id="second_wind")
    assert second["actors"]["pc"]["hp"] == 23
    state = play(second, "end_encounter", rng)
    short = play(state, "short_rest", rng, hit_dice=0)
    features = short["actors"]["pc"]["features"]
    assert features["second_wind"]["uses"] == 1 and features["action_surge"]["uses"] == 1
    long = play(short, "long_rest", rng)
    assert long["actors"]["pc"]["features"]["second_wind"]["uses"] == 2


def test_tactical_map_clips_hidden_tokens_areas_and_geometry_without_writing_state():
    seed = json.loads((Path(__file__).parents[1] / "app/dnd5e/slices/ruin_cellar_srd521.json").read_text())
    state = from_seed(seed)
    state["effects"]["spanning"] = {"kind": "grease", "cells": [[3, 4], [7, 9]], "owner": "pc",
                                    "targets": [], "expires_at_sec": 60, "save_dc": 13, "entered_on": {}}
    before = deepcopy(state)
    view = project_view(state)["tactical_map"]
    keys = {token["id"] for token in view["tokens"]}
    assert {"pc", "goblin_1"} <= keys
    assert not {"goblin_2", "bronze_key", "oil_flask_pc", "sealed_scroll", "vault_skeleton"} & keys
    assert view["areas"] == [{"kind": "grease", "cells": [[3, 4]], "remaining_sec": 60}]
    assert [7, 9] not in [cell["pos"] for cell in view["cells"]]
    assert not any(barrier["pos"] == [7, 9] for barrier in view["barriers"])
    vault = next(barrier for barrier in view["barriers"] if barrier.get("id") == "vault_door")
    assert (vault["pos"], vault["side"], vault["state"]) == ([5, 6], "n", "locked")
    assert state == before
