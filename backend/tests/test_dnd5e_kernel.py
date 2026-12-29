"""Rules invariants for the isolated D&D 5e reducer."""
import json

from dnd5e.compendium import DEFAULT_RULES
from dnd5e.dice import SeededRng
from dnd5e.grid import TacticalGrid, distance_ft
from dnd5e.kernel import finalize_narrative_spell, new_state, resolve
from dnd5e.projection import build_public_turn_facts, project_rolls, project_view
from dnd5e.types import AuthoritativeEvent, Command, DrawResult, Resolution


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


def test_host_ruling_survives_reload_and_cannot_leave_stale_concentration():
    start = new_state({
        "pc": sheet("法师", "party", [0, 0], slots={"2": 2}, spells=["suggestion"]),
        "foe": sheet("守卫", "hostile", [1, 0]),
    }, {"cells": [[0, 0], [1, 0]]})
    start["auto_monsters"] = True
    for die, accepted in ((1, True), (20, False), (None, False)):
        state = json.loads(json.dumps(start))
        if die is None:
            state["actors"]["foe"]["condition_immunities"] = ["charmed"]
        rng = Rolls(die) if die is not None else Rolls()
        first = submit(state, "cast_narrative_spell", "pc", rng, spell_id="suggestion",
                       target="foe", player_intent="你先到一旁歇息。")
        assert first.pending.kind == "awaiting_ruling"
        loaded = json.loads(json.dumps(first.state))
        assert project_view(loaded)["pending"] is None
        payload = {"ruling": "accept", "bound_tag": {"kind": "social_stance", "label": "守卫听进了你的提议"}}
        fake = Command("respond", "pc", {"pending_id": first.pending.pending_id, "option_id": "accept"})
        assert resolve(loaded, fake, DEFAULT_RULES, rng).state == loaded
        assert not finalize_narrative_spell(loaded, "wrong", payload, DEFAULT_RULES, rng).ok
        final = finalize_narrative_spell(loaded, first.pending.pending_id, payload, DEFAULT_RULES, rng)
        assert final.ok, final.reason
        assert final.state["actors"]["pc"]["slots"]["2"] == 1
        assert bool(project_view(final.state).get("scene_tags")) is accepted
        assert bool(final.state["actors"]["pc"].get("concentration")) is accepted
        assert not finalize_narrative_spell(final.state, first.pending.pending_id, payload, DEFAULT_RULES, rng).ok
        if accepted:
            stopped = submit(final.state, "end_concentration", "pc", rng)
            assert stopped.state["scene_tags"] == []


def test_attack_card_explains_fixed_damage_and_resistance():
    start = new_state({
        "pc": sheet("战士", "party", [0, 0], abilities={"str": 16}, weapons=["longsword"]),
        "foe": sheet("守卫", "hostile", [1, 0], resistances=["slashing"]),
    }, {"cells": [[0, 0], [1, 0]]})
    rng = Rolls(3, 18, 15, 5)
    state = submit(start, "enter_turn_based", "pc", rng).state
    hit = submit(state, "attack", "pc", rng, weapon_id="longsword", target="foe")
    damage, = (event for event in hit.events if event.kind == "damage")
    card = project_rolls(hit.events)[-1]
    assert card["kept"] == [5] and card["modifier"] == 3 and card["total"] == 8
    assert "抗性减半→实伤 4" in card["label"] and damage.payload["amount"] == 4
    combat = hit.state
    combat["auto_monsters"] = True
    exit_attempt = resolve(combat, Command("exit_turn_based", "pc"), DEFAULT_RULES, rng)
    assert exit_attempt.reason == "visible_hostile_nearby" and exit_attempt.state == combat


def test_public_facts_require_both_event_checks_and_ignore_private_fields():
    state = new_state({
        "pc": sheet("旅人", "party", [0, 0]),
        "foe": sheet("岗哨", "hostile", [1, 0]),
    }, {"cells": [[0, 0], [1, 0]]})
    events = (
        AuthoritativeEvent("private_positive", public=False, payload={"event_id": 1}),
        AuthoritativeEvent("public_negative", public=True, payload={"event_id": -1}),
        AuthoritativeEvent("missing_id", public=True),
        AuthoritativeEvent("damage", "pc", "foe", True, "密门后有首领 (2,4)", {
            "event_id": 2, "target_ac": 99, "hp_after": 13, "amount": 9, "pos": [2, 4],
        }),
    )
    result = Resolution("committed", state, events)
    facts = build_public_turn_facts(state, result, DEFAULT_RULES)
    assert [event["event_id"] for event in facts["events"]] == [2]
    assert facts["events"][0]["amount"] == 9
    blob = json.dumps(facts, ensure_ascii=False)
    assert all(secret not in blob for secret in ("target_ac", "hp_after", "密门", "(2,4)"))
