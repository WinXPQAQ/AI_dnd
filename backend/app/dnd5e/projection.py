"""Whitelisted player DTOs for the D&D HUD and transcript."""

from __future__ import annotations

from .compendium import DEFAULT_RULES
from .grid import TacticalGrid, distance_ft
from .kernel import (
    ABILITIES, ability_modifier, actor_visible, conditions_for, effective_speed,
    exhaustion_level, proficiency_bonus,
)

_CONDITIONS_ZH = {
    "blinded": "目盲", "charmed": "魅惑", "deafened": "耳聋", "exhaustion": "力竭",
    "frightened": "恐慌", "grappled": "受擒", "incapacitated": "失能", "invisible": "隐形",
    "paralyzed": "麻痹", "petrified": "石化", "poisoned": "中毒", "prone": "倒地",
    "restrained": "束缚", "stunned": "震慑", "unconscious": "昏迷", "dead": "死亡",
}

_ROLL_LABELS = {
    "initiative": "先攻", "attack_hit": "攻击", "attack_missed": "攻击",
    "saving_throw": "豁免", "concentration_save": "专注豁免", "ability_check": "属性检定",
    "damage": "伤害", "healed": "治疗", "death_save": "死亡豁免", "short_rest_healing": "生命骰",
    "hand_check_failed": "法师之手检定", "hand_open": "法师之手检定", "hand_lift": "法师之手检定",
    "hand_pull": "法师之手检定",
}


def _distance(origin, target):
    if origin is None or target is None:
        return {"distance_ft": None}
    distance = distance_ft(origin, target)
    return {"distance_ft": distance, "distance_band": "melee" if distance <= 5 else "near" if distance <= 30 else "far"}


def project_pending(state, player_id):
    pending = state.get("pending")
    if pending is None or pending["responder_id"] != player_id:
        return None
    return {
        "pending_id": pending["pending_id"], "kind": pending["kind"], "responder_id": player_id,
        "prompt": pending["prompt"],
        "options": [{key: opt[key] for key in ("option_id", "label", "command_kind")} for opt in pending["options"]],
    }


def project_view(state, player_id=None, rules=DEFAULT_RULES):
    """Build Dnd5eView for the authenticated player; retain no references to the save."""
    player_id = player_id or state.get("player_id", "pc")
    actor = state["actors"][player_id]
    clock = state["clock_sec"]
    grid = TacticalGrid(state["grid"], objects=state.get("objects"))
    encounter = state.get("encounter") if state["mode"] == "turn_based" else None
    modifiers = proficiency_bonus(actor)
    spell_attack = ability_modifier(actor, actor["spell_ability"]) + modifiers if actor.get("spell_ability") else None
    sheet = {
        "id": player_id, "name": actor.get("name", player_id), "level": actor.get("level", 1),
        "hp": actor["hp"], "max_hp": actor["max_hp"], "temp_hp": actor.get("temp_hp", 0),
        "ac": actor["ac"] + (5 if any(
            effect["kind"] == "shield" and player_id in effect["targets"] for effect in state["effects"].values()
        ) else 0),
        "spell_save_dc": 8 + spell_attack if spell_attack is not None else None,
        "spell_attack_bonus": spell_attack, "proficiency_bonus": modifiers,
        "abilities": {ability: actor.get("abilities", {}).get(ability, 10) for ability in sorted(ABILITIES)},
    }
    if actor.get("class_name"):
        sheet["class_name"] = actor["class_name"]
    known_spells = [
        rules.spells[spell_id]
        for spell_id in actor.get("spells", ())
        if spell_id in rules.spells and (rules.spells[spell_id].executable or spell_id in ("mage_hand", "minor_illusion"))
    ]
    sheet["cantrips"] = [spell.zh for spell in known_spells if spell.level == 0]
    sheet["prepared"] = [spell.zh for spell in known_spells if spell.level > 0]
    weapons = [{"id": key, "name": rules.weapons[key].get("name", key),
                **({"damage_dice": rules.weapons[key]["damage"]} if "damage" in rules.weapons[key] else {}),
                "damage_type": rules.weapons[key]["damage_type"]}
               for key in actor.get("weapons", ()) if key in rules.weapons]
    weapons.extend({"id": attack["id"], "name": attack.get("name", attack["id"]),
                    **({"damage_dice": attack["damage"]} if "damage" in attack else {}),
                    "damage_type": attack["damage_type"]} for attack in actor.get("attacks", ())
                   if not attack["id"].endswith(":ranged"))
    sheet["weapons"] = weapons
    initiative = []
    if encounter:
        active = encounter["order"][encounter["index"]]
        for other in encounter["order"]:
            if not actor_visible(state, grid, player_id, other):
                continue
            row = state["actors"][other]
            initiative.append({
                "id": other, "name": row.get("name", other), "faction": row.get("faction") or row.get("team") or "neutral",
                "initiative": encounter["scores"][other], "active": other == active, "hp": row["hp"],
                "max_hp": row["max_hp"], "conditions": sorted(conditions_for(state, other)),
                **_distance(actor.get("pos"), row.get("pos")),
            })

    summons = []
    for summon_id, summon in state["summons"].items():
        if summon["owner"] != player_id:
            continue
        zone = state["zones"].get(summon.get("zone"), {})
        held = next((obj.get("name", key) for key, obj in state["objects"].items() if obj.get("holder") == summon_id), None)
        summons.append({
            "id": summon_id, "name": summon.get("name") or ("法师之手" if summon["kind"] == "mage_hand" else "召唤物"),
            **({"zone_name": zone["name"]} if "name" in zone else {}),
            **_distance(actor.get("pos"), summon.get("pos")),
            "remaining_rounds": (max(0, summon["expires_at_sec"] - clock) + 5) // 6,
            "holding": held,
        })
    concentration = None
    effect = state["effects"].get(actor.get("concentration"))
    if effect is not None:
        spell = rules.spells.get(effect["kind"])
        concentration = {
            "spell_id": effect["kind"], "spell_name": spell.zh if spell else effect["kind"],
            "remaining_sec": max(0, effect["expires_at_sec"] - clock) if "expires_at_sec" in effect else None,
        }
    resources = actor["resources"]
    speed = effective_speed(state, player_id)
    available = not conditions_for(state, player_id) & {
        "incapacitated", "paralyzed", "petrified", "stunned", "unconscious", "dead",
    }
    max_slots = actor.get("max_slots", actor["slots"])
    conditions = [
        {"id": cond, "name": _CONDITIONS_ZH.get(cond, cond)}
        for cond in sorted(conditions_for(state, player_id) - {"exhaustion"})
    ]
    if level := exhaustion_level(actor):
        conditions.append({"id": "exhaustion", "name": f"力竭 {level}"})
    return {
        "ruleset_id": state["ruleset_id"], "variant_id": state["variant_id"], "clock_sec": clock,
        "mode": state["mode"], "round": encounter["round"] if encounter else None, "actor": sheet,
        "economy": {
            "action": available and resources["action"], "bonus_action": available and resources["bonus"],
            "reaction": available and resources["reaction"],
            "movement_remaining_ft": resources["movement_ft"] if speed > 0 else 0, "movement_max_ft": speed,
            "leveled_slot_used_this_turn": actor.get("slot_turn") == state["turn_id"],
        },
        "spell_slots": {
            str(rank): {"current": actor["slots"].get(str(rank), 0), "max": max_slots.get(str(rank), 0)}
            for rank in sorted(set(max_slots) | set(actor["slots"]), key=int)
        },
        "concentration": concentration, "conditions": conditions, "summons": summons,
        "initiative_order": initiative, "pending": project_pending(state, player_id),
    }


def project_rolls(events, player_id=None):
    """Return only public die faces and finalized outcomes. Omit all RNG cursors."""
    records = []
    for event in events:
        if not event.public or not event.rolls or event.kind == "attack_roll":
            continue
        for index, roll in enumerate(event.rolls):
            record = {
                "label": _ROLL_LABELS.get(event.kind, "掷骰") if index == 0 else "附加骰",
                "formula": roll.formula, "rolls": list(roll.rolls), "kept": list(roll.kept),
                "modifier": roll.modifier, "total": roll.total, "mode": roll.mode,
            }
            if index == 0:
                if event.kind == "attack_hit":
                    record["outcome"] = "crit" if event.payload.get("critical") else "hit"
                elif event.kind == "attack_missed":
                    record["outcome"] = "fumble" if roll.kept == (1,) else "miss"
                elif isinstance(event.payload.get("success"), bool):
                    record["outcome"] = "success" if event.payload["success"] else "failure"
                if type(event.payload.get("dc")) is int and (player_id is None or event.actor_id == player_id):
                    record["target_dc"] = event.payload["dc"]
                if type(event.payload.get("target_ac")) is int and player_id is not None and event.target_id == player_id:
                    record["target_ac"] = event.payload["target_ac"]
            records.append(record)
    return records
