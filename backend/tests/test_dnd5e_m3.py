"""Persisted encounter, opening reaction, and class-resource invariants."""

import json

from dnd5e.compendium import DEFAULT_RULES
from dnd5e.kernel import new_state, resolve
from dnd5e.projection import project_view
from dnd5e.types import Command, DrawResult


class FixedDice:
    def __init__(self, *faces):
        self.faces = faces

    def draw(self, cursor, sides):
        face = self.faces[cursor]
        assert 1 <= face <= sides
        return DrawResult(face, cursor + 1)


def actor(x, **fields):
    return {"name": "测试角色", "team": "party", "pos": [x, 0], "hp": 20, "ac": 12, **fields}


def reload(state):
    return json.loads(json.dumps(state))


def command(state, rng, kind, **args):
    request_id = f"turn-{state['state_version'] + 1}"
    return resolve(state, Command(kind, "pc", args, request_id, state["state_version"]), DEFAULT_RULES, rng)


def test_hostile_opener_survives_reload_of_pending_without_spending_twice():
    state = new_state({
        "pc": actor(0, slots={"1": 2}, spells=["magic_missile"]),
        "foe_a": actor(1, team="hostile", slots={"1": 1}, spells=["shield"], hp=9),
        "foe_b": actor(2, team="hostile"),
    }, {"cells": [[x, 0] for x in range(4)]})
    state.update(player_id="pc", encounters={
        "scouts": {"label": "斥候", "default": True, "roster": list(state["actors"])},
    })
    rng = FixedDice(2, 2, 2, 5, 18)
    rejected = command(state, rng, "cast_spell", spell_id="magic_missile", target="missing")
    assert rejected.status == "rejected" and rejected.state == state

    pending = command(state, rng, "cast_spell", spell_id="magic_missile", target="foe_a")
    assert pending.status == "pending" and pending.state["rng_cursor"] == 0
    assert pending.state["actors"]["pc"]["slots"] == {"1": 1}
    restored = reload(pending.state)
    refused = command(restored, rng, "end_encounter")
    assert refused.reason == "pending_decision" and refused.state == restored

    response = Command("respond", "foe_a", {"pending_id": pending.pending.pending_id, "option_id": "pass"},
                       "foe-response", restored["state_version"])
    opened = resolve(restored, response, DEFAULT_RULES, rng)
    assert opened.ok and opened.state["rng_cursor"] == 5
    assert opened.state["encounter"]["order"] == ["pc", "foe_b"]
    assert opened.state["actors"]["foe_a"]["dead"]
    assert not opened.state["actors"]["pc"]["resources"]["action"]
    retry = resolve(reload(opened.state), response, DEFAULT_RULES, rng)
    assert retry.trace["duplicate"] and retry.state == opened.state and retry.events == opened.events


def test_clear_pause_and_new_encounter_keep_separate_initiative_and_close_adventure():
    state = new_state({
        "pc": actor(0, hp=19, zone="hall", weapons=["quarterstaff"], slots={"1": 2}, spells=["magic_missile"]),
        "scout": actor(1, team="hostile", hp=1),
    }, {"cells": [[x, 0] for x in range(6)]}, zones={
        "hall": {"bounds": [[0, 0], [1, 0]]}, "vault": {"bounds": [[2, 0], [5, 0]]},
    }, objects={"relic": {"name": "羊皮纸", "holder": "vault", "zone": "vault", "pos": [3, 0]}})
    state.update(player_id="pc", encounters={
        "scouts": {"label": "地窖斥候", "default": True, "roster": ["pc", "scout"]},
        "guardian": {"label": "祭坛守卫", "trigger_on_enter_zone": "vault",
                     "roster": ["pc", "guardian"],
                     "spawn_actors": {"guardian": actor(4, hp=5, team="hostile", zone="vault")}},
    }, victory={"id": "victory", "title": "完成", "text": "取得羊皮纸。", "scene": "密室",
                "relic_object_id": "relic", "require_encounter_cleared": "guardian"})
    rng = FixedDice(18, 6, 5, 18, 2, 2, 2)
    assert "guardian" not in state["actors"]
    first = command(state, rng, "attack", target="scout", weapon_id="quarterstaff")
    assert first.ok and first.state["mode"] == "exploration" and "encounter" not in first.state
    assert not any(event.kind == "initiative" for event in first.events)
    first_id = first.state["completed_encounters"][0]["encounter_id"]

    waited = command(first.state, rng, "wait", seconds=6)
    second = command(waited.state, rng, "move", to=[3, 0])
    current = second.state["encounter"]
    assert current["encounter_id"] != first_id and current["order"] == ["pc", "guardian"]
    assert second.state["actors"]["pc"]["pos"] == [2, 0]
    paused = command(second.state, rng, "exit_turn_based")
    resumed = command(reload(paused.state), rng, "enter_turn_based")
    assert resumed.state["encounter"] == current
    assert resumed.state["rng_cursor"] == second.state["rng_cursor"]
    assert resumed.state["actors"]["pc"]["resources"] == second.state["actors"]["pc"]["resources"]

    cleared = command(resumed.state, rng, "cast_spell", spell_id="magic_missile", target="guardian")
    view = project_view(cleared.state)
    assert view["encounter_id"] is None and view["encounter_status"] == "ended"
    assert view["initiative_order"] == [] and cleared.state["actors"]["pc"]["hp"] == 19
    assert [row["template_id"] for row in cleared.state["completed_encounters"]] == ["scouts", "guardian"]
    won = command(cleared.state, rng, "interact_object", action="take", target="relic")
    assert won.state["ending"]["id"] == "victory" and won.state["objects"]["relic"]["holder"] == "pc"
    assert sum(event.kind == "adventure_completed" for event in won.events) == 1
    assert command(won.state, rng, "wait", seconds=6).reason == "adventure_finished"


def test_arcane_recovery_only_restores_expended_slots_and_recharges_on_long_rest():
    state = new_state({"pc": actor(0, level=3, slots={"1": 0, "2": 1}, max_slots={"1": 4, "2": 2},
                                  features={"arcane_recovery": {"uses": 1, "max_uses": 1,
                                            "name": "奥术回想", "recharge": "long_rest",
                                            "max_slot_level_sum": 2}})}, {"cells": [[0, 0]]})
    rng = FixedDice()
    invalid = command(state, rng, "short_rest", hit_dice=0, recover_slots=[2, 1])
    assert invalid.reason == "invalid_arcane_recovery" and invalid.state == state
    rested = command(state, rng, "short_rest", hit_dice=0, recover_slots=[1, 1])
    assert rested.ok and rested.state["actors"]["pc"]["slots"] == {"1": 2, "2": 1}
    used = command(rested.state, rng, "short_rest", hit_dice=0, recover_slots=[2])
    assert used.reason == "arcane_recovery_unavailable" and used.state == rested.state
    long_rest = command(rested.state, rng, "long_rest")
    assert long_rest.ok and long_rest.state["actors"]["pc"]["features"]["arcane_recovery"]["uses"] == 1
