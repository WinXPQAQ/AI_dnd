"""Rules invariants for the isolated D&D 5e reducer."""
import json

from dnd5e.compendium import DEFAULT_RULES
from dnd5e.dice import SeededRng
from dnd5e.grid import TacticalGrid, distance_ft
from dnd5e.kernel import new_state, resolve
from dnd5e.types import Command, DrawResult


class Rolls:
    def __init__(self, *values):
        self.values = values

    def draw(self, cursor, sides):
        return DrawResult(self.values[cursor], cursor + 1)


def submit(state, kind, actor, rng, request_id=None, **args):
    command = Command(kind, actor, args, request_id, state["state_version"])
    result = resolve(state, command, DEFAULT_RULES, rng)
    assert result.ok, result.reason
    return result


def sheet(name, team, pos, **extra):
    return {"name": name, "team": team, "pos": pos, "hp": 22, "ac": 12, "creature_type": "humanoid", **extra}


def test_reaction_reloads_original_roll_and_commits_damage_concentration_once(tmp_path):
    grid = {"cells": [[x, 0] for x in range(4)]}
    start = new_state({
        "pc": sheet("法师", "party", [1, 0], slots={"1": 2}, spells=["shield"], concentration="bless", death_saves=True),
        "foe": sheet("敌人", "hostile", [0, 0], attacks=[
            {"id": "sword", "attack_bonus": 3, "reach_ft": 5, "damage": "1d6+3", "damage_type": "slashing"}
        ]),
    }, grid)
    start["effects"]["bless"] = {
        "owner": "pc", "kind": "bless", "targets": ["foe"], "concentration": True, "expires_at_sec": 60,
    }
    rng = Rolls(3, 18, 10, 1, 5, 2)
    state = submit(start, "enter_turn_based", "pc", rng).state
    opportunity = submit(state, "move", "pc", rng, "move", to=[2, 0])
    assert opportunity.status == "pending" and opportunity.state["actors"]["pc"]["pos"] == [1, 0]
    attack = submit(opportunity.state, "respond", "foe", rng, "opportunity",
                    pending_id=opportunity.pending.pending_id, option_id="opportunity_attack")
    assert attack.status == "pending"
    assert attack.pending.frozen_rolls["attack"][0]["rolls"] == [10]
    assert attack.state["rng_cursor"] == 4
    save = tmp_path / "pending.json"
    save.write_text(json.dumps(attack.state), encoding="utf-8")
    restored = json.loads(save.read_text(encoding="utf-8"))
    refused = resolve(restored, Command("end_turn", "pc"), DEFAULT_RULES, rng)
    assert refused.status == "rejected" and refused.state == restored

    shield = Command("respond", "pc", {"pending_id": attack.pending.pending_id, "option_id": "shield"},
                     "shield", restored["state_version"])
    shielded = resolve(restored, shield, DEFAULT_RULES, rng)
    assert shielded.status == "committed"
    assert shielded.state["actors"]["pc"]["hp"] == 22
    assert shielded.state["actors"]["pc"]["slots"] == {"1": 1}
    assert shielded.state["actors"]["pc"]["pos"] == [2, 0]
    assert shielded.state["rng_cursor"] == 4
    duplicate = resolve(json.loads(json.dumps(shielded.state)), shield, DEFAULT_RULES, rng)
    assert duplicate.trace["duplicate"] and duplicate.state == shielded.state and duplicate.events == shielded.events

    hurt = submit(restored, "respond", "pc", rng, "pass", pending_id=attack.pending.pending_id, option_id="pass")
    assert hurt.state["actors"]["pc"]["hp"] == 14
    assert "concentration" not in hurt.state["actors"]["pc"] and not hurt.state["effects"]
    checks = [event for event in hurt.events if event.kind == "concentration_save"]
    assert len(checks) == 1 and checks[0].payload["dc"] == 10 and not checks[0].payload["success"]
    assert restored == attack.state
    ending = submit(shielded.state, "end_turn", "pc", rng).state
    assert ending["clock_sec"] == 0 and not ending["actors"]["pc"]["resources"]["reaction"]
    ending = submit(ending, "end_turn", "foe", rng).state
    assert ending["clock_sec"] == 6 and ending["actors"]["pc"]["resources"]["reaction"]
    assert all(effect["kind"] != "shield" for effect in ending["effects"].values())
    stale = resolve(ending, Command("end_turn", "pc", state_version=0), DEFAULT_RULES, rng)
    assert stale.status == "rejected" and stale.reason == "stale_snapshot" and stale.state == ending


def test_grid_and_slot_per_turn_guards_reject_without_spending_dice_or_resources():
    cells = [[x, 0] for x in range(8)]
    grid = TacticalGrid({"cells": cells, "walls": [[[3, 0], [4, 0]]], "difficult": [[1, 0]]})
    assert distance_ft([0, 0], [6, 0]) == 30 and distance_ft([0, 0], [7, 0]) == 35
    assert grid.step_cost_ft([0, 0], [1, 0]) == 10
    assert grid.cover_bonus([2, 0], [5, 0]) is None and grid.path([2, 0], [5, 0]) is None

    rng = Rolls(3, 18, 1, 1, 1)
    early = new_state({
        "pc": sheet("牧师", "party", [1, 0], slots={"1": 3, "2": 1},
                    spells=["magic_missile", "healing_word", "shield", "misty_step"]),
        "foe": sheet("敌人", "hostile", [0, 0]),
    }, {"cells": cells})
    state = submit(early, "enter_turn_based", "pc", rng).state
    state = submit(state, "cast_spell", "pc", rng, spell_id="magic_missile", target="foe").state
    refused = resolve(state, Command("cast_spell", "pc", {"spell_id": "healing_word", "target": "pc"}),
                      DEFAULT_RULES, rng)
    assert refused.reason == "spell_unavailable" and refused.state == state
    outside = submit(state, "exit_turn_based", "pc", rng).state
    back = submit(outside, "enter_turn_based", "pc", rng).state
    assert back["actors"]["pc"] == state["actors"]["pc"] and back["turn_id"] == state["turn_id"]
    assert back["rng_cursor"] == state["rng_cursor"] and back["clock_sec"] == state["clock_sec"]

    combat = submit(early, "enter_turn_based", "pc", rng).state
    teleported = submit(combat, "cast_spell", "pc", rng, spell_id="misty_step", pos=[5, 0])
    assert teleported.pending is None and teleported.state["actors"]["pc"]["pos"] == [5, 0]


def test_area_damage_reuses_one_roll_and_applies_resistance_and_immunity():
    state = new_state({
        "pc": sheet("法师", "party", [0, 0], spells=["fireball"], slots={"3": 1}, level=5),
        "resistant": sheet("抵抗目标", "hostile", [6, 0], resistances=["fire"]),
        "immune": sheet("免疫目标", "hostile", [7, 0], immunities=["fire"]),
    }, {"cells": [[x, 0] for x in range(9)]})
    rng = Rolls(*([4] * 8), 20, 1)
    fireball = submit(state, "cast_spell", "pc", rng, spell_id="fireball", pos=[6, 0])
    assert fireball.state["actors"]["resistant"]["hp"] == 14
    assert fireball.state["actors"]["immune"]["hp"] == 22
    assert fireball.state["rng_cursor"] == 10
    damage = [event for event in fireball.events if event.kind == "damage"]
    assert [event.payload["amount"] for event in damage] == [8, 0]
    assert damage[0].rolls == damage[1].rolls
    seed = SeededRng(b"fixture-only")
    assert seed.draw(7, 20) == SeededRng(b"fixture-only").draw(7, 20)
