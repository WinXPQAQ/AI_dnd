"""High-value M2 invariants with real reducer, authored clock, and safe DTOs."""
import json

from dnd5e.compendium import DEFAULT_RULES
from dnd5e.kernel import new_state, resolve
from dnd5e.projection import project_rolls, project_view
from dnd5e.types import Command, DrawResult


class Tape:
    def __init__(self, *values):
        self.values = values

    def draw(self, cursor, sides):
        assert 1 <= self.values[cursor] <= sides
        return DrawResult(self.values[cursor], cursor + 1)


def command(state, actor, kind, request, rng, **args):
    return resolve(state, Command(kind, actor, args, request, state["state_version"]), DEFAULT_RULES, rng)


def test_goblin_commit_pauses_and_restores_shield_without_leaking_pending_or_rerolling():
    cells = [[x, y] for x in range(5) for y in range(2)]
    state = new_state({
        "pc": {"name": "法师", "team": "party", "pos": [1, 0], "ac": 12, "hp": 20,
               "slots": {"1": 2}, "spells": ["shield"], "spell_ability": "int", "concentration": "bless"},
        "goblin": {"name": "哥布林", "team": "hostile", "ai": "goblin", "pos": [0, 0], "ac": 15, "hp": 10,
                   "traits": ["nimble_escape"], "attacks": [
                       {"id": "scimitar", "reach_ft": 5, "attack_bonus": 4, "damage": "1d6+2",
                        "damage_type": "slashing"},
                   ]},
    }, {"cells": cells})
    state.update(player_id="pc", auto_monsters=True, rng_seed="never-project")
    state["effects"]["bless"] = {
        "kind": "bless", "owner": "pc", "targets": [], "expires_at_sec": 60, "concentration": True,
    }
    rng = Tape(2, 18, 10, 5, 3)
    opened = command(state, "pc", "enter_turn_based", "open", rng)
    stalled = command(opened.state, "pc", "end_turn", "end", rng)
    assert stalled.status == "pending" and stalled.pending.responder_id == "pc"
    assert stalled.state["rng_cursor"] == 3 and not project_rolls(stalled.events)
    view = project_view(stalled.state)
    assert view["pending"]["options"][0]["option_id"] == "shield"
    assert set(view["pending"]) == {"pending_id", "kind", "responder_id", "prompt", "options"}
    assert set(view["pending"]["options"][0]) == {"option_id", "label", "command_kind"}
    assert all(key not in json.dumps(view) for key in ("rng_seed", "cursor", "continuation", "frozen_rolls", "receipts"))
    restored = json.loads(json.dumps(stalled.state))
    args = {"pending_id": stalled.pending.pending_id, "option_id": "shield"}
    reply = Command("respond", "pc", args, "shield", restored["state_version"])
    shielded = resolve(restored, reply, DEFAULT_RULES, rng)
    assert shielded.status == "committed" and shielded.state["rng_cursor"] == 3
    assert shielded.state["actors"]["pc"]["hp"] == 20 and shielded.state["actors"]["pc"]["slots"] == {"1": 1}
    assert shielded.state["actors"]["goblin"]["pos"] != [0, 0]
    assert shielded.state["encounter"]["order"][shielded.state["encounter"]["index"]] == "pc"
    assert any(e.kind == "maneuver" and e.actor_id == "goblin" for e in shielded.events)
    rolls = project_rolls(shielded.events)
    assert rolls[0]["outcome"] == "miss" and rolls[0]["rolls"] == [10]
    replay = resolve(shielded.state, reply, DEFAULT_RULES, rng)
    assert replay.trace["duplicate"] and replay.state == shielded.state and replay.events == shielded.events

    hit = command(restored, "pc", "respond", "pass", rng, pending_id=stalled.pending.pending_id, option_id="pass")
    assert hit.status == "committed" and hit.state["actors"]["pc"]["hp"] == 13
    assert "concentration" not in hit.state["actors"]["pc"]
    assert [event.kind for event in hit.events].count("concentration_save") == 1


def test_oil_is_separate_from_grease_and_restores_only_rest_specific_resources():
    state = new_state({
        "pc": {"name": "法师", "team": "party", "pos": [0, 0], "ac": 12, "hp": 18,
               "slots": {"1": 0}, "max_slots": {"1": 2}, "spells": ["fire_bolt"], "spell_ability": "int",
               "hit_die": 6, "hit_dice": 2, "max_hit_dice": 3, "abilities": {"con": 12}, "exhaustion": 1},
    }, {"cells": [[x, 0] for x in range(4)]}, objects={
        "oil_flask": {"equipment_id": "oil_flask", "holder": "pc", "name": "灯油瓶"},
    })
    state["effects"]["grease"] = {"kind": "grease", "pos": [1, 0], "owner": "pc", "targets": [], "expires_at_sec": 60}
    rng = Tape(4)
    unlit = command(state, "pc", "cast_spell", "fake-fire", rng, spell_id="fire_bolt", pos=[1, 0])
    assert unlit.status == "rejected" and unlit.state == state
    poured = command(state, "pc", "use_oil", "pour", rng, action="pour", item_id="oil_flask", pos=[1, 0])
    assert poured.ok and poured.state["objects"]["oil_flask"]["spent"]
    burnt = command(poured.state, "pc", "cast_spell", "ignite", rng, spell_id="fire_bolt", pos=[1, 0])
    assert burnt.ok and burnt.state["effects"]["grease"] == state["effects"]["grease"]
    crossed = command(burnt.state, "pc", "move", "forward", rng, to=[1, 0])
    assert crossed.ok and crossed.state["actors"]["pc"]["hp"] == 13
    rash_rest = command(crossed.state, "pc", "short_rest", "unsafe", rng, hit_dice=1)
    assert rash_rest.status == "rejected" and rash_rest.state == crossed.state
    retreat = command(crossed.state, "pc", "move", "back", rng, to=[0, 0])
    short = command(retreat.state, "pc", "short_rest", "short", rng, hit_dice=1)
    assert short.ok and short.state["actors"]["pc"]["hp"] == 18
    assert short.state["actors"]["pc"]["hit_dice"] == 1 and short.state["actors"]["pc"]["slots"] == {"1": 0}
    assert short.state["clock_sec"] - retreat.state["clock_sec"] == 3600
    long = command(short.state, "pc", "long_rest", "long", rng)
    assert long.ok and long.state["clock_sec"] - short.state["clock_sec"] == 8 * 3600
    assert long.state["actors"]["pc"]["hit_dice"] == 3
    assert long.state["actors"]["pc"]["slots"] == {"1": 2}
    assert long.state["actors"]["pc"]["exhaustion"] == 0 and long.state["rng_cursor"] == 1
    again = command(long.state, "pc", "long_rest", "too-soon", rng)
    assert again.status == "rejected" and again.state == long.state
