"""Deterministic D&D 5e encounter rules with JSON-only continuation frames.

State shape and command examples are in m1-kernel.md. Authorization of a real
player's intent and audience filtering are handled by the host before/after
this reducer. Only this reducer can commit its rules and resource changes.
"""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from importlib import import_module
import json
from math import ceil
import re

from . import encounter
from .compendium import (
    CLASSES, DEFAULT_RULES, EXTRA_ATTACK_CLASSES, LEVEL_FIVE_SPELLS, LEVEL_FOUR_FEATS, LEVEL_FOUR_POOL_GAINS, LEVEL_FOUR_SPELLS,
    M24_LEVEL_FIVE_SPELLS, M25_LEVEL_FIVE_SPELLS, M26_LEVEL_FIVE_SPELLS, MONK_WEAPONS, PRIMARY_ABILITIES, SHIELD_TRAINED_CLASSES, SORCERER_SPELLS,
    TWO_HANDED_WEAPONS, WILD_SHAPE_FORMS, full_caster_slots, HEAVY_WEAPONS, LIGHT_WEAPONS,
    M27_MAGIC_WEAPONS, MASTERY_DEFAULTS, MASTERY_LEVEL_FOUR, SIMPLE_WEAPONS, WEAPON_MASTERY, WEAPON_NAMES,
)
from .dice import Roller, SeededRng
from .grid import COMPASS_DIRECTIONS, TacticalGrid, distance_ft, position
from .types import AuthoritativeEvent, Command, DiceRng, PendingOption, PendingWindow, Resolution, RngRoll

ABILITIES = {"str", "dex", "con", "int", "wis", "cha"}
CONDITIONS = {
    "blinded", "charmed", "deafened", "exhaustion", "frightened", "grappled",
    "incapacitated", "invisible", "paralyzed", "petrified", "poisoned",
    "prone", "restrained", "stunned", "unconscious",
}
_NO_ACTION = {"incapacitated", "paralyzed", "petrified", "stunned", "unconscious", "dead"}
_NO_MOVEMENT = _NO_ACTION - {"incapacitated", "stunned"} | {"grappled", "restrained"}
_FAILED_PHYSICAL_SAVES = {"paralyzed", "petrified", "stunned", "unconscious"}
_LESSER_RESTORATION_CONDITIONS = {"blinded", "deafened", "paralyzed", "poisoned"}
_RESTORED_CONDITION_NAMES = {"blinded": "目盲", "deafened": "耳聋", "paralyzed": "麻痹", "poisoned": "中毒"}
_LIGHT_ATTACK_SOURCES = ("light", "nick")
_MASTERY_EFFECTS = {"weapon_sap", "weapon_vex", "weapon_slow"}
_M27_ATTACK_FACTS = ("weapon_id", "weapon_instance_id", "weapon_name", "mastery", "attack_id",
                     "parent_attack_id", "action_source", "strike_index", "cleave", "nick", "light_offhand")
SPIRITUAL_WEAPON_MOVE_FT = 20
_SIZE_RANK = {size: rank for rank, size in enumerate(("tiny", "small", "medium", "large", "huge", "gargantuan"))}
_MONK_BONUS_FEATURES = ("martial_arts", "flurry_of_blows", "patient_defense", "step_of_the_wind")
_SORCERER_FEATURES = ("innate_sorcery", "create_spell_slot", "convert_spell_slot")
_DRUID_FEATURES = ("wild_shape", "end_wild_shape", "lands_aid")
_DRUID_ATTACK_SPELLS = {"starry_wisp": "radiant", "ray_of_frost": "cold"}
_DRUID_AREA_SPELLS = ("thunderwave", "moonbeam")
_HEIGHTENABLE_SPELLS = frozenset({
    "burning_hands", "entangle", "faerie_fire", "fireball", "grease", "hold_person", "sacred_flame",
    "shatter", "vicious_mockery", "web", "lightning_bolt",
})
_M25_SPELLS = frozenset({"hypnotic_pattern", "haste", "revivify"})
_M26_AREAS = {"silence", "spike_growth"}
_M26_SPELLS = _M26_AREAS | {"lightning_bolt", "aid"}
_HASTE_MANEUVERS = {"dash", "disengage", "hide"}
_HASTE_UTILIZE = {"open", "close", "pull", "light", "extinguish", "equip", "unequip"}
METAMAGIC_COST = 2
SORCERY_SLOT_COST = {1: 2, 2: 3, 3: 5}
_PHYSICAL_DAMAGE = {"bludgeoning", "piercing", "slashing"}
_COMPANION_SETTLED_FIELDS = {
    "stabilize_check": ("dc", "success"),
    "death_save": ("success", "stable", "dead"),
    "attack_hit": ("help", "pack_tactics"),
    "attack_missed": ("help", "pack_tactics"),
    "healed": ("amount",),
    "condition_removed": ("condition",),
}
_CHECK_ROLLS = {
    "ability_check", "initiative", "lockpick_check", "search_check", "disarm_trap", "hide_check", "escape_grapple",
    "escape_entangle", "web_escape", "stabilize_check", "illusion_studied",
}
_DAMAGE_NAMES = {
    "acid": "酸蚀", "bludgeoning": "钝击", "cold": "寒冷", "fire": "火焰", "force": "力场",
    "lightning": "闪电", "necrotic": "黯蚀", "piercing": "穿刺", "poison": "毒素", "psychic": "心灵",
    "radiant": "光耀", "slashing": "挥砍", "thunder": "雷鸣",
}


class IllegalCommand(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise IllegalCommand(reason)


def _new_resources(speed):
    return {"action": True, "bonus": True, "reaction": True, "movement_ft": speed}


def _resource_key(resources, resource, *, magic=False):
    if resource == "action" and not magic and resources.get("extra_action"):
        return "extra_action"
    return resource


def lighting_enabled(state):
    return (state["grid"].get("lighting") or {}).get("enabled") is True


def private_visibility(state):
    return (lighting_enabled(state) or encounter.companion(state) is not None or m26_enabled(state) or m27_enabled(state)
            or m23_enabled(state) and state["actors"].get(state.get("player_id"), {}).get("level", 1) >= 5)


def _light_sources(state):
    for obj in state["objects"].values():
        if obj.get("kind") == "brazier" and obj.get("lit") and obj.get("pos") is not None:
            bright = obj["bright_ft"]
            yield position(obj["pos"]), bright, bright + obj["dim_extra_ft"], False
    for effect in state["effects"].values():
        if effect.get("expires_at_sec", state["clock_sec"] + 1) <= state["clock_sec"]:
            continue
        if effect["kind"] in ("faerie_fire", "starry_wisp"):
            for target in effect["targets"]:
                if (cell := state["actors"][target].get("pos")) is not None:
                    yield position(cell), 0, 10, False
        elif effect["kind"] == "moonbeam":
            yield position(effect["pos"]), 0, 5, True


def tactical_grid(state, *, observer=None):
    grid = TacticalGrid(state["grid"], objects=state["objects"])
    for effect in state["effects"].values():
        kind = effect["kind"]
        if kind in ("grease", "web", "entangle") and state["clock_sec"] < effect["expires_at_sec"]:
            cells = set(map(position, effect.get("cells", ())))
            grid.difficult.update(cells)
            if kind == "web":
                grid.lightly_obscured.update(cells)
        elif kind == "fog_cloud" and state["clock_sec"] < effect["expires_at_sec"]:
            grid.fog_cloud_cells.update(map(position, effect["cells"]))
    if m26_enabled(state):
        grid.silence_cells = {cell for effect in active_area_effects(state, "silence")
                              for cell in map(position, effect["cells"])}
        for effect in active_area_effects(state, "spike_growth"):
            if observer is None or observer in effect["recognized_by"]:
                grid.difficult.update(map(position, effect["cells"]))
    grid.obscured.update(grid.fog_cloud_cells)
    if grid.lighting_enabled:
        grid.configure_lighting(state["grid"]["lighting"], state["zones"], lambda: _light_sources(state))
    return grid


def fog_cloud_anchor_ok(grid, origin, cell, range_ft):
    return origin is not None and distance_ft(origin, cell) <= range_ft and grid.has_clear_path(origin, cell)


def grease_footprint(grid, origin, anchor, range_ft):
    vertex = tuple(2 * coordinate + 1 for coordinate in anchor)
    rays = tuple(b - 2 * a for a, b in zip(origin, vertex))
    require(5 * max(map(abs, rays)) <= 2 * range_ft, "out_of_range")
    require(anchor in grid.cells, "invalid_grease_anchor")
    # Trace to the vertex itself. Stop before making either of the
    # crossings that coincides with the target corner.
    direction = tuple(1 if delta > 0 else -1 for delta in rays)
    crossed = [0, 0]
    near = origin
    blocked = grid.total_cover
    while True:
        times = [Fraction(2 * count + 1, abs(delta)) for count, delta in zip(crossed, rays)]
        first = min(times)
        if first >= 1:
            break
        step = [time == first for time in times]
        cell = tuple(p + d * cross for p, d, cross in zip(near, direction, step))
        require(cell not in blocked and grid._cross(near, cell, blocked), "total_cover")
        near = cell
        crossed = [count + cross for count, cross in zip(crossed, step)]
    cells = [(anchor[0] + dx, anchor[1] + dy) for dx in (0, 1) for dy in (0, 1)]
    covered = [cell for cell in cells if cell not in blocked and grid._cross(near, cell, blocked)]
    require(near not in blocked and covered, "total_cover")
    return covered


def web_footprint(grid, origin, anchor, range_ft, *, invalid_anchor="invalid_web_anchor"):
    require(distance_ft(origin, anchor) <= range_ft, "out_of_range")
    require(anchor in grid.cells and anchor not in grid.movement_blocked, invalid_anchor)
    require(grid.has_clear_path(origin, anchor), "total_cover")
    candidates = ((anchor[0] + dx, anchor[1] + dy) for dx in range(4) for dy in range(4))
    return [cell for cell in candidates if cell not in grid.movement_blocked and grid.has_clear_path(anchor, cell)]


def bard_area(grid, origin, anchor, spell_id, range_ft):
    require(origin is not None and anchor in grid.cells, "invalid_spell_point")
    require(distance_ft(origin, anchor) <= range_ft, "out_of_range")
    require(grid.has_clear_path(origin, anchor), "total_cover")
    if spell_id == "faerie_fire":
        return grid.square_cover(anchor, 20)
    return grid.circle_cells(anchor, 10)


def druid_area(grid, origin, center, reach, radius):
    require(origin is not None and center in grid.cells, "invalid_spell_point")
    require(distance_ft(origin, center) <= reach, "out_of_range")
    require(grid.has_clear_path(origin, center), "total_cover")
    return grid.circle_cells(center, radius)


def webs_at(state, cell):
    cell = list(position(cell))
    return (row for row in state["effects"].values() if row["kind"] == "web" and cell in row["cells"])


def burning_web_at(state, cell):
    x, y = position(cell)
    return next((fire for web in webs_at(state, cell) if (fire := web.get("burning", {}).get(f"{x},{y}"))), None)


def visible_cell(state, grid, actor, cell):
    origin = state["actors"][actor].get("pos")
    return (origin is not None and "blinded" not in conditions_for(state, actor)
            and grid.can_see(origin, cell, darkvision_ft=state["actors"][actor].get("darkvision_ft", 0)))


def known_footing(state, grid, actor, cell):
    """Blindsight can confirm a step in fog without revealing objects or traps."""
    return (visible_cell(state, grid, actor, cell)
            or grid.lighting_enabled and blindsight_reaches(state, grid, actor, state["actors"][actor].get("pos"), cell))


def visible_surface(state, grid, actor, cell):
    row = state["actors"][actor]
    origin = row.get("pos")
    return (origin is not None and "blinded" not in conditions_for(state, actor)
            and grid.can_see_surface(origin, cell, darkvision_ft=row.get("darkvision_ft", 0)))


def dim_perception(state, grid, actor, cell):
    row = state["actors"][actor]
    origin = row.get("pos")
    return (grid.lighting_enabled and origin is not None
            and not blindsight_reaches(state, grid, actor, origin, cell)
            and grid.effective_light(origin, cell, row.get("darkvision_ft", 0)) == "dim")


def web_ignitable(state, grid, actor, cell, range_ft):
    origin = state["actors"][actor].get("pos")
    return (visible_cell(state, grid, actor, cell) and distance_ft(origin, cell) <= range_ft
            and grid.has_clear_path(origin, cell) and any(webs_at(state, cell))
            and burning_web_at(state, cell) is None)


def mundane_action_refusal(state, actor):
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if not is_active(state, actor):
        return "not_active_turn"
    resources = state["actors"][actor]["resources"]
    if state["mode"] == "turn_based" and not resources[_resource_key(resources, "action")]:
        return "resource_spent"
    return None


def ready_action_refusal(state, actor):
    if state["mode"] != "turn_based" or not is_active(state, actor):
        return "not_active_turn"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if not state["actors"][actor]["resources"]["action"]:
        return "resource_spent"
    return None


def rage_state(state, actor):
    row = state["actors"][actor]
    if row.get("armor_category") == "heavy" or conditions_for(state, actor) & _NO_ACTION:
        return None
    key = effect_key(state, actor, "rage", owner=True)
    return state["effects"][key] if key else None


def rage_maintained(state, rage):
    return rage is not None and state["turn_id"] in (rage["started_turn"], rage.get("maintained_turn"))


def rage_refusal(state, actor, feature_id):
    row = state["actors"][actor]
    raging = rage_state(state, actor)
    if feature_id == "end_rage":
        return None if raging else "not_raging"
    if state["mode"] != "turn_based" or encounter.status(state) != "active" or not is_active(state, actor):
        return "not_active_turn"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if row.get("armor_category") == "heavy":
        return "heavy_armor"
    if feature_id == "rage":
        if raging:
            return "already_raging"
        if row.get("features", {}).get("rage", {}).get("uses", 0) <= 0:
            return "feature_unavailable"
    elif not raging:
        return "not_raging"
    elif rage_maintained(state, raging):
        return "rage_already_maintained"
    return None if row["resources"]["bonus"] else "resource_spent"


def reckless_refusal(state, actor):
    row = state["actors"][actor]
    if "reckless_attack" not in row.get("traits", ()):
        return "feature_unavailable"
    if state["mode"] != "turn_based" or encounter.status(state) != "active":
        return "not_active_turn"
    # Shove and Grapple spend an attack without making an attack roll.
    if not attack_action_remaining(state, actor) and (reason := mundane_action_refusal(state, actor)) is not None:
        return reason
    return "reckless_window_closed" if row.get("attack_roll_turn") == state["turn_id"] else None


def frenzy_available(state, actor):
    rage = rage_state(state, actor)
    reckless = effect_key(state, actor, "reckless_attack", owner=True)
    return (rage is not None and reckless is not None and state["mode"] == "turn_based"
            and encounter.status(state) == "active" and is_active(state, actor)
            and state["effects"][reckless].get("frenzy_rage_turn") == rage["started_turn"]
            and state["actors"][actor].get("frenzy_turn") != state["turn_id"])


def weapon_quantity(row, weapon_id):
    counts = row.get("weapon_counts", {})
    if weapon_id in counts:
        return counts[weapon_id]
    return int(weapon_id in row.get("weapons", ()) or any(
        entry["id"].split(":", 1)[0] == weapon_id for entry in row.get("attacks", ())
    ))


def lay_on_hands_points(state, actor, target, mode):
    pool = state["actors"][actor].get("features", {}).get("lay_on_hands", {}).get("uses", 0)
    patient = state["actors"][target]
    if mode == "heal":
        return min(pool, patient["max_hp"] - patient["hp"])
    return 5 if pool >= 5 and "poisoned" in conditions_for(state, target) else 0


def brazier_refusal(state, grid, actor, target, action, rules=DEFAULT_RULES, *, metamagic=None, action_source=None):
    obj = state["objects"].get(target) if isinstance(target, str) else None
    if (not grid.lighting_enabled or not obj or obj.get("kind") != "brazier" or obj.get("hidden")
            or obj.get("spent") or not visible_cell(state, grid, actor, obj["pos"])):
        return "unavailable_object"
    row = state["actors"][actor]
    if state.get("pending") or state.get("ending") or not is_active(state, actor):
        return "action_unavailable"
    if conditions_for(state, actor) & _NO_ACTION or row.get("wild_shape_form"):
        return "incapacitated"
    if obj.get("lit", False) == (action != "extinguish"):
        return "brazier_state_unchanged"
    reach = distance_ft(row["pos"], obj["pos"])
    if action == "fire_bolt":
        spell = rules.spells.get("fire_bolt")
        if (not spell or reach > spell.range_ft or not obj.get("flammable")
                or not spell_available(state, actor, "fire_bolt", spell, 0, metamagic=metamagic)):
            return "unavailable_brazier_ignition"
    else:
        if reach > 5:
            return "unreachable_object"
        if action == "light" and not any(
            item.get("holder") == actor and item.get("equipment_id") == "tinderbox" and not item.get("spent")
            for item in state["objects"].values()
        ):
            return "tinderbox_unavailable"
        if action_source == "haste":
            return None if haste_action_available(state, actor) else "haste_action_unavailable"
        if state["mode"] == "turn_based":
            cost = _resource_key(row["resources"], "bonus" if action == "light" else "action")
            if not row["resources"][cost]:
                return "resource_spent"
    return None


def restorable_conditions(state, actor):
    restorable = conditions_for(state, actor) & _LESSER_RESTORATION_CONDITIONS
    if actor_silenced(state, actor) and "deafened" not in state["actors"][actor].get("conditions", ()) and not any(
        "deafened" in effect_conditions(effect, actor) for effect in state["effects"].values()
        if actor in effect["targets"]
    ):
        restorable.discard("deafened")
    return restorable


_SUPPORT_SPELLS = {"healing_word", "cure_wounds", "lesser_restoration", "shield_of_faith", "longstrider"}


def party_target_refusal(state, grid, actor, target, *, reach=None, must_see=False):
    player = state.get("player_id")
    if (actor not in (player, "ally") or target not in (player, "ally")
            or target not in state["actors"] or "dead" in conditions_for(state, target)):
        return "invalid_target"
    origin = state["actors"][actor].get("pos")
    dest = state["actors"][target].get("pos")
    if origin is None or dest is None:
        return "invalid_target"
    if actor != target and not actor_visible(state, grid, player, "ally"):
        return "unseen_target"
    if reach is not None and distance_ft(origin, dest) > reach:
        return "out_of_range"
    if actor != target and not grid.has_clear_path(origin, dest):
        return "total_cover"
    if must_see and not actor_visible(state, grid, actor, target):
        return "unseen_target"
    return None


def support_target_refusal(state, grid, actor, target, spell_id, spell):
    reach = spell.range_ft if spell_id in ("healing_word", "shield_of_faith") else 5
    return party_target_refusal(state, grid, actor, target, reach=reach, must_see=spell_id == "healing_word")


def stabilize_refusal(state, grid, actor, target):
    if encounter.companion(state) is None or actor == target:
        return "invalid_target"
    reason = party_target_refusal(state, grid, actor, target, reach=5)
    if reason:
        return reason
    row = state["actors"][target]
    if row["hp"] != 0 or row.get("stable") or not row.get("death_saves"):
        return "not_dying"
    resources = state["actors"][actor]["resources"]
    if not resources[_resource_key(resources, "action")]:
        return "resource_spent"
    return mundane_action_refusal(state, actor)


def help_refusal(state, grid, actor, target):
    if encounter.companion(state) is None or state["mode"] != "turn_based":
        return "help_requires_combat"
    current = state.get("encounter") or {}
    if (not isinstance(target, str) or target not in current.get("order", ())
            or target not in encounter.living_hostiles(state, current.get("roster", ()))
            or "dead" in conditions_for(state, target)):
        return "invalid_target"
    player = state.get("player_id")
    if not all(actor_visible(state, grid, viewer, target) for viewer in (player, actor)):
        return "unseen_target"
    origin, dest = state["actors"][actor]["pos"], state["actors"][target]["pos"]
    if distance_ft(origin, dest) > 5 or not grid.has_clear_path(origin, dest):
        return "out_of_range"
    return mundane_action_refusal(state, actor)


def rescue_refusal(state, actor):
    ally = encounter.companion(state)
    row = state["actors"][actor]
    if (ally is None or actor != state.get("player_id") or row["hp"] != 0
            or "dead" in conditions_for(state, actor) or state.get("ending")):
        return "rescue_unavailable"
    if state.get("pending"):
        return "pending_decision"
    if not is_active(state, actor):
        return "not_active_turn"
    return None


def unarmored_monk(row, trait):
    return (row.get("class_id") == "monk" and trait in row.get("traits", ())
            and row.get("armor_category") in (None, "none") and not row.get("shield"))


def martial_arts_die(row):
    if not unarmored_monk(row, "martial_arts"):
        return None
    held = set(row.get("weapons", ())) | {attack["id"].split(":", 1)[0] for attack in row.get("attacks", ())}
    held.update(weapon for weapon, count in row.get("weapon_counts", {}).items() if count > 0)
    held.difference_update(weapon for weapon, count in row.get("weapon_counts", {}).items() if count <= 0)
    if held - MONK_WEAPONS - {"unarmed"}:
        return None
    return monk_martial_die(row)


def monk_martial_die(row):
    level = row.get("level", 1)
    return 12 if level >= 17 else 10 if level >= 11 else 8 if level >= 5 else 6


def monk_focus(row):
    return row.get("features", {}).get("monks_focus") if row.get("class_id") == "monk" else None


def monk_focus_dc(row):
    return 8 + proficiency_bonus(row) + ability_modifier(row, "wis")


def monk_bonus_refusal(state, actor, feature_id, *, spend_focus=False):
    row = state["actors"][actor]
    if state["mode"] != "turn_based" or encounter.status(state) != "active" or not is_active(state, actor):
        return "not_active_turn"
    if row["hp"] <= 0 or conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    focus = monk_focus(row)
    if feature_id == "martial_arts":
        if martial_arts_die(row) is None:
            return "feature_unavailable"
    elif focus is None:
        return "feature_unavailable"
    if not row["resources"]["bonus"]:
        return "bonus_spent"
    if (feature_id == "flurry_of_blows" or spend_focus) and focus["uses"] < 1:
        return "focus_insufficient"
    return None


def worn_shield(state, actor):
    shield = state["objects"].get("shield_plus_1")
    if (m24_enabled(state) and shield and shield.get("holder") == actor and shield.get("worn_by") == actor
            and not state["actors"][actor].get("wild_shape_form")):
        return shield
    return None


def shield_in_use(state, actor):
    if worn_shield(state, actor):
        return True
    row = state["actors"][actor]
    return (m25_enabled(state) and row.get("base_shield") is True and not row.get("base_shield_doffed")
            and not row.get("wild_shape_form"))


def shield_equip_refusal(state, actor, target, *, equip):
    item = state["objects"].get(target) if isinstance(target, str) else None
    row = state["actors"][actor]
    if (not m24_enabled(state) or target != "shield_plus_1" or not item or item.get("holder") != actor
            or item.get("equipment_id") != "shield_plus_1" or item.get("spent") or item.get("hidden")):
        return "shield_unavailable"
    if row.get("class_id") not in SHIELD_TRAINED_CLASSES:
        return "shield_training_required"
    if row.get("wild_shape_form") or state.get("pending") or state.get("ending") or row["hp"] <= 0:
        return "shield_unavailable"
    if not is_active(state, actor):
        return "not_active_turn"
    if equip == bool(worn_shield(state, actor)):
        return "shield_already_equipped" if equip else "shield_not_equipped"
    return mundane_action_refusal(state, actor) if state["mode"] == "turn_based" else (
        "incapacitated" if conditions_for(state, actor) & _NO_ACTION else None
    )


def armor_class(state, actor):
    row = state["actors"][actor]
    base = row["ac"]
    if unarmored_monk(row, "unarmored_defense"):
        base = 10 + ability_modifier(row, "dex") + ability_modifier(row, "wis")
    elif (row.get("armor_category") in (None, "none")
          and sorcerer_trait(row, "draconic_resilience")):
        base = 10 + ability_modifier(row, "dex") + ability_modifier(row, "cha")
    if (m25_enabled(state) and row.get("base_shield") is True and row.get("base_shield_doffed")
            and not row.get("wild_shape_form")):
        base -= 2
        if worn_shield(state, actor):
            base += 3
    elif worn_shield(state, actor):
        base += 1 if row.get("base_shield") is True else 3
    return (base
            + int(magic_item_active(state, actor, "cloak_of_protection"))
            + int(magic_item_active(state, actor, "ring_of_protection"))
            + (2 if m25_enabled(state) and effect_key(state, actor, "haste") else 0)
            + (5 if effect_key(state, actor, "shield") else 0)
            + (2 if effect_key(state, actor, "shield_of_faith") else 0))


def sacred_weapon_available(state, actor):
    row = state["actors"][actor]
    return ("sacred_weapon" in row.get("traits", ())
            and row.get("features", {}).get("channel_divinity", {}).get("uses", 0) > 0
            and mundane_action_refusal(state, actor) is None)


def effect_conditions(effect, actor):
    conditions = set(effect.get("conditions", ()))
    if condition := effect.get("condition"):
        conditions.add(condition)
    return conditions.difference(effect.get("removed_conditions", {}).get(actor, ()))


def trap_disarm_refusal(state, grid, actor, trap):
    if state["actors"][actor].get("wild_shape_form"):
        return "wild_shape_equipment_unavailable"
    if not trap or not trap.get("discovered") or not trap.get("armed"):
        return "trap_unavailable"
    cell = trap["pos"]
    origin = state["actors"][actor].get("pos")
    if not visible_cell(state, grid, actor, cell) or not grid.has_clear_path(origin, cell):
        return "trap_unavailable"
    if distance_ft(origin, cell) > 5:
        return "out_of_range"
    if not any(
        (key == "thieves_tools" or item.get("equipment_id") == "thieves_tools")
        and item.get("holder") == actor and not item.get("spent") for key, item in state["objects"].items()
    ):
        return "thieves_tools_required"
    return mundane_action_refusal(state, actor)


def rest_refusal(state, grid, actor, *, short=True, public_only=False):
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if state["mode"] != "exploration" or short and state.get("encounter") is not None:
        return "rest_requires_exploration"
    return rest_site_refusal(state, grid, actor, short=short, public_only=public_only)


def rest_site_refusal(state, grid, actor, *, short=True, disengaged=(), public_only=False):
    row = state["actors"][actor]
    origin = row.get("pos")
    for other, target in state["actors"].items():
        if (other == actor or other in disengaged or target.get("team") != "hostile" or not encounter.in_play(target)
                or "dead" in conditions_for(state, other)):
            continue
        if (public_only or private_visibility(state)) and not actor_visible(state, grid, state.get("player_id"), other):
            continue
        near = (origin is not None and target.get("pos") is not None and distance_ft(origin, target["pos"]) <= 30
                and grid.has_clear_path(origin, target["pos"]))
        same_zone = row.get("zone") is not None and row["zone"] == target.get("zone")
        if near or same_zone or short and actor_visible(state, grid, actor, other):
            return "unsafe_rest"
    if origin is not None:
        x, y = position(origin)
        patch = state["effects"].get(f"oil:{x},{y}", {})
        if ("ignited_by" in patch or burning_web_at(state, origin) is not None
                or grid.hazards.get(position(origin)) == "ember"):
            return "unsafe_rest"
    return None


def m22_enabled(state):
    return (state.get("meta") or {}).get("m22_rules") is True


def m23_enabled(state):
    return (state.get("meta") or {}).get("m23_rules") is True


def m24_enabled(state):
    return (state.get("meta") or {}).get("m24_rules") is True


def m25_enabled(state):
    return (state.get("meta") or {}).get("m25_rules") is True


def m26_enabled(state):
    return (state.get("meta") or {}).get("m26_rules") is True


def m27_enabled(state):
    return (state.get("meta") or {}).get("m27_rules") is True


def two_handed_weapon(state, weapon):
    return weapon in TWO_HANDED_WEAPONS and (weapon != "glaive" or m27_enabled(state))


def weapon_proficient(row, weapon):
    class_id = advancement_class(row)
    return (weapon in SIMPLE_WEAPONS or class_id in ("fighter", "barbarian", "paladin", "ranger")
            and weapon in WEAPON_MASTERY or class_id in ("monk", "rogue") and weapon in LIGHT_WEAPONS)


def weapon_mastery_cap(state, actor):
    if not m27_enabled(state) or actor != state.get("player_id"):
        return 0
    row = state["actors"][actor]
    class_id = advancement_class(row)
    return len(MASTERY_DEFAULTS.get(class_id, ())) + int(
        class_id in MASTERY_LEVEL_FOUR and row.get("level", 1) >= 4
    )


def mastery_weapon_eligible(row, weapon):
    class_id = advancement_class(row)
    if class_id == "rogue":
        return weapon in SIMPLE_WEAPONS or weapon == "shortsword"
    return (weapon in WEAPON_MASTERY and weapon_proficient(row, weapon)
            and (class_id != "barbarian" or weapon not in ("shortbow", "longbow")))


def mastery_for_weapon(state, actor, weapon_id):
    if weapon_mastery_cap(state, actor):
        row = state["actors"][actor]
        if weapon_id in row.get("mastered_weapon_ids", ()) and mastery_weapon_eligible(row, weapon_id):
            return WEAPON_MASTERY[weapon_id]
    return None


def mastery_swap_plan(state, actor, swaps):
    cap = weapon_mastery_cap(state, actor)
    require(cap, "mastery_unavailable")
    row = state["actors"][actor]
    current = row.get("mastered_weapon_ids", ())
    limit = 1 if advancement_class(row) in MASTERY_LEVEL_FOUR else 2
    require(isinstance(swaps, list) and 1 <= len(swaps) <= limit, "invalid_mastery_swaps")
    changes = {}
    for swap in swaps:
        require(isinstance(swap, dict) and swap.keys() == {"from", "to"}, "invalid_mastery_swaps")
        old, new = swap["from"], swap["to"]
        require(isinstance(old, str) and isinstance(new, str) and old in current and old not in changes
                and new not in current and new not in changes.values() and mastery_weapon_eligible(row, new),
                "invalid_mastery_swaps")
        changes[old] = new
    result = [changes.get(weapon, weapon) for weapon in current]
    require(len(result) == cap and len(set(result)) == cap, "invalid_mastery_swaps")
    return result


def _fill_weapon_mastery(state, actor):
    cap = weapon_mastery_cap(state, actor)
    if not cap:
        return
    row = state["actors"][actor]
    class_id = advancement_class(row)
    selected = row.setdefault("mastered_weapon_ids", list(MASTERY_DEFAULTS[class_id]))
    candidates = (MASTERY_LEVEL_FOUR.get(class_id), *sorted(WEAPON_MASTERY))
    selected.extend(weapon for weapon in candidates if len(selected) < cap
                    and weapon is not None and weapon not in selected and mastery_weapon_eligible(row, weapon))


def mastery_marks(state, kind, target, *, source=None):
    if not m27_enabled(state):
        return []
    return [key for key, effect in state["effects"].items()
            if effect["kind"] == kind and target in effect["targets"]
            and (source is None or effect["owner"] == source)]


def _light_trigger(state, actor, profile):
    row = state["actors"][actor]
    if row.get("light_trigger_turn") != state["turn_id"]:
        return None
    triggers = row.get("light_triggers", {})
    weapon = profile["weapon_id"]
    primary = triggers.get(weapon)
    distinct = next((trigger for key, trigger in triggers.items() if key != weapon), None)
    if distinct:
        return distinct
    if primary and weapon_quantity(row, weapon) > int(primary["held"]):
        return primary
    return None


def light_attack_refusal(state, actor, profile, action_source):
    row = state["actors"][actor]
    if (not m27_enabled(state) or actor != state.get("player_id") or action_source not in _LIGHT_ATTACK_SOURCES
            or state["mode"] != "turn_based" or not is_active(state, actor) or state.get("pending")
            or state.get("ending") or conditions_for(state, actor) & _NO_ACTION
            or row.get("light_attack_turn") == state["turn_id"]):
        return "light_attack_unavailable"
    if not profile or profile.get("weapon_id") not in LIGHT_WEAPONS or profile.get("weapon_instance_id"):
        return "invalid_light_weapon"
    if action_source == "nick" and mastery_for_weapon(state, actor, profile["weapon_id"]) != "nick":
        return "nick_unavailable"
    if action_source == "light" and not row["resources"]["bonus"]:
        return "resource_spent"
    if _light_trigger(state, actor, profile) is None:
        return "light_attack_unavailable"
    return None


def active_area_effects(state, kind):
    return (effect for effect in state["effects"].values()
            if effect["kind"] == kind and effect["expires_at_sec"] > state["clock_sec"])


def silenced_at(state, cell):
    return (m26_enabled(state) and cell is not None
            and any(list(cell) in effect["cells"] for effect in active_area_effects(state, "silence")))


def actor_silenced(state, actor):
    return silenced_at(state, state["actors"][actor].get("pos"))


def aid_effect(state, actor):
    if not m26_enabled(state):
        return None
    return max((effect for effect in active_area_effects(state, "aid") if actor in effect["targets"]),
               key=lambda effect: (effect["bonus"], effect["expires_at_sec"]), default=None)


def effective_max_hp(row):
    return max(0, row["normal_max_hp"] + row.get("aid_bonus", 0) - row.get("max_hp_reduction", 0))


def m26_area_anchor_ok(state, grid, actor, point, spell):
    origin = state["actors"][actor].get("pos")
    return (point in grid.cells and origin is not None and distance_ft(origin, point) <= spell.range_ft
            and visible_cell(state, grid, actor, point) and grid.has_clear_path(origin, point))


def _m26_hidden(state, actor):
    row = state["actors"][actor]
    return (row.get("hidden") or "hidden" in row.get("conditions", ())
            or effect_key(state, actor, "hidden") is not None)


def _m26_target_visible(state, grid, viewer, target):
    return not _m26_hidden(state, target) and actor_visible(state, grid, viewer, target)


def aid_targets_refusal(state, grid, actor, targets):
    if not m26_enabled(state):
        return "spell_unavailable"
    pc = state.get("player_id")
    members = (pc, "ally") if encounter.companion(state) is not None else (pc,)
    if (actor not in members or not isinstance(targets, list) or not 1 <= len(targets) <= 3
            or any(not isinstance(target, str) or target not in members for target in targets)
            or len(set(targets)) != len(targets)
            or any(target != pc and not _m26_target_visible(state, grid, pc, target) for target in targets)):
        return "invalid_aid_target"
    origin = state["actors"][actor].get("pos")
    for target in targets:
        dest = state["actors"][target].get("pos")
        if (origin is None or dest is None or "dead" in conditions_for(state, target)
                or distance_ft(origin, dest) > 30 or not grid.has_clear_path(origin, dest)):
            return "invalid_aid_target"
    return None


def _valid_wand(obj):
    return (obj.get("equipment_id") == "wand_of_magic_missiles" and obj.get("wand") is True
            and not (obj.get("spent") or obj.get("destroyed"))
            and type(obj.get("max_charges")) is int and obj["max_charges"] == 7
            and type(obj.get("charges")) is int and 0 <= obj["charges"] <= obj["max_charges"])


def wand_instance(state, actor, item_id):
    obj = state["objects"].get(item_id) if isinstance(item_id, str) else None
    if (m26_enabled(state) and obj and _valid_wand(obj) and obj.get("holder") == actor
            and not obj.get("hidden")):
        return obj
    return None


def wand_refusal(state, actor, item_id, charges=1):
    if not m26_enabled(state):
        return "wand_unavailable"
    obj = wand_instance(state, actor, item_id)
    if obj is None:
        return "wand_unavailable"
    if type(charges) is not int or not 1 <= charges <= 3:
        return "invalid_wand_charges"
    if obj["charges"] < charges:
        return "insufficient_wand_charges"
    row = state["actors"][actor]
    if (state.get("pending") or state.get("ending") or not is_active(state, actor)
            or "action" not in row["resources"] or not row["resources"]["action"]
            or conditions_for(state, actor) & _NO_ACTION or row.get("wild_shape_form")
            or rage_state(state, actor) is not None):
        return "wand_action_unavailable"
    if row.get("quickened_turn") == state["turn_id"]:
        return "quickened_turn_conflict"
    return None


def wand_targets_refusal(state, grid, actor, charges, targets):
    if type(charges) is not int or not 1 <= charges <= 3:
        return "invalid_wand_charges"
    if not isinstance(targets, list) or len(targets) != charges + 2:
        return "invalid_wand_targets"
    origin = state["actors"][actor].get("pos")
    pc = state.get("player_id")
    for target in targets:
        if (not isinstance(target, str) or target not in state["actors"]
                or not _m26_target_visible(state, grid, pc, target) or not actor_visible(state, grid, actor, target)):
            return "invalid_wand_targets"
        dest = state["actors"][target]["pos"]
        if (origin is None or dest is None or "dead" in conditions_for(state, target)
                or distance_ft(origin, dest) > 120 or not grid.has_clear_path(origin, dest)
                or charmed_by(state, actor, target)):
            return "invalid_wand_targets"
    return None


def tier_two(state, actor, class_id=None):
    row = state["actors"][actor]
    return (m23_enabled(state) and row.get("level", 1) >= 5
            and (class_id is None or advancement_class(row) == class_id))


def milestone_door(state):
    meta = state.get("meta") or {}
    return (meta.get("level5_door_id") or (meta.get("objective_spec") or {}).get("door_id")
            or ("vault_door" if meta.get("slice_id") == "ruin_cellar_srd521" else None))


def advancement_class(row):
    return row.get("class_id") or ("wizard" if row.get("class_name") == "法师" else None)


def level_up_refusal(state, grid, actor, target_level=4):
    if actor != state.get("player_id") or actor not in state["actors"]:
        return "invalid_actor"
    row = state["actors"][actor]
    level = row.get("level", 1)
    if level != target_level - 1:
        return "already_max_level" if level >= target_level else "level_up_unavailable"
    if advancement_class(row) not in CLASSES:
        return "level_up_unavailable"
    if state.get("pending") or state.get("ending") or state.get("encounter") or state["mode"] != "exploration":
        return "level_up_requires_exploration"
    if row.get("wild_shape_form"):
        return "wild_shape_active"
    if row["hp"] <= 0 or conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    meta = state.get("meta") or {}
    first = meta.get("milestone_encounter_id") or (meta.get("objective_spec") or {}).get("first_encounter_id")
    if not first and meta.get("slice_id") == "ruin_cellar_srd521":
        first = "cellar_scouts"
    if not first or not encounter.cleared(state, first):
        return "milestone_not_reached"
    if target_level == 5:
        oid = milestone_door(state)
        door = next((edge for edge in state["grid"].get("edges", ())
                     if edge.get("kind") == "door" and edge["id"] == oid), None)
        if (not door or door.get("locked") is not False or not (
            oid in state.get("public_unlocked_doors", ())
            or not door.get("hidden") and not state["objects"].get(oid, {}).get("hidden")
            and any(visible_surface(state, grid, actor, cell) for cell in door["cells"])
        )):
            return "level5_door_not_known"
    return rest_site_refusal(state, grid, actor, public_only=True)


TIER_TWO_CONVERSIONS = {
    "font_of_inspiration": "bard", "wild_resurgence_shape": "druid", "wild_resurgence_slot": "druid",
}


def tier_two_conversion_refusal(state, actor, feature, slot_level=None):
    if (not tier_two(state, actor, TIER_TWO_CONVERSIONS[feature]) or state.get("pending")
            or state.get("ending") or not is_active(state, actor) or conditions_for(state, actor) & _NO_ACTION):
        return "feature_unavailable"
    row = state["actors"][actor]
    if feature == "wild_resurgence_slot":
        if (row.get("wild_resurgence_slot_used") or wild_shape_uses(row)["uses"] < 1
                or row["slots"].get("1", 0) >= row["max_slots"].get("1", 0)):
            return "feature_unavailable"
        return None
    if type(slot_level) is not int or slot_level not in (1, 2, 3) or row["slots"].get(str(slot_level), 0) < 1:
        return "no_spell_slot"
    if feature == "font_of_inspiration":
        pool = bardic_inspiration(row)
        return "feature_unavailable" if pool["uses"] >= pool["max_uses"] else None
    if wild_shape_uses(row)["uses"] or row.get("wild_resurgence_shape_turn") == state["turn_id"]:
        return "feature_unavailable"
    return None


def level_four_hp_delta(row, increases):
    class_id = advancement_class(row)
    con = row.get("normal_abilities", row.get("abilities", {})).get("con", 10)
    old, new = (con - 10) // 2, (con + increases.get("con", 0) - 10) // 2
    fixed = CLASSES[class_id]["hit_die"] // 2 + 1
    return max(1, fixed + new) + 3 * (new - old) + int(sorcerer_trait(row, "draconic_resilience"))


def attuned_items(state, actor):
    return [(oid, obj) for oid, obj in state["objects"].items() if obj.get("attuned_to") == actor]


def attuned_item_active(state, actor, obj):
    return (m22_enabled(state) and obj.get("attuned_to") == actor and obj.get("holder") == actor
            and not obj.get("spent") and not state["actors"][actor].get("wild_shape_form")
            and "dead" not in conditions_for(state, actor)
            and (not obj.get("wearable") or obj.get("worn_by") == actor))


def magic_item_active(state, actor, equipment_id):
    if equipment_id == "ring_of_protection" and not m25_enabled(state):
        return False
    return m22_enabled(state) and any(
        obj.get("equipment_id") == equipment_id and attuned_item_active(state, actor, obj)
        for _, obj in attuned_items(state, actor)
    )


def save_item_details(state, actor):
    return {item: True for item in ("cloak_of_protection", "stone_of_good_luck", "ring_of_protection")
            if magic_item_active(state, actor, item)}


def meets_attunement_requirement(row, obj):
    return obj.get("attunement_class") in (None, advancement_class(row))


def attunement_refusal(state, grid, actor, target, *, remove=False):
    if actor != state.get("player_id") or not m22_enabled(state) or state.get("pending") or state.get("ending"):
        return "attunement_unavailable"
    row = state["actors"][actor]
    if row.get("wild_shape_form"):
        return "wild_shape_equipment_unavailable"
    if reason := rest_refusal(state, grid, actor, public_only=True):
        return reason
    obj = state["objects"].get(target) if isinstance(target, str) else None
    if not obj or obj.get("hidden") or obj.get("spent"):
        return "attunement_unavailable"
    if remove:
        if obj.get("attuned_to") != actor or obj.get("cursed"):
            return "attunement_unavailable"
        return None
    if (obj.get("holder") != actor or obj.get("requires_attunement") is not True
            or obj.get("attuned_to") is not None or not meets_attunement_requirement(row, obj)):
        return "attunement_unavailable"
    current = attuned_items(state, actor)
    if len(current) >= 3:
        return "attunement_limit"
    if any(other.get("equipment_id") == obj.get("equipment_id") for _, other in current):
        return "duplicate_attunement"
    return None


def attack_action_remaining(state, actor):
    row = state["actors"][actor]
    action = row.get("attack_action", {})
    if (tier_two(state, actor) and state["mode"] == "turn_based" and is_active(state, actor)
            and action.get("encounter_id") == encounter.identifier(state)
            and action.get("turn_id") == state["turn_id"] and not conditions_for(state, actor) & _NO_ACTION):
        return action.get("remaining", 0)
    return 0


DISPELLABLE_AREAS = frozenset({
    "web", "fog_cloud", "moonbeam", "grease", "entangle", "faerie_fire", "spiritual_weapon", "spirit_guardians",
})


def spirit_guardians_cells(state, grid, effect):
    origin = state["actors"][effect["owner"]].get("pos")
    if origin is None:
        return ()
    center = position(origin)
    return [cell for cell in grid.circle_cells(center, 15) if cell != center]



def fireball_anchor_ok(state, grid, actor, point):
    origin = state["actors"][actor].get("pos")
    return (origin is not None and point in grid.cells and distance_ft(origin, point) <= 150
            and visible_cell(state, grid, actor, point) and grid.has_clear_path(origin, point))


def hypnotic_pattern_anchor_ok(state, grid, actor, point):
    origin = state["actors"][actor].get("pos")
    return (m25_enabled(state) and origin is not None and point in grid.cells
            and distance_ft(origin, point) <= 120 and visible_cell(state, grid, actor, point)
            and visible_cell(state, grid, state.get("player_id", actor), point)
            and grid.has_clear_path(origin, point))


def shake_awake_refusal(state, grid, actor, target):
    if not m25_enabled(state):
        return "feature_unavailable"
    if not isinstance(target, str) or target == actor or target not in state["actors"]:
        return "invalid_shake_target"
    origin, dest = (state["actors"][person].get("pos") for person in (actor, target))
    if (origin is None or dest is None or not actor_visible(state, grid, actor, target)
            or distance_ft(origin, dest) > 5 or not grid.has_clear_path(origin, dest)
            or effect_key(state, target, "hypnotic_pattern") is None):
        return "invalid_shake_target"
    reason = mundane_action_refusal(state, actor)
    if reason:
        return reason
    return None if state["actors"][actor]["resources"]["action"] else "resource_spent"


def half_speed_paths(state, grid, actor):
    origin = state["actors"][actor].get("pos")
    limit = effective_speed(state, actor) // 2
    if origin is None or limit < 5:
        return {}
    origin = position(origin)
    viewer = state.get("player_id") if state["actors"][actor].get("team") == "party" else actor
    team = state["actors"][actor].get("team")
    occupants = [(key, row) for key, row in state["actors"].items()
                 if key != actor and row.get("pos") is not None and "dead" not in conditions_for(state, key)
                 and actor_visible(state, grid, viewer, key)]
    friends = {position(row["pos"]) for _, row in occupants if row.get("team") == team}
    occupied = {position(row["pos"]) for _, row in occupants}
    visible = {cell for cell in grid.cells if known_footing(state, grid, viewer, cell)}
    if m26_enabled(state):
        grid = tactical_grid(state, observer=viewer)
    costs, prior = grid.walk_costs(origin, occupied=occupied - friends, allowed=visible,
                                  extra_ft=crawl_cost(state, actor), max_cost=limit, pass_through=friends)
    paths = {}
    for cell in sorted(costs.keys() - occupied - {origin}):
        route = []
        step = cell
        while step != origin:
            route.append(list(step))
            step = prior[step]
        paths[cell] = list(reversed(route))
    return paths


def tactical_shift_refusal(state, grid, actor, destination=None):
    row = state["actors"][actor]
    if not m25_enabled(state) or not tier_two(state, actor, "fighter") or state.get("pending") or state.get("ending"):
        return "feature_unavailable"
    if not row.get("features", {}).get("second_wind", {}).get("uses"):
        return "feature_unavailable"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if not is_active(state, actor) or encounter.status(state) == "paused":
        return "not_active_turn"
    if not row["resources"]["bonus"]:
        return "resource_spent"
    paths = half_speed_paths(state, grid, actor)
    if not paths or destination is not None and destination not in paths:
        return "invalid_tactical_shift_destination"
    return None


def haste_target_refusal(state, grid, actor, target):
    if not m25_enabled(state):
        return "spell_unavailable"
    if (not isinstance(target, str) or actor != state.get("player_id")
            or target != actor and (target != "ally" or encounter.companion(state) is None)):
        return "invalid_haste_target"
    origin, dest = (state["actors"][person].get("pos") for person in (actor, target))
    if (origin is None or dest is None or state["actors"][target].get("hidden")
            or (target != actor and not actor_visible(state, grid, actor, target))
            or (target == actor and not known_footing(state, grid, actor, dest))
            or conditions_for(state, target) & {"unconscious", "dead"}
            or distance_ft(origin, dest) > 30 or not grid.has_clear_path(origin, dest)):
        return "invalid_haste_target"
    return None


def self_haste(state, actor):
    effect = state["effects"].get(state["actors"][actor].get("concentration"))
    return bool(effect and effect["kind"] == "haste" and actor in effect["targets"])


def haste_action_available(state, actor):
    return (m25_enabled(state) and state["mode"] == "turn_based" and encounter.status(state) == "active"
            and is_active(state, actor) and not state.get("pending") and not state.get("ending")
            and not conditions_for(state, actor) & _NO_ACTION and effect_key(state, actor, "haste") is not None
            and state["actors"][actor].get("haste_action_turn") != state["turn_id"])


def revivify_target_refusal(state, grid, actor, target):
    if not m25_enabled(state):
        return "spell_unavailable"
    ally = encounter.companion(state)
    if (actor != state.get("player_id") or target != "ally" or ally is None or ally.get("pos") is None
            or ally.get("hidden") or not actor_visible(state, grid, actor, target)):
        return "invalid_revivify_target"
    origin, dest = state["actors"][actor].get("pos"), ally["pos"]
    if (origin is None or distance_ft(origin, dest) > 5 or not grid.has_clear_path(origin, dest)
            or "dead" not in conditions_for(state, target)):
        return "invalid_revivify_target"
    if ally["max_hp"] <= 0:
        return "revivify_zero_max_hp"
    died_at = ally.get("died_at_sec")
    if type(died_at) is not int or not 0 <= state["clock_sec"] - died_at <= 60:
        return "revivify_expired"
    diamond = state["objects"].get("revivify_diamond", {})
    if (diamond.get("holder") != actor or diamond.get("equipment_id") != "revivify_diamond"
            or diamond.get("spent") or diamond.get("hidden")):
        return "revivify_missing_diamond"
    return None


def dispel_target_ok(state, grid, actor, target):
    if target not in state["actors"] or "dead" in conditions_for(state, target):
        return False
    origin, dest = state["actors"][actor].get("pos"), state["actors"][target].get("pos")
    return (origin is not None and dest is not None and distance_ft(origin, dest) <= 120
            and actor_visible(state, grid, actor, target) and grid.has_clear_path(origin, dest))


def dispel_effect_handle(state, grid, actor, effect_id, effect):
    kind = effect["kind"]
    origin = state["actors"][actor].get("pos")
    if origin is None or (kind not in DISPELLABLE_AREAS and (kind not in _M26_AREAS or not m26_enabled(state))):
        return None
    if kind == "spike_growth" and actor not in effect["recognized_by"]:
        return None
    if kind == "spiritual_weapon":
        cells = [summon["pos"] for summon in state["summons"].values()
                 if summon.get("concentration") == effect_id]
    elif kind == "moonbeam":
        cells = grid.circle_cells(effect["pos"], 5)
    elif kind == "spirit_guardians":
        cells = spirit_guardians_cells(state, grid, effect)
    else:
        cells = effect.get("cells", ())
    if kind == "fog_cloud":
        fronts = grid.visible_fog_front(origin) if "blinded" not in conditions_for(state, actor) else set()
        darkvision = state["actors"][actor].get("darkvision_ft", 0)
        seen = {cell for cell in fronts if grid.effective_light(origin, cell, darkvision) != "dark"}
        if position(origin) in grid.obscured:
            seen.add(position(origin))
    else:
        seen = {position(cell) for cell in cells if visible_cell(state, grid, actor, cell)}
    reachable = sorted(position(cell) for cell in cells if position(cell) in seen
                       and distance_ft(origin, cell) <= 120 and grid.has_clear_path(origin, cell))
    if not reachable:
        return None
    if not effect_id.rsplit(":", 1)[-1].startswith("-"):
        return effect_id
    # Build the handle from what can be targeted, without exposing the sequence
    # or origin of an effect that was created outside the player's view.
    digest = sha256(repr((kind, reachable)).encode()).hexdigest()
    return f"visible-effect:{digest[:24]}"


def weapon_instance(state, actor, instance_id):
    item = state["objects"].get(instance_id) if isinstance(instance_id, str) else None
    if m27_enabled(state) and item and (base := M27_MAGIC_WEAPONS.get(item.get("equipment_id"))):
        if (item.get("id") == instance_id and item.get("weapon_id") == base and item.get("magical") is True
                and item.get("holder") == actor and not item.get("hidden") and not item.get("spent")
                and not item.get("destroyed") and not state["actors"][actor].get("wild_shape_form")
                and all(type(item.get(field)) is int and item[field] == 1
                        for field in ("attack_bonus_mod", "damage_bonus_mod"))):
            return item
        return None
    if (m23_enabled(state) and item and item.get("equipment_id") == "mace_plus_1"
            and item.get("weapon_id") == "mace" and item.get("holder") == actor
            and not item.get("hidden") and not item.get("spent") and not state["actors"][actor].get("wild_shape_form")):
        return item
    return None


def potion_refusal(state, grid, actor, target, beneficiary, rules=DEFAULT_RULES):
    obj = state["objects"].get(target) if isinstance(target, str) else None
    if not obj or obj.get("hidden"):
        return "potion_unavailable"
    equipment_id = obj.get("equipment_id")
    if equipment_id not in ("potion_of_healing", "potion_of_greater_healing") or equipment_id not in rules.equipment:
        return "cannot_drink"
    if obj.get("holder") != actor or obj.get("spent"):
        return "potion_unavailable"
    if beneficiary != actor:
        if (not m22_enabled(state) or actor != state.get("player_id") or beneficiary != "ally"
                or encounter.companion(state) is None or "dead" in conditions_for(state, beneficiary)
                or not actor_visible(state, grid, actor, beneficiary)):
            return "potion_target_unavailable"
        origin, dest = state["actors"][actor]["pos"], state["actors"][beneficiary]["pos"]
        if distance_ft(origin, dest) > 5 or not grid.has_clear_path(origin, dest):
            return "potion_target_unavailable"
    patient = state["actors"][beneficiary]
    if patient["hp"] >= patient["max_hp"]:
        return "already_full_hp"
    if m22_enabled(state) and (
        state["mode"] == "turn_based" and not state["actors"][actor]["resources"]["bonus"]
        or state.get("pending") or state.get("ending") or not is_active(state, actor)
        or state["actors"][actor].get("wild_shape_form") or conditions_for(state, actor) & _NO_ACTION
    ):
        return "potion_unavailable"
    return None


def can_roll_death_save(state, actor):
    """Free exploration has no initiative loop to start a dying player's next turn."""
    row = state["actors"][actor]
    return (encounter.companion(state) is None and state["mode"] == "exploration" and not state.get("encounter")
            and not state.get("pending") and not state.get("ending") and encounter.solo_player(state, actor)
            and row["hp"] == 0 and row.get("death_saves") is True and not row.get("stable")
            and "dead" not in conditions_for(state, actor))


def stable_recovery_refusal(state, grid, actor):
    from .monster_ai import standing_down

    row = state["actors"][actor]
    if (encounter.companion(state) is not None or row["hp"] != 0 or not row.get("stable") or state.get("ending")
            or "dead" in conditions_for(state, actor) or not encounter.solo_player(state, actor)):
        return "not_stable"
    if state.get("pending"):
        return "pending_decision"
    withdrawing = standing_down(state, actor)
    if (state.get("encounter") or state["mode"] != "exploration") and not withdrawing:
        return "recovery_requires_exploration"
    disengaged = set(withdrawing).union(
        other for other, target in state["actors"].items() if target.get("ai_stood_down_for") == actor
    )
    return rest_site_refusal(state, grid, actor, disengaged=disengaged)


def pact_slot_level(row):
    if "pact_magic" in row.get("traits", ()):
        return max((int(level) for level in row.get("max_slots", row["slots"])), default=None)
    return None


def hit_dice_view(row):
    hit_die = row.get("hit_die", {"法师": 6, "牧师": 8, "游荡者": 8, "战士": 10}.get(row.get("class_name")))
    if not hit_die:
        return None
    maximum = row.get("max_hit_dice", row.get("level", 1))
    return {"current": row.get("hit_dice", maximum), "max": maximum, "die": hit_die}


def charmed_by(state, actor, target):
    return target in state["actors"][actor].get("charmed_by", ()) or any(
        effect["kind"] == "narrative_charm_person" and effect["owner"] == target and actor in effect["targets"]
        for effect in state["effects"].values()
    )


def conditions_for(state, actor):
    row = state["actors"][actor]
    conditions = set(row.get("conditions", ()))
    for effect in state["effects"].values():
        if actor in effect["targets"]:
            conditions.update(effect_conditions(effect, actor))
    conditions.difference_update(row.get("condition_immunities", ()))
    if actor_silenced(state, actor):
        conditions.add("deafened")
    if "invisible" in conditions and any(effect_key(state, actor, light) is not None
                                         for light in ("faerie_fire", "starry_wisp")):
        conditions.discard("invisible")
    if row["hp"] == 0:
        conditions.add("unconscious")
    if row.get("dead") or exhaustion_level(row) >= 6:
        conditions.add("dead")
    return conditions


def private_ally_initiative(state, actor):
    # Alert can only disclose a conscious companion's initiative. Keep the
    # actual combat order intact for saves and the companion's recovery.
    return (actor == "ally" and m22_enabled(state)
            and "alert" in state["actors"].get(state.get("player_id"), {}).get("feats", ())
            and bool(conditions_for(state, actor) & _NO_ACTION))


def exhaustion_level(row):
    return 0 if "exhaustion" in row.get("condition_immunities", ()) else row.get("exhaustion", 0)


def ability_modifier(row, ability):
    return (row.get("abilities", {}).get(ability, 10) - 10) // 2


def proficiency_bonus(row):
    return row.get("proficiency_bonus", 2 + (row.get("level", 1) - 1) // 4)


def jack_of_all_trades(row):
    return row.get("class_id") == "bard" and "jack_of_all_trades" in row.get("traits", ())


def bardic_inspiration(row):
    return row.get("features", {}).get("bardic_inspiration", {}) if row.get("class_id") == "bard" else {}


def bardic_die(row):
    level = row.get("level", 1)
    return 12 if level >= 15 else 10 if level >= 10 else 8 if level >= 5 else 6


COMPANION_STANCES = ("balanced", "guard", "aggressive")
_STANCE_NAMES = {"balanced": "均衡", "guard": "护卫", "aggressive": "进攻"}


def companion_stance_refusal(state, actor):
    if not state.get("companion_id") or actor != state.get("player_id"):
        return "companion_unavailable"
    if state.get("pending") or state.get("ending") or not is_active(state, actor):
        return "action_unavailable"
    if state["mode"] == "turn_based" and conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    return None


def received_inspiration(state, actor):
    effect_id = effect_key(state, actor, "bardic_inspiration")
    if effect_id and state["effects"][effect_id]["expires_at_sec"] > state["clock_sec"]:
        return effect_id
    return None


def inspiration_refusal(state, grid, actor, target):
    if actor != state.get("player_id") or target != "ally" or encounter.companion(state) is None:
        return "invalid_target"
    if state.get("pending") or state.get("ending") or not is_active(state, actor):
        return "action_unavailable"
    row = state["actors"][actor]
    if (conditions_for(state, actor) & _NO_ACTION or not row["resources"]["bonus"]
            or bardic_inspiration(row).get("uses", 0) <= 0):
        return "bardic_inspiration_unavailable"
    if not actor_visible(state, grid, actor, target):
        return "unseen_target"
    if conditions_for(state, target) & {"dead", "unconscious"}:
        return "invalid_target"
    origin, dest = row["pos"], state["actors"][target]["pos"]
    if distance_ft(origin, dest) > 60 or not grid.has_clear_path(origin, dest):
        return "out_of_range"
    heard = (row.get("can_speak", True) and not conditions_for(state, target) & {"deafened"}
             and not effect_key(state, actor, "silence") and not effect_key(state, target, "silence"))
    if heard and m26_enabled(state):
        heard = grid.sound_path(origin, dest)
    if not heard and not actor_visible(state, grid, target, actor):
        return "invalid_target"
    return "already_inspired" if received_inspiration(state, target) else None


def wild_shape_uses(row):
    return row.get("features", {}).get("wild_shape", {}) if row.get("class_id") == "druid" else {}


def owned_effect(state, actor, kind):
    return state["effects"].get(effect_key(state, actor, kind, owner=True))


def druid_feature_refusal(state, grid, actor, feature):
    row = state["actors"][actor]
    if row.get("class_id") != "druid" or not wild_shape_uses(row):
        return "feature_unavailable"
    if not is_active(state, actor):
        return "not_active_turn"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if feature == "lands_aid":
        if "lands_aid" not in row.get("traits", ()):
            return "feature_unavailable"
        if not row["resources"]["action"]:
            return "resource_spent"
    elif not row["resources"]["bonus"]:
        return "bonus_spent"
    if feature == "end_wild_shape":
        return None if row.get("wild_shape_form") else "wild_shape_inactive"
    if wild_shape_uses(row)["uses"] < 1:
        return "wild_shape_insufficient"
    if feature == "wild_shape" and row.get("pos") is not None:
        for effect in state["effects"].values():
            if (effect["kind"] == "moonbeam" and actor in effect.get("shape_locked", ())
                    and position(row["pos"]) in grid.circle_cells(effect["pos"], 5)):
                return "moonbeam_shape_locked"
    return None


def moonbeam_move_available(state, actor, beam):
    return bool(beam and beam["cast_turn"] < state["turn_id"] and is_active(state, actor)
                and not conditions_for(state, actor) & _NO_ACTION
                and state["actors"][actor]["resources"]["action"])


def shillelagh_available(state, actor, spell):
    row = state["actors"][actor]
    return (weapon_quantity(row, "quarterstaff") > 0 and spell_available(state, actor, "shillelagh", spell, 0))


def effect_key(state, actor, kind, *, owner=False):
    return next((key for key, effect in state["effects"].items()
                 if effect["kind"] == kind and (effect["owner"] == actor if owner else actor in effect["targets"])),
                None)


def is_active(state, actor):
    current = state.get("encounter")
    return (state["mode"] != "turn_based"
            or bool(current and current["order"][current["index"]] == actor))


def sorcerer_trait(row, trait):
    return row.get("class_id") == "sorcerer" and trait in row.get("traits", ())


def sorcery_points(row):
    return row.get("features", {}).get("sorcery_points", {}) if row.get("class_id") == "sorcerer" else {}


def innate_sorcery_remaining(state, actor):
    effect = state["effects"].get(effect_key(state, actor, "innate_sorcery", owner=True))
    return max(0, effect["expires_at_sec"] - state["clock_sec"]) if effect else 0


def sorcerer_spell(row, spell_id):
    return row.get("class_id") == "sorcerer" and spell_id in SORCERER_SPELLS and spell_id in row.get("spells", ())


def sorcery_action_refusal(state, actor):
    if state.get("pending") is not None:
        return "pending_decision"
    if state.get("ending"):
        return "adventure_finished"
    if state["mode"] == "turn_based" and (encounter.status(state) != "active" or not is_active(state, actor)):
        return "not_active_turn"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    return None


def sorcery_feature_refusal(state, actor, feature, level=None):
    if reason := sorcery_action_refusal(state, actor):
        return reason
    row = state["actors"][actor]
    if feature == "innate_sorcery":
        if (not sorcerer_trait(row, "innate_sorcery")
                or not row.get("features", {}).get("innate_sorcery", {}).get("uses", 0)):
            return "feature_unavailable"
        return None if row["resources"]["bonus"] else "resource_spent"
    points = sorcery_points(row)
    if not points or not sorcerer_trait(row, "font_of_magic"):
        return "feature_unavailable"
    if type(level) is not int or level not in ((1, 2, 3) if tier_two(state, actor, "sorcerer") else (1, 2)):
        return "invalid_slot_level"
    if feature == "create_spell_slot":
        if row.get("level", 1) < (5 if level == 3 else level + 1):
            return "invalid_slot_level"
        if not row["resources"]["bonus"]:
            return "resource_spent"
        if points["uses"] < SORCERY_SLOT_COST[level]:
            return "sorcery_points_insufficient"
    else:
        if row["slots"].get(str(level), 0) < 1:
            return "no_spell_slot"
        if points["uses"] + level > points["max_uses"]:
            return "sorcery_points_overflow"
    return None


def metamagic_refusal(state, actor, metamagic):
    if reason := sorcery_action_refusal(state, actor):
        return reason
    row = state["actors"][actor]
    if not sorcerer_trait(row, f"metamagic_{metamagic}"):
        return "feature_unavailable"
    if sorcery_points(row).get("uses", 0) < METAMAGIC_COST:
        return "sorcery_points_insufficient"
    if metamagic == "quickened":
        turn = state["turn_id"]
        if turn in (row.get("quickened_turn"), row.get("leveled_cast_turn"), row.get("slot_turn")):
            return "quickened_turn_conflict"
        if not row["resources"]["bonus"]:
            return "resource_spent"
    return None


def expend_spell_slot(row, slot):
    rank = str(slot)
    row["slots"][rank] -= 1
    created = row.get("created_spell_slots", {})
    if created.get(rank, 0) > 0:
        if created[rank] == 1:
            del created[rank]
        else:
            created[rank] -= 1
        if not created:
            row.pop("created_spell_slots", None)
    return row["slots"][rank]


def reduce_damage_packets(packets, amount):
    remaining = amount
    for packet in packets:
        deducted = min(packet["amount"], remaining)
        packet["amount"] -= deducted
        remaining -= deducted
    return amount - remaining


def steady_aim_refusal(state, actor):
    row = state["actors"][actor]
    if state["mode"] != "turn_based" or not is_active(state, actor):
        return "not_active_turn"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if (not (row.get("class_id") == "rogue" and row.get("level", 1) >= 3)
            and "steady_aim" not in row.get("traits", ()) and "steady_aim" not in row.get("features", {})):
        return "feature_unavailable"
    if effective_speed(state, actor) <= 0:
        return "cannot_move"
    if row.get("moved_turn") == state["turn_id"]:
        return "already_moved"
    if not row["resources"]["bonus"]:
        return "resource_spent"
    return None


def spiritual_weapon_refusal(state, actor, summon):
    if not is_active(state, actor):
        return "not_active_turn"
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    if (not summon or summon.get("owner") != actor or summon.get("kind") != "spiritual_weapon"
            or summon.get("concentration") not in state["effects"]
            or state["clock_sec"] >= summon["expires_at_sec"]):
        return "no_spiritual_weapon"
    if state["turn_id"] <= summon["created_turn"] or state["turn_id"] == summon.get("commanded_turn"):
        return "not_later_turn"
    if state["mode"] == "turn_based" and not state["actors"][actor]["resources"]["bonus"]:
        return "resource_spent"
    return None


def spiritual_reaches(grid, origin, target):
    return target is None or distance_ft(origin, target) <= 5 and grid.has_clear_path(origin, target)


def size_rank(row):
    return _SIZE_RANK.get(str(row.get("size", "")).lower(), _SIZE_RANK["medium"])


def crawl_cost(state, actor):
    return 5 if "prone" in conditions_for(state, actor) else 0


def movement_allowance(state, actor):
    row = state["actors"][actor]
    stride = longstrider_effect(state, actor)
    slowed = effect_key(state, actor, "ray_of_frost") is not None
    weapon_slowed = bool(mastery_marks(state, "weapon_slow", actor))
    speed = max(0, base_speed(row) + (stride["speed_bonus_ft"] if stride else 0)
                - 5 * exhaustion_level(row) - 10 * (slowed + weapon_slowed))
    if effect_key(state, actor, "stunning_strike_slow"):
        speed //= 2
    if m24_enabled(state) and any(effect["kind"] == "spirit_guardians" and actor in effect.get("covered", ())
                                  for effect in state["effects"].values()):
        speed //= 2
    if m25_enabled(state) and effect_key(state, actor, "haste"):
        speed *= 2
    return speed // 2 if row.get("dragging") and "prone" not in conditions_for(state, actor) else speed


def effective_speed(state, actor):
    conditions = conditions_for(state, actor)
    if (conditions & _NO_MOVEMENT or "stunned" in conditions and not m23_enabled(state)
            or effect_key(state, actor, "steady_aim_lock")
            or m25_enabled(state) and any(effect_key(state, actor, kind)
                                         for kind in ("hypnotic_pattern", "haste_lethargy"))):
        return 0
    return movement_allowance(state, actor)


def base_speed(row):
    speed = row["speed_ft"]
    if unarmored_monk(row, "unarmored_movement") and (level := row.get("level", 1)) >= 2:
        speed += 10 + 5 * min(4, (level - 2) // 4)
    if "fast_movement" in row.get("traits", ()) and row.get("armor_category") != "heavy":
        speed += 10
    return speed


def dodge_active(state, actor):
    return (effect_key(state, actor, "dodge") is not None
            and not conditions_for(state, actor) & _NO_ACTION and effective_speed(state, actor) > 0)


def blindsight_reaches(state, grid, viewer, origin, dest):
    reach = state["actors"].get(viewer, {}).get("blindsight_ft", 0)
    return (reach > 0 and origin is not None and dest is not None
            and distance_ft(origin, dest) <= reach and grid.has_clear_path(origin, dest))


def actor_visible(state, grid, viewer, actor):
    if viewer is None or actor == viewer:
        return True
    if m26_enabled(state) and _m26_hidden(state, actor):
        return False
    origin = state["actors"].get(viewer, {}).get("pos")
    row = state["actors"][actor]
    if m27_enabled(state) and row.get("hidden"):
        return False
    dest = row.get("pos")
    return (blindsight_reaches(state, grid, viewer, origin, dest)
            or dest is not None and "invisible" not in conditions_for(state, actor)
            and viewer in state["actors"] and visible_cell(state, grid, viewer, dest))


def vicious_mockery_target_refusal(state, grid, actor, target, spell):
    if not isinstance(target, str) or target == actor or target not in state["actors"]:
        return "invalid_target"
    if "dead" in conditions_for(state, target) or not actor_visible(state, grid, actor, target):
        return "invalid_target"
    origin, dest = (state["actors"][person].get("pos") for person in (actor, target))
    if origin is None or dest is None:
        return "invalid_target"
    if not grid.has_clear_path(origin, dest):
        return "total_cover"
    return "out_of_range" if distance_ft(origin, dest) > spell.range_ft else None


def longstrider_effect(state, actor):
    return state["effects"].get(effect_key(state, actor, "longstrider"))


def quarry_effect(state, actor, kind):
    effect = state["effects"].get(state["actors"][actor].get("concentration"))
    if (effect and effect["kind"] == kind and effect["owner"] == actor
            and state["clock_sec"] < effect["expires_at_sec"]):
        return effect
    return None


def hunters_mark(state, actor):
    return quarry_effect(state, actor, "hunters_mark")


def hex_check_disadvantage(state, actor, ability):
    return any(effect["kind"] == "hex" and actor in effect["targets"] and effect["ability"] == ability
               and state["clock_sec"] < effect["expires_at_sec"]
               for effect in state["effects"].values())


def hunters_mark_target_refusal(state, grid, actor, target, spell):
    row = state["actors"].get(target) if isinstance(target, str) else None
    if target == actor or not row or not encounter.in_play(row) or "dead" in conditions_for(state, target):
        return "invalid_target"
    origin, dest = state["actors"][actor].get("pos"), row.get("pos")
    if origin is None or dest is None or not grid.has_clear_path(origin, dest):
        return "total_cover"
    if distance_ft(origin, dest) > spell.range_ft:
        return "out_of_range"
    if not actor_visible(state, grid, actor, target):
        return "unseen_target"
    return None


def hunters_mark_move_refusal(state, actor, mark):
    if mark is None:
        return "no_hunters_mark"
    return quarry_move_refusal(state, actor, mark)


def hex_move_refusal(state, actor, curse):
    if curse is None:
        return "no_hex"
    return quarry_move_refusal(state, actor, curse)


def quarry_move_refusal(state, actor, mark):
    if conditions_for(state, actor) & _NO_ACTION:
        return "incapacitated"
    current = state.get("encounter")
    if current and current["order"][current["index"]] != actor:
        return "not_active_turn"
    previous = state["actors"].get(mark["targets"][0])
    if previous is None or previous["hp"] != 0:
        return "marked_target_still_alive"
    if mark["kind"] == "hex" and state["turn_id"] <= mark.get("dropped_turn", state["turn_id"]):
        return "hex_move_later_turn"
    if not state["actors"][actor]["resources"]["bonus"]:
        return "resource_spent"
    return None


def entangle_escape_refusal(state, actor):
    if effect_key(state, actor, "entangle") is None:
        return "not_restrained_by_entangle"
    if reason := mundane_action_refusal(state, actor):
        return reason
    current = state.get("encounter")
    if current and current["order"][current["index"]] != actor:
        return "not_active_turn"
    resources = state["actors"][actor]["resources"]
    if not resources[_resource_key(resources, "action")]:
        return "resource_spent"
    return None


def _enemy_observers(state, actor):
    team = state["actors"][actor].get("team")
    return ((other, row) for other, row in state["actors"].items()
            if other != actor and row.get("team") not in (team, None, "neutral")
            and row.get("pos") is not None and encounter.in_play(row))


def hide_geometry(state, grid, actor):
    origin = state["actors"][actor].get("pos")
    if origin is None or (origin := position(origin)) not in grid.cells:
        return False
    covered = origin in grid.obscured or grid.cover.get(origin, 0) >= 5
    if grid.lighting_enabled:
        covered |= grid.light_at(origin) == "dark"
    for other, observer in _enemy_observers(state, actor):
        if grid.lighting_enabled and not actor_visible(state, grid, state.get("player_id"), other):
            continue
        conditions = conditions_for(state, other)
        if "dead" in conditions:
            continue
        if (blindsight_reaches(state, grid, other, observer["pos"], origin)
                or visible_cell(state, grid, other, origin)):
            return False
        cover = grid.cover_bonus(observer["pos"], origin)
        covered |= cover is None or cover >= 5
    return covered


def _initialize_actor(source):
    actor = deepcopy(source)
    actor.setdefault("max_hp", actor["hp"])
    actor.setdefault("temp_hp", 0)
    actor.setdefault("speed_ft", 30)
    actor.setdefault("slots", {})
    actor.setdefault("max_slots", deepcopy(actor["slots"]))
    actor.setdefault("normal_max_hp", actor["max_hp"])
    actor.setdefault("normal_abilities", deepcopy(actor.get("abilities", {})))
    if "hit_die" in actor:
        actor.setdefault("max_hit_dice", actor.get("level", 1))
        actor.setdefault("hit_dice", actor["max_hit_dice"])
    actor.setdefault("resources", _new_resources(base_speed(actor)))
    actor.setdefault("conditions", [])
    if actor.get("pos") is not None:
        actor["pos"] = list(position(actor["pos"]))
    return actor


def new_state(actors, grid, *, clock_sec=0, mode="exploration", rules=DEFAULT_RULES,
              objects=None, zones=None):
    """Initialize an encounter from authored JSON data, preserving authored fields."""
    return {
        "ruleset_id": rules.ruleset_id, "compendium_revision": rules.revision, "variant_id": rules.variant_id,
        "state_version": 0, "clock_sec": clock_sec, "mode": mode, "rng_cursor": 0,
        "actors": {key: _initialize_actor(row) for key, row in actors.items()},
        "grid": deepcopy(grid), "objects": deepcopy(objects or {}), "zones": deepcopy(zones or {}),
        "effects": {}, "summons": {}, "pending": None, "receipts": {}, "event_seq": 0, "turn_id": 0,
        "encounter_seq": 0, "completed_encounters": [], "ending": None,
    }


def _authored_actor(source):
    row = deepcopy(source)
    row.setdefault("team", row.get("faction"))
    row.setdefault("death_saves", row["team"] == "party")
    row.setdefault("save_proficiencies", row.get("saving_throw_proficiencies", ()))
    for key in ("resistances", "immunities", "vulnerabilities"):
        if f"damage_{key}" in row:
            row.setdefault(key, row[f"damage_{key}"])
    if spellcasting := row.pop("spellcasting", None):
        row.update(spell_ability=spellcasting["ability"], slots=spellcasting["slots"],
                   max_slots=spellcasting.get("max_slots", deepcopy(spellcasting["slots"])),
                   spells=[*spellcasting.get("cantrips", ()), *spellcasting.get("prepared", ())])
    weapons = row.get("weapons", [])
    if weapons and isinstance(weapons[0], dict):
        row["weapons"] = []
        row["attacks"] = []
        for weapon in weapons:
            attack = {
                "id": weapon["id"], "attack_bonus": weapon["attack_bonus"], "damage": weapon["damage_dice"],
                "damage_modifier": weapon["damage_mod"], "damage_type": weapon["damage_type"],
                "name": weapon.get("name", weapon["id"]),
            }
            if "extra_damage_dice" in weapon:
                attack.update(extra_damage_dice=weapon["extra_damage_dice"],
                              extra_damage_type=weapon["extra_damage_type"])
            if weapon.get("reach_ft") is not None:
                row["attacks"].append({**attack, "reach_ft": weapon["reach_ft"]})
            if weapon.get("range_ft"):
                normal, long = weapon["range_ft"]
                row["attacks"].append({**attack, "id": attack["id"] + (":ranged" if weapon.get("reach_ft") else ""),
                                       "range_ft": normal, "long_range_ft": long})
    return row


def from_seed(seed, rules=DEFAULT_RULES):
    """Load the authored region/actor sheets into the canonical JSON state."""
    require(seed["engine"] == "dnd5e" and seed["ruleset_id"] == rules.ruleset_id
            and seed["compendium_revision"] == rules.revision and seed["variant_id"] == rules.variant_id,
            "wrong_ruleset")
    actors = {key: _authored_actor(row) for key, row in seed["actors"].items()}
    grid, zones = deepcopy(seed["grid"]), seed["zones"]
    require(grid.get("cell_ft", 5) == 5, "invalid_cell_size")
    if "cells" not in grid:
        cells = set()
        for zone in zones.values():
            (x0, y0), (x1, y1) = zone["bounds"]
            cells.update((x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1))
        cells.difference_update(map(position, grid.get("blocked_cells", ())))
        cells.update(position(p) for edge in grid.get("edges", ()) for p in edge["cells"])
        grid["cells"] = [list(p) for p in sorted(cells)]
    state = new_state(actors, grid, clock_sec=seed.get("clock_sec", 0), mode=seed.get("mode", "exploration"),
                      rules=rules, objects=seed.get("objects"), zones=zones)
    state.update(checks=deepcopy(seed.get("checks", {})), meta=deepcopy(seed.get("meta", {})),
                 player_id=seed.get("player_id", "pc"), auto_monsters=seed.get("auto_monsters", False),
                 encounters=deepcopy(seed.get("encounters", {})), victory=deepcopy(seed.get("victory")))
    if companion_id := seed.get("companion_id"):
        state["companion_id"] = companion_id
        role = seed.get("companion_presets", {}).get(companion_id, {}).get("role_label")
        if role and "ally" in actors:
            state["actors"]["ally"]["role_label"] = role
    elif isinstance(state["meta"], dict):
        state["meta"].pop("companion_follow_anchors", None)
    if "traps" in seed:
        state["traps"] = deepcopy(seed["traps"])
    if m27_enabled(state):
        actor = state["player_id"]
        row = state["actors"][actor]
        if (starter := MASTERY_LEVEL_FOUR.get(advancement_class(row))) and starter not in row.get("weapons", ()):
            row.setdefault("weapons", []).append(starter)
        _fill_weapon_mastery(state, actor)
    return state


def _roll_record(row):
    return RngRoll(**{**row, "rolls": tuple(row["rolls"]), "kept": tuple(row["kept"])})


def _window_record(row):
    if row is None:
        return None
    return PendingWindow(**{**row, "options": tuple(PendingOption(**opt) for opt in row["options"])})


def _event_record(row):
    return AuthoritativeEvent(**{**row, "rolls": tuple(_roll_record(roll) for roll in row["rolls"])})


def _already_held(state, actor, target):
    return (isinstance(target, str) and actor in state["actors"]
            and state["objects"].get(target, {}).get("holder") == actor)


NARRATIVE_TAG_KINDS = {
    "minor_illusion": ("illusion_stimulus",),
    "thaumaturgy": ("illusion_stimulus", "social_stance"),
    "charm_person": ("social_stance",),
    "suggestion": ("social_stance",),
    None: ("social_stance", "clue"),
}
_COORDINATE_TEXT = re.compile(r"[(（]\s*-?\d+\s*[,，]\s*-?\d+\s*[)）]")


def finalize_narrative_spell(state, pending_id, ruling_payload, rules, rng):
    """Settle the current ruling through the trusted host entry point."""
    return _resolve(state, Command("finalize_narrative_spell", state.get("player_id", "pc"), {
        "pending_id": pending_id, "ruling_payload": ruling_payload,
    }), rules, rng, host=True)


def resolve(state: dict, command: Command, rules, rng: DiceRng) -> Resolution:
    return _resolve(state, command, rules, rng)


def _resolve(state, command, rules, rng, *, host=False) -> Resolution:
    """Settle an authorized command or suspend at the next decision.

    The submitted state and RNG remain immutable. Both pending and completed
    commands are commits. Persist the returned state before delivering events.
    """
    try:
        require(isinstance(command, Command) and isinstance(command.args, dict), "invalid_command")
        require(state.get("ruleset_id") == rules.ruleset_id
                and state.get("compendium_revision") == rules.revision
                and state.get("variant_id") == rules.variant_id, "wrong_ruleset")
        require(command.request_id is None or
                isinstance(command.request_id, str) and bool(command.request_id.strip()), "invalid_request_id")
        signature = json.dumps([command.actor_id, command.kind, command.args], sort_keys=True)
        prior = state.get("receipts", {}).get(command.request_id)
        if prior is not None:
            require(prior["signature"] == signature, "request_id_conflict")
            pending = _window_record(state.get("pending"))
            events = tuple(_event_record(row) for row in prior["events"]) if prior["version"] == state["state_version"] else ()
            return Resolution("pending" if pending else "committed", deepcopy(state), events, pending,
                              trace={"duplicate": True, "committed_version": prior["version"]})
        require(command.state_version is None or type(command.state_version) is int
                and command.state_version == state["state_version"], "stale_snapshot")
        if state.get("ending"):
            args = command.args
            if (command.kind == "interact_object" and args.get("action") == "take"
                    and args.keys() <= {"action", "target", "item_id"}):
                require(not _already_held(state, command.actor_id, args.get("target")), "already_held")
            raise IllegalCommand("adventure_finished")
        if private_visibility(state):
            require(command.actor_id == state.get("player_id"), "invalid_actor")
        turn = _Turn(deepcopy(state), rules, rng)
        if host:
            turn.finalize_ruling(command.args)
        else:
            turn.execute(command)
        if command.kind in ("set_companion_stance", "level_up"):
            if not turn.events:
                return Resolution("committed", deepcopy(state))
        else:
            turn.settle_encounters()
            turn.refresh_hidden()
            awaiting_ruling = (turn.state["pending"] or {}).get("kind") == "awaiting_ruling"
            if not awaiting_ruling and (turn.state.get("auto_monsters") or encounter.companion(turn.state) is not None):
                from .monster_ai import advance
                advance(turn)
            if not awaiting_ruling:
                turn.finish_pending_events()
    except (IllegalCommand, ValueError, TypeError, KeyError) as error:
        reason = str(error) if isinstance(error, IllegalCommand) else "invalid_rules_input"
        return Resolution("rejected", deepcopy(state), reason=reason)
    saved = turn.state
    saved["rng_cursor"] = turn.dice.cursor
    if turn.private_dice is not None and turn.private_dice.cursor:
        saved["private_rng_cursor"] = turn.private_dice.cursor
    saved["state_version"] += 1
    if command.request_id is not None:
        saved["receipts"][command.request_id] = {
            "signature": signature, "version": saved["state_version"],
            "events": [event.to_dict() for event in turn.events],
        }
    pending = _window_record(saved["pending"])
    return Resolution("pending" if pending else "committed", saved, tuple(turn.events), pending)


class _Turn:
    def __init__(self, state, rules, rng):
        self.state = state
        self.rules = rules
        self.dice = Roller(rng, state["rng_cursor"])
        self.actors = state["actors"]
        self.private_dice = None
        if private_visibility(state):
            private_rng = SeededRng(sha256(b"dnd5e-private:" + rng.seed).digest()) if isinstance(rng, SeededRng) else rng
            self.private_dice = Roller(private_rng, state.get("private_rng_cursor", 0))
        self.grid = tactical_grid(state)
        self.effects = state["effects"]
        self.events = []
        self.cast_levels = {}
        self.rest_interruptions = None
        continuation = (state["pending"] or {}).get("continuation", {})
        next_rays = continuation.get("after") or {}
        self.settled_events = continuation.get("settled_events", next_rays.get("settled_events"))
        self.pending_event_cutoff = None
        if self.settled_events is None and private_visibility(state):
            self.settled_events = []
        self.illusion_metamagic = None
        self.studying_illusion = False
        self.private_area_active = False
        self.area_visible_actors = None

    @contextmanager
    def area_events(self, *, visible_actors=None):
        previous = self.private_area_active
        previous_view = self.area_visible_actors
        self.private_area_active = True
        if visible_actors is not None:
            self.area_visible_actors = visible_actors
        try:
            yield
        finally:
            self.private_area_active = previous
            self.area_visible_actors = previous_view

    def event(self, kind, actor=None, target=None, summary="", *, rolls=(), public=True, **payload):
        if rolls and actor in self.actors and m22_enabled(self.state):
            if kind.endswith("_save") or kind == "saving_throw":
                payload.update(save_item_details(self.state, actor))
            elif kind in _CHECK_ROLLS and magic_item_active(self.state, actor, "stone_of_good_luck"):
                payload["stone_of_good_luck"] = True
        public = public and all(self.visible(person) for person in (actor, target) if person in self.actors)
        # Public effect, cast and pending IDs derive from event_seq. Keep private
        # area saves, damage and their consequences out of that sequence.
        if (self.private_area_active or self.private_dice is not None) and not public:
            event_id = self.state.get("private_area_seq", 0) - 1
            self.state["private_area_seq"] = event_id
        else:
            self.state["event_seq"] += 1
            event_id = self.state["event_seq"]
        if public and self.private_dice is not None:
            # A spell started in the dark may resolve again after relighting.
            # Its private sequence number must stay out of public history.
            if str(payload.get("cast_id", "")).startswith("cast:-"):
                payload.pop("cast_id")
            if m27_enabled(self.state):
                for key in ("attack_id", "parent_attack_id"):
                    if str(payload.get(key, "")).startswith("attack:-"):
                        payload.pop(key)
            if "targets" in payload:
                payload["targets"] = [person for person in payload["targets"]
                                      if person not in self.actors or self.visible(person)]
            if (actor != self.state.get("player_id") and "from_pos" in payload
                    and not self.cell_known_to_player(payload["from_pos"])):
                payload.pop("from_pos")
                payload.pop("cost_ft", None)
        self.events.append(AuthoritativeEvent(kind, actor, target, public, summary,
                                            {"event_id": event_id, **payload}, tuple(rolls)))

    def roller(self, *actors, private=False):
        if self.private_dice is not None and (private or any(
            actor in self.actors and not self.visible(actor) for actor in actors
        )):
            return self.private_dice
        return self.dice

    def visible(self, actor):
        if self.area_visible_actors is not None:
            return actor in self.area_visible_actors
        return actor_visible(self.state, self.grid, self.state.get("player_id"), actor)

    def adopt(self, result):
        require(result.ok, result.reason)
        self.state = result.state
        self.actors = self.state["actors"]
        self.effects = self.state["effects"]
        self.grid = tactical_grid(self.state)
        self.dice.cursor = self.state["rng_cursor"]
        for event in result.events:
            if self.private_dice is not None:
                self.event(event.kind, event.actor_id, event.target_id, event.summary, public=event.public,
                           rolls=event.rolls, **{key: value for key, value in event.payload.items() if key != "event_id"})
            else:
                self.state["event_seq"] += 1
                self.events.append(replace(event, payload={**event.payload, "event_id": self.state["event_seq"]}))

    def execute(self, command):
        if command.kind not in ("set_companion_stance", "level_up"):
            encounter.upgrade(self.state)
        actor, args = command.actor_id, command.args
        require(isinstance(actor, str) and actor in self.actors, "unknown_actor")
        if "action_source" in args:
            source = args["action_source"]
            require(m25_enabled(self.state) and source == "haste"
                    and command.kind in ("attack", "combat_maneuver", "interact_object")
                    or m27_enabled(self.state) and source in _LIGHT_ATTACK_SOURCES and command.kind == "attack",
                    "unexpected_arguments")
        if self.state["pending"] is not None:
            require(self.state["pending"]["kind"] != "awaiting_ruling", "pending_decision")
            require(command.kind not in ("level_up", "attune_item", "unattune_item"), "pending_decision")
            require(command.kind == "respond", "pending_decision")
            if self.state["pending"]["continuation"].get("private_area"):
                with self.area_events():
                    self.respond(actor, args)
            else:
                self.respond(actor, args)
            return
        if command.kind in ("cast_spell", "ready") and isinstance(spell_id := args.get("spell_id"), str):
            spell = self.rules.spells.get(spell_id)
            require(not (spell and "V" in spell.components and actor_silenced(self.state, actor)), "silenced")
        if self.actors[actor].get("wild_shape_form"):
            require(not (command.kind == "cast_spell" or command.kind == "ready" and "spell_id" in args),
                    "wild_shape_cannot_cast")
            require(command.kind not in ("interact_object", "use_oil", "disarm_trap"),
                    "wild_shape_equipment_unavailable")
        if (command.kind == "cast_spell" and args.get("spell_id") == "mage_hand"
                or command.kind == "command_summon" and str(args.get("summon_id", "")).startswith("mage_hand:")):
            casting = command.kind == "cast_spell"
            magic = None
            if casting and args.keys() & {"metamagic", "heightened_target"}:
                spell = self.rules.spells["mage_hand"]
                magic = self.metamagic_options(actor, "mage_hand", spell, args)["metamagic"]
                if self.combat():
                    self.active(actor)
                command = replace(command, args={key: value for key, value in args.items()
                                                 if key not in ("metamagic", "heightened_target")})
            if (self.grid.fog_cloud_cells or self.grid.lighting_enabled) and isinstance(target := args.get("target"), str):
                door = next((edge for edge in self.state["grid"].get("edges", ())
                             if edge["id"] == target and edge["kind"] == "door"), None)
                obj = self.state["objects"].get(target, {})
                dest = door["cells"][0] if door else obj.get("pos")
                require(dest is not None and self.interaction_visible(actor, dest, door=bool(door)), "unavailable_target")
            cost = "bonus" if magic else "action"
            before = self.actors[actor]["resources"][cost]
            module = _mage_hand()
            if casting:
                self.reveal(actor, "verbal_spell")
            self.adopt(module.resolve(self.state, command, _HandServices(self.rules, command, magic), self.dice.rng))
            if before and not self.actors[actor]["resources"][cost]:
                self.event("resource_spent", actor, resource=cost)
            if magic:
                self.record_spell_cast(actor, "mage_hand", spell, 0, magic)
            return
        if command.kind == "interact_illusion" or (
            command.kind == "cast_spell" and args.get("spell_id") == "minor_illusion"
        ):
            module = _optional_rules("minor_illusion")
            require(module is not None, "spell_not_executable")
            if command.kind == "cast_spell" and args.keys() & {"metamagic", "heightened_target"}:
                spell = self.rules.spells["minor_illusion"]
                self.illusion_metamagic = self.metamagic_options(actor, "minor_illusion", spell, args)["metamagic"]
                command = replace(command, args={key: value for key, value in args.items()
                                                 if key not in ("metamagic", "heightened_target")})
            self.studying_illusion = command.kind == "interact_illusion" and args.get("action") == "study"
            if m26_enabled(self.state) and command.kind == "interact_illusion":
                illusion = self.effects.get(args.get("effect_id"))
                if illusion and illusion.get("form") == "sound":
                    origin = self.actors[actor].get("pos")
                    require(origin is not None and self.grid.sound_path(origin, illusion["pos"]), "unperceived")
            try:
                module.execute(self, command)
                if m26_enabled(self.state) and command.kind == "cast_spell" and args.get("form") == "sound":
                    self.muffle_illusion(actor)
                if self.studying_illusion and self.events and self.events[-1].kind == "illusion_studied":
                    event = self.events[-1]
                    self.events[-1] = replace(event, payload={
                        **event.payload, **self.jack_roll_details(actor, "investigation"),
                    })
            finally:
                self.illusion_metamagic = None
                self.studying_illusion = False
            return

        handlers = {
            "enter_turn_based": self.enter_turn_based, "exit_turn_based": self.exit_turn_based,
            "end_turn": self.end_turn, "end_encounter": self.finish_encounter,
            "move": self.move, "attack": self.attack, "monster_multiattack": self.monster_multiattack,
            "shove": self.shove, "ready": self.ready,
            "grapple": self.grapple, "release_grapple": self.release_grapple, "escape_grapple": self.escape_grapple,
            "cast_spell": self.cast_spell, "combat_maneuver": self.maneuver,
            "cast_narrative_spell": self.open_ruling, "social_attempt": self.open_ruling,
            "command_summon": self.command_spiritual_weapon,
            "ability_check": self.check, "saving_throw": self.check,
            "end_concentration": self.drop_concentration, "wait": self.wait,
            "interact_object": self.interact_object, "use_oil": self.use_oil, "use_feature": self.use_feature,
            "short_rest": self.short_rest, "long_rest": self.long_rest,
            "level_up": self.level_up, "attune_item": self.attune_item, "unattune_item": self.unattune_item,
            "search": self.search, "disarm_trap": self.disarm_trap, "escape_web": self.escape_web,
            "move_hunters_mark": self.move_hunters_mark, "escape_entangle": self.escape_entangle,
            "move_hex": self.move_hex, "recover_consciousness": self.recover_consciousness,
            "move_moonbeam": self.move_moonbeam,
            "set_companion_stance": self.set_companion_stance,
            "grant_bardic_inspiration": self.grant_bardic_inspiration,
            "help": self.help, "stabilize": self.stabilize, "advance_rescue": self.advance_rescue,
            "shake_awake": self.shake_awake, "use_wand": self.use_wand,
        }
        handler = handlers.get(command.kind)
        require(handler is not None, "unsupported_command")
        if command.kind in ("cast_narrative_spell", "social_attempt"):
            handler(actor, args, command.kind)
        elif command.kind in ("ability_check", "saving_throw"):
            handler(actor, args, command.kind)
        else:
            handler(actor, args)

    @staticmethod
    def keys(args, *allowed):
        require(args.keys() <= set(allowed), "unexpected_arguments")

    def conditions(self, actor):
        return conditions_for(self.state, actor)

    def speed(self, actor):
        return effective_speed(self.state, actor)

    def combat(self):
        return self.state["mode"] == "turn_based" and encounter.status(self.state) == "active"

    def current_actor(self):
        encounter = self.state["encounter"]
        return encounter["order"][encounter["index"]]

    def active(self, actor):
        require(self.combat() and self.current_actor() == actor, "not_active_turn")

    def able(self, actor):
        require(not self.conditions(actor) & _NO_ACTION, "incapacitated")

    def spend_attack(self, actor):
        if attack_action_remaining(self.state, actor):
            self.actors[actor].pop("attack_action", None)
            return
        self.spend(actor, "action")
        if (self.combat() and self.current_actor() == actor and tier_two(self.state, actor)
                and advancement_class(self.actors[actor]) in EXTRA_ATTACK_CLASSES):
            self.actors[actor]["attack_action"] = {
                "encounter_id": encounter.identifier(self.state), "turn_id": self.state["turn_id"], "remaining": 1,
            }

    def spend(self, actor, resource, *, magic=False, public=True):
        self.able(actor)
        resources = self.actors[actor]["resources"]
        resource = _resource_key(resources, resource, magic=magic)
        require(resources[resource], "resource_spent")
        resources[resource] = False
        self.event("resource_spent", actor, resource=resource, public=public)

    def spend_action(self, actor, action_source=None, *, resource="action"):
        if action_source == "haste":
            require(haste_action_available(self.state, actor), "haste_action_unavailable")
            self.actors[actor]["haste_action_turn"] = self.state["turn_id"]
            self.event("resource_spent", actor, resource="haste_action", haste=True)
        else:
            self.spend(actor, resource)

    def modifier(self, actor, ability):
        require(ability in ABILITIES, "invalid_ability")
        return ability_modifier(self.actors[actor], ability)

    def proficiency(self, actor):
        return proficiency_bonus(self.actors[actor])

    def test_roll(self, actor, modifier, *, advantage=False, disadvantage=False, bless=False, private=False):
        modifier -= 2 * exhaustion_level(self.actors[actor])
        dice = self.roller(actor, private=private)
        roll = dice.d20(modifier, advantage=advantage, disadvantage=disadvantage)
        rolls = [roll]
        if bless and any(effect["kind"] == "bless" and actor in effect["targets"] for effect in self.effects.values()):
            rolls.append(dice.dice("1d4"))
        return roll.kept[0], sum(r.total for r in rolls), rolls

    def ability_check_roll(self, actor, ability, modifier, *, disadvantage=False, private=False):
        if self.studying_illusion:
            modifier = self.skill_modifier(actor, ability, "investigation")
        modifier += int(magic_item_active(self.state, actor, "stone_of_good_luck"))
        return self.test_roll(actor, modifier, advantage=ability == "str" and rage_state(self.state, actor) is not None,
                              disadvantage=disadvantage or self.sunlight_sensitive(actor)
                              or bool(self.conditions(actor) & {"poisoned", "frightened"})
                              or hex_check_disadvantage(self.state, actor, ability), private=private)

    def sunlight_sensitive(self, actor):
        row = self.actors[actor]
        return (m24_enabled(self.state) and "sunlight_sensitivity" in row.get("traits", ())
                and row.get("pos") in self.state["grid"].get("sunlight_cells", ()))

    def danger_sense(self, actor, ability):
        return (ability == "dex" and "danger_sense" in self.actors[actor].get("traits", ())
                and not self.conditions(actor) & _NO_ACTION)

    def save_modifier(self, actor, ability):
        modifier = self.actors[actor].get("save_modifiers", {}).get(ability)
        if modifier is None:
            modifier = self.modifier(actor, ability)
            if ability in self.actors[actor].get("save_proficiencies", ()):
                modifier += self.proficiency(actor)
        return modifier + len(save_item_details(self.state, actor))

    def _saving_throw_roll(self, actor, ability, extra=0, *, advantage=False, disadvantage=False, private=False):
        conditions = self.conditions(actor)
        failed = ability in {"str", "dex"} and bool(conditions & _FAILED_PHYSICAL_SAVES)
        rolls = []
        total = None
        if not failed:
            advantage = (advantage or ability == "str" and rage_state(self.state, actor) is not None
                         or ability == "dex" and (dodge_active(self.state, actor)
                             or m25_enabled(self.state) and self.effect_on(actor, "haste"))
                         or self.danger_sense(actor, ability))
            _, total, rolls = self.test_roll(actor, self.save_modifier(actor, ability) + extra, bless=True,
                                             advantage=advantage, private=private,
                                             disadvantage=disadvantage or ability == "dex" and "restrained" in conditions)
        return total, rolls

    def saving_throw(self, actor, ability, dc, *, kind="saving_throw", extra=0, source=None, cover_bonus=0,
                     heightened=False, advantage=False, disadvantage=False, **context):
        if source in self.actors and self.is_enemy(source, actor):
            self.maintain_rage(source, "enemy_save")
        private = (self.private_dice is not None and (context.get("public") is False
                   or source in self.actors and not self.visible(source)))
        total, rolls = self._saving_throw_roll(actor, ability, extra, advantage=advantage,
                                               disadvantage=heightened or disadvantage,
                                               private=private)
        total, inspired = self.inspire_roll(actor, total, dc, other=source, public=not private, kind="saving_throw")
        success = total is not None and total >= dc
        if inspired is not None:
            context.update(bardic_inspiration=True, bardic_inspiration_total=total)
        if kind == "concentration_save" and self.grid.lighting_enabled:
            context["broken"] = not success
        if ability == "dex" and m25_enabled(self.state) and self.effect_on(actor, "haste"):
            context["haste"] = True
        label = "驱散不死" if kind == "turn_undead_save" else ability.upper()
        if cover_bonus:
            context["cover_bonus"] = cover_bonus
        if heightened:
            context["heightened"] = True
        if kind == "burning_hands_save":
            context.update(cover_bonus=cover_bonus, heightened=heightened, half=success)
        elif kind in ("shatter_save", "lands_aid_save", "thunderwave_save", "moonbeam_save", "fireball_save", "lightning_bolt_save"):
            context["half"] = success
        if self.danger_sense(actor, ability):
            context["danger_sense"] = True
        self.event(kind, actor, source, summary=f"{self.name(actor)}的{label}豁免{'成功' if success else '失败'}。",
                   rolls=rolls, ability=ability, dc=dc, success=success, total=total, **context)
        return success

    def name(self, actor):
        return self.actors[actor].get("name", actor)

    def check(self, actor, args, kind):
        self.keys(args, "check_id")
        check = self.state.get("checks", {}).get(args.get("check_id"))
        require(check is not None and check["actor_id"] == actor and check["kind"] == kind, "unknown_check")
        if kind == "ability_check":
            self.able(actor)
        if check.get("cost"):
            if self.combat():
                self.active(actor)
            self.spend(actor, check["cost"])
        ability = check["ability"]
        if kind == "saving_throw":
            self.saving_throw(actor, ability, check["dc"])
            return
        conditions = self.conditions(actor)
        auto_fail = bool(set(check.get("requires_senses", ())) & conditions)
        value, rolls = None, []
        skill = check.get("skill")
        tool = check.get("tool")
        if not auto_fail:
            modifier = self.skill_modifier(actor, ability, skill, tool=tool)
            _, value, rolls = self.ability_check_roll(
                actor, ability, modifier, disadvantage=skill == "stealth" and self.actors[actor].get("stealth_disadvantage"),
            )
        success = value is not None and value >= check["dc"]
        self.event("ability_check", actor, rolls=rolls, ability=ability, dc=check["dc"], total=value, success=success,
                   **(self.jack_roll_details(actor, skill, tool=tool) if rolls else {}),
                   summary=f"{self.name(actor)}的检定{'成功' if success else '失败'}。")

    def enter_turn_based(self, actor, args):
        self.keys(args)
        require(self.state["mode"] == "exploration", "invalid_transition")
        if encounter.status(self.state) == "paused":
            self.resume_encounter(actor)
            return
        if self.state.get("encounters"):
            template_id = encounter.local_template(self.state, actor)
            require(template_id is not None, "no_encounter_here")
            self.enter_authored_encounter(actor, template_id)
            return
        participants = self.state.get("participants", list(self.actors))
        self.start_encounter(actor, participants)

    def resume_encounter(self, actor):
        current = self.state["encounter"]
        require(actor in current["roster"], "not_encounter_participant")
        current["status"] = "active"
        self.state["mode"] = "turn_based"
        self.event("encounter_resumed", actor, encounter_id=current["encounter_id"])
        self.event("mode_changed", actor, mode="turn_based", summary="恢复回合制。")

    def start_encounter(self, actor, roster, *, template_id=None, label="遭遇战"):
        require(actor in roster and all(person in self.actors for person in roster), "invalid_encounter_roster")
        roster = sorted({person for person in roster if encounter.participant(self.state, person)})
        require(actor in roster and all(position(self.actors[person].get("pos")) in self.grid.cells
                                        for person in roster), "unknown_combat_position")
        if self.rest_interruptions is not None:
            self.rest_interruptions.update(roster)
        self.state["mode"] = "turn_based"
        encounter_id = encounter.next_identifier(self.state)
        self.event("encounter_started", actor, encounter_id=encounter_id, template_id=template_id,
                   label=label, roster=[person for person in roster if self.visible(person)], summary=f"{label}开始。")
        scores = {}
        alert = m22_enabled(self.state) and "alert" in self.actors[actor].get("feats", ())
        player = self.state.get("player_id")
        for person in roster:
            row = self.actors[person]
            bonus = row.get("initiative_bonus", self.modifier(person, "dex"))
            bonus += int(magic_item_active(self.state, person, "stone_of_good_luck"))
            has_alert = m22_enabled(self.state) and person == player and "alert" in row.get("feats", ())
            if has_alert:
                bonus += self.proficiency(person)
            disadvantage = (row.get("surprised", False) or "poisoned" in self.conditions(person)
                            or hex_check_disadvantage(self.state, person, "dex")
                            or m25_enabled(self.state) and "incapacitated" in self.conditions(person))
            private = private_ally_initiative(self.state, person)
            _, total, rolls = self.test_roll(person, bonus, disadvantage=disadvantage, private=private)
            scores[person] = total
            self.event("initiative", person, rolls=rolls, total=total, public=not private, actor_name=self.name(person),
                       **({"alert_feat": True} if has_alert else {}),
                       summary=f"{self.name(person)}的先攻为 {total}。")
        order = sorted(scores, key=lambda person: (-scores[person], person))
        self.state["encounter"] = {
            "encounter_id": encounter_id, "status": "active", "template_id": template_id, "label": label,
            "roster": roster, "order": order, "index": 0, "round": 1, "scores": scores,
        }
        if (alert and actor == player and "ally" in roster and self.visible("ally")
                and not (self.conditions(actor) | self.conditions("ally")) & _NO_ACTION):
            self.settled_events = self.settled_events or []
            self.window("decision", actor, f"警觉：你的先攻为 {scores[actor]}，战友为 {scores['ally']}。是否交换？", [
                PendingOption("swap_initiative", "与战友交换先攻", "alert_initiative_swap"),
                PendingOption("keep_initiative", "保留当前先攻", "alert_initiative_swap"),
            ], {"kind": "alert_initiative_swap", "encounter_id": encounter_id})
            return
        self.start_first_turn(actor)

    def start_first_turn(self, actor):
        order = self.state["encounter"]["order"]
        # An opener who wins initiative keeps their casting limits.
        # Another creature's first turn must allow the opener to react.
        # A pulse during exploration belongs to the opener. An enemy that
        # wins initiative gets its own entry/end-of-turn allowance.
        if order[0] != actor and (
                self.state["turn_id"] in (self.actors[actor].get("quickened_turn"),
                                          self.actors[actor].get("leveled_cast_turn"))
                or (m24_enabled(self.state) and self.actors[actor].get("slot_turn") == self.state["turn_id"])
                or owned_effect(self.state, actor, "moonbeam")
                or owned_effect(self.state, actor, "spirit_guardians")):
            self.state["turn_id"] += 1
        self._turn_boundary(order[0], "start", reset_resources=False)
        self.event("mode_changed", actor, mode="turn_based", summary="进入回合制。")

    def exit_turn_based(self, actor, args):
        self.keys(args)
        require(self.combat(), "invalid_transition")
        current = self.state["encounter"]
        require(actor in current["roster"], "not_encounter_participant")
        origin = self.actors[actor].get("pos")
        if self.state.get("auto_monsters") and origin is not None:
            for target in encounter.living_hostiles(self.state, current["roster"]):
                dest = self.actors[target].get("pos")
                require(dest is None or not self.visible(target) or distance_ft(origin, dest) > 30,
                        "visible_hostile_nearby")
        current["status"] = "paused"
        self.state["mode"] = "exploration"
        self.event("encounter_paused", actor, encounter_id=current["encounter_id"])
        self.event("mode_changed", actor, mode="exploration", summary="恢复探索。")

    def end_encounter(self, actor, outcome):
        # A reaction can contain the last unresolved strike or movement step.
        require(self.state["pending"] is None, "pending_decision")
        current = self.state.pop("encounter")
        self.state["mode"] = "exploration"
        for person in current["roster"]:
            self.actors[person]["resources"].pop("extra_action", None)
            self.actors[person].pop("attack_action", None)
            self.actors[person].pop("m24_dashes", None)
        for effect_id, effect in list(self.effects.items()):
            if effect["kind"] == "ghoul_claw":
                effect["expires_at_sec"] = self.state["clock_sec"] + 6
            elif effect["kind"] == "oil":
                effect.pop("expires_at_turn_end", None)
            elif effect["kind"] in ("guiding_bolt", "vicious_mockery"):
                # The current exploration window substitutes for the in-progress turn.
                turns_left = 1 if effect["turn_boundary"][1] == "end" else 2
                effect["exploration_expiry_turn"] = self.state["turn_id"] + turns_left
            elif effect["kind"] in ("starry_wisp", "ray_of_frost"):
                turns_left = 2 if effect["kind"] == "starry_wisp" and effect["cast_turn"] == self.state["turn_id"] else 1
                effect["exploration_expiry_turn"] = self.state["turn_id"] + turns_left
            elif effect["kind"] == "rage":
                effect["expires_at_sec"] = min(effect["expires_at_sec"], self.state["clock_sec"] + 6)
            elif effect["kind"] in ("stunning_strike", "stunning_strike_slow", "stunning_strike_advantage",
                                    "shield", "dodge", "disengage", "help", "helped", "steady_aim", "steady_aim_lock", "ready",
                                    "reckless_attack", "open_hand_addle"):
                self.remove_effect(effect_id, "encounter_ended")
        self.record_encounter_end(actor, current["encounter_id"], current.get("template_id"),
                                  current.get("label", "遭遇战"), outcome, current["round"])

    def record_encounter_end(self, actor, encounter_id, template_id, label, outcome, rounds):
        record = {"encounter_id": encounter_id, "template_id": template_id, "label": label,
                  "outcome": outcome, "ended_at_sec": self.state["clock_sec"], "rounds": rounds}
        self.state.setdefault("completed_encounters", []).append(record)
        # Defeat already has its own public ending. A retreat would contradict it.
        summary = {"cleared": "这一波敌人已被击退。", "retreated": "你已脱离这场遭遇。"}.get(outcome, "")
        self.event("encounter_ended", actor, encounter_id=encounter_id, template_id=template_id,
                   label=label, outcome=outcome, summary=summary)

    def finish_encounter(self, actor, args):
        self.keys(args)
        current = self.state.get("encounter")
        require(current is not None and actor == self.state.get("player_id", actor)
                and actor in current["roster"], "invalid_transition")
        alive = encounter.undefeated_hostiles(self.state, current["roster"])
        self.end_encounter(actor, "retreated" if alive else "cleared")

    def spawn_encounter_actors(self, template_id):
        for person, row in self.state["encounters"][template_id].get("spawn_actors", {}).items():
            if person not in self.actors:
                self.actors[person] = _initialize_actor(_authored_actor(row))

    def enter_authored_encounter(self, actor, template_id):
        template = self.state["encounters"][template_id]
        self.spawn_encounter_actors(template_id)
        roster = template["roster"]
        # An aura can mark this encounter on the very step that opens it.
        if m24_enabled(self.state) and (marked := self.state.get("hostile_opener")) and (
                marked["actor"] == actor and set(marked["targets"]).intersection(roster)):
            del self.state["hostile_opener"]
        require(actor in roster and all(person in self.actors for person in roster)
                and encounter.hostile_roster(self.state, roster), "invalid_encounter_roster")
        alive = encounter.living_hostiles(self.state, roster)
        if not encounter.undefeated_hostiles(self.state, roster):
            self.record_encounter_end(actor, encounter.next_identifier(self.state), template_id,
                                      template["label"], "cleared", 0)
            return
        positions = [position(self.actors[person]["pos"]) for person in [actor, *alive]]
        require(len(set(positions)) == len(positions), "unavailable_landing_cell")
        if m24_enabled(self.state):
            self.refresh_guardians(initial=True)
        self.start_encounter(actor, roster, template_id=template_id, label=template["label"])

    def enter_encounter_zone(self, actor):
        if actor != self.state.get("player_id") or self.state["pending"] is not None:
            return False
        template_id = encounter.zone_template(self.state, actor)
        current = self.state.get("encounter")
        if template_id is None or current and current.get("template_id") == template_id:
            return False
        if current:
            self.finish_encounter(actor, {})
        self.enter_authored_encounter(actor, template_id)
        return self.combat()

    def mark_hostility(self, actor, targets):
        if self.combat() or not self.state.get("encounters") or actor != self.state.get("player_id"):
            return
        hostile = encounter.hostile_roster(self.state, targets)
        if self.private_dice is not None:
            # An unseen target can make an area save, but it cannot open public initiative.
            hostile = [target for target in hostile if self.visible(target)]
        if hostile:
            marked = self.state.setdefault("hostile_opener", {"actor": actor, "targets": []})
            marked["targets"] = sorted(set(marked["targets"]).union(hostile))

    def remember_unlocked_door(self):
        if not m23_enabled(self.state):
            return
        oid = milestone_door(self.state)
        known = self.state.get("public_unlocked_doors", ())
        if not oid or oid in known:
            return
        door = next((edge for edge in self.state["grid"].get("edges", ()) if edge["id"] == oid), None)
        if (door and door.get("locked") is False and not door.get("hidden")
                and not self.state["objects"].get(oid, {}).get("hidden")
                and any(visible_surface(self.state, self.grid, self.state.get("player_id"), cell)
                        for cell in door["cells"])):
            self.state["public_unlocked_doors"] = [*known, oid]

    def settle_encounters(self):
        if m24_enabled(self.state):
            self.refresh_guardians(initial=True)
        self.remember_unlocked_door()
        self.refresh_attunements()
        self.refresh_grapples()
        self.refresh_web_targets()
        if self.state["pending"] is not None:
            return
        for key, effect in list(self.effects.items()):
            if effect["kind"] == "rage":
                owner = effect["owner"]
                if self.conditions(owner) & _NO_ACTION:
                    self.remove_effect(key, "incapacitated")
                elif self.actors[owner].get("armor_category") == "heavy":
                    self.remove_effect(key, "heavy_armor")
            elif effect["kind"] == "fog_cloud" and self.state["grid"].get("strong_wind") is True:
                self.remove_effect(key, "strong_wind")
            elif effect["kind"] == "wild_shape" and self.conditions(effect["owner"]) & _NO_ACTION:
                self.end_incapacitated_effects(effect["owner"])
            elif (effect["kind"] == "sacred_weapon" and (oid := effect.get("weapon_instance_id"))
                  and not weapon_instance(self.state, effect["owner"], oid)):
                self.remove_effect(key, "weapon_left_hand")
            elif effect["kind"] == "shillelagh" and not weapon_quantity(self.actors[effect["owner"]], effect["weapon_id"]):
                self.remove_effect(key, "weapon_released")
        current = self.state.get("encounter")
        actor = self.state.get("player_id")
        pc_dead = actor in self.actors and (self.actors[actor].get("dead") or
                   encounter.companion(self.state) is not None and "dead" in self.conditions(actor))
        if pc_dead and not self.state.get("ending"):
            if current:
                self.end_encounter(actor, "defeat")
            ally = encounter.companion(self.state)
            # A lost companion's private death save cannot select a public ending.
            if ally is None or (m25_enabled(self.state) and not self.visible("ally")):
                ending = {"id": "pc_defeated", "outcome": "defeat", "title": "冒险战败",
                          "text": f"{self.name(actor)}已经阵亡。"}
            elif "dead" in self.conditions("ally"):
                ending = {"id": "party_defeated", "outcome": "defeat", "title": "全队团灭",
                          "text": f"{self.name(actor)}与{self.name('ally')}均已阵亡。"}
            else:
                ending = {"id": "companion_withdrawal", "outcome": "defeat", "title": "冒险失败",
                          "text": f"{self.name(actor)}已经阵亡，{self.name('ally')}撤离了战场。"}
            self.state["ending"] = ending
            self.event("adventure_defeated", actor, ending_id=ending["id"], summary=ending["text"])
            return
        if (current and encounter.hostile_roster(self.state, current["roster"])
                and not encounter.undefeated_hostiles(self.state, current["roster"])):
            self.end_encounter(actor, "cleared")
        elif (current and encounter.companion(self.state) is not None
              and self.actors[actor]["hp"] == 0 and self.actors[actor].get("stable")):
            self.settle_party_withdrawal(actor, current)
        elif actor in self.actors and self.actors[actor].get("stable"):
            self.settle_solo_withdrawal(actor)
        if marked := self.state.pop("hostile_opener", None):
            current = self.state.get("encounter")
            if current and current["status"] == "paused" and set(marked["targets"]).intersection(current["roster"]):
                self.resume_encounter(marked["actor"])
            else:
                template_id = encounter.local_template(self.state, marked["actor"], marked["targets"])
                if template_id is not None:
                    roster = self.state["encounters"][template_id]["roster"]
                    remaining = encounter.undefeated_hostiles(self.state, roster)
                    can_clear = not remaining and all(person in self.actors for person in roster)
                    has_engaged_hostile = (encounter.undefeated_hostiles(self.state, marked["targets"])
                                           or any(self.visible(person) for person in remaining))
                    # A finished template can settle without initiative. Keep
                    # unengaged enemies and future spawns for exploration.
                    if can_clear or has_engaged_hostile:
                        if current:
                            self.finish_encounter(marked["actor"], {})
                        self.enter_authored_encounter(marked["actor"], template_id)
        victory = self.state.get("victory")
        if (victory and actor in self.actors and not self.state.get("ending")
                and encounter.cleared(self.state, victory["require_encounter_cleared"])
                and self.state["objects"].get(victory["relic_object_id"], {}).get("holder") == actor):
            ending = {key: victory[key] for key in ("id", "title", "text", "scene")}
            self.state["ending"] = ending
            self.event("adventure_completed", actor, ending_id=ending["id"], summary=ending["text"])

    def quiet_door_rescue(self, actor, current, hostiles):
        # A visible companion can step through a doorway to tend the stable
        # player, then be forced back to the same square with neither side
        # able to engage. Only a complete, otherwise idle rotation counts.
        if (not self.combat() or self.current_actor() != actor or self.state.get("hostile_opener")
                or self.grid.hazards or self.effects or not hostiles or not self.actors["ally"]["hp"]
                or hostiles != encounter.undefeated_hostiles(self.state, current["roster"])
                or not set(hostiles).issubset(current["order"])
                or any(not self.visible(other) or self.conditions(other) & _NO_ACTION
                       for other in hostiles)):
            return False
        started = [e.actor_id for e in self.events if e.kind == "turn_started"]
        if not started or started[-1] != actor or sorted(started) != sorted(current["order"]):
            return False
        steps = [e for e in self.events if e.kind != "turn_started"]
        if len(steps) != 2 or not all(e.public and e.actor_id == "ally" and e.kind == "moved" for e in steps):
            return False
        first, last = (e.payload for e in steps)
        return (first["from_pos"] == last["to_pos"] == self.actors["ally"]["pos"]
                and first["to_pos"] == last["from_pos"]
                and any(edge.get("kind") == "door" and not edge.get("closed")
                        and first["to_pos"] in edge["cells"] for edge in self.state["grid"]["edges"]))

    def settle_party_withdrawal(self, actor, current):
        from .monster_ai import _automated_hostile

        hostiles = encounter.living_hostiles(self.state, current["roster"])
        if self.grid.lighting_enabled and not self.visible("ally"):
            # A separated companion cannot act on the player's view. Require an
            # entire quiet initiative cycle back to the player. Never decide by
            # the unseen companion's health, private saves, or recovery timer.
            if (not self.combat() or self.current_actor() != actor or self.state.get("hostile_opener")
                    or not hostiles or not set(hostiles).issubset(current["order"])
                    or hostiles != encounter.undefeated_hostiles(self.state, current["roster"])
                    or any(self.conditions(other) & _NO_ACTION for other in hostiles)
                    or self.grid.hazards or any(
                        e["kind"] in ("moonbeam", "hold_person", "fog_cloud", "web", "entangle", "grease")
                        or "ignited_by" in e for e in self.effects.values())):
                return
            started = [e.actor_id for e in self.events if e.kind == "turn_started"]
            if not started or started[-1] != actor or sorted(started) != sorted(current["order"]):
                return
            for event in self.events:
                if event.kind == "turn_started":
                    continue
                if (event.actor_id != "ally" or event.public
                        or event.kind not in ("death_save", "healed", "stable_recovered")):
                    return
        elif self.actors["ally"]["hp"] != 0 or not self.actors["ally"].get("stable"):
            if not (m25_enabled(self.state) and self.quiet_door_rescue(actor, current, hostiles)):
                self.settle_solo_withdrawal(actor)
                return
        if self.state.get("auto_monsters") and all(
            _automated_hostile(self.state, other, self.actors[other]) for other in hostiles
        ):
            for other in hostiles:
                self.actors[other]["ai_stood_down_for"] = actor
            self.end_encounter(actor, "retreated")

    def settle_solo_withdrawal(self, actor):
        from .monster_ai import standing_down

        if withdrawing := standing_down(self.state, actor):
            for other in withdrawing:
                self.actors[other]["ai_stood_down_for"] = actor
            self.end_encounter(actor, "retreated")

    def set_companion_stance(self, actor, args):
        self.keys(args, "stance")
        stance = args.get("stance")
        require(stance in COMPANION_STANCES, "invalid_companion_stance")
        reason = companion_stance_refusal(self.state, actor)
        require(reason is None, reason)
        if self.state.get("companion_stance", "balanced") != stance:
            self.state["companion_stance"] = stance
            self.events.append(AuthoritativeEvent("companion_stance_changed", actor, None, True,
                                                   f"已将战友战术姿态设为{_STANCE_NAMES[stance]}。",
                                                   {"stance": stance}))

    def grant_bardic_inspiration(self, actor, args):
        self.keys(args, "target")
        target = args.get("target")
        reason = inspiration_refusal(self.state, self.grid, actor, target)
        require(reason is None, reason)
        row = self.actors[actor]
        self.spend(actor, "bonus")
        pool = bardic_inspiration(row)
        pool["uses"] -= 1
        die = bardic_die(row)
        self.add_effect("bardic_inspiration", actor, [target], duration_sec=3600, event_target=target, die=die)
        self.event("bardic_inspiration_granted", actor, target, die=die, remaining_sec=3600, uses=pool["uses"],
                   summary=f"{self.name(actor)}授予{self.name(target)}一枚诗人激励骰。")

    def inspire_roll(self, actor, total, dc, *, other=None, public=True, kind):
        if actor != "ally" or total is None or not public or not self.visible(actor):
            return total, None
        if other in self.actors and not self.visible(other):
            return total, None
        effect_id = received_inspiration(self.state, actor)
        if effect_id is None:
            return total, None
        size = self.effects[effect_id]["die"]
        if not 1 <= dc - total <= size:
            return total, None
        roll = self.dice.dice(f"1d{size}")
        self.remove_effect(effect_id, "rolled")
        after = total + roll.total
        self.event("bardic_inspiration_used", actor, other, rolls=[roll], before_total=total, die_roll=roll.total,
                   after_total=after, outcome="success" if after >= dc else "failure", test_kind=kind,
                   summary=f"{self.name(actor)}以诗人激励加掷 {roll.total}，检定总值为 {after}。")
        return after, roll.total

    def help(self, actor, args):
        self.keys(args, "target")
        target = args.get("target")
        reason = help_refusal(self.state, self.grid, actor, target)
        require(reason is None, reason)
        self.spend(actor, "action")
        if existing := next((key for key, effect in self.effects.items()
                             if effect["kind"] == "helped" and effect["owner"] == actor), None):
            self.remove_effect(existing, "replaced")
        self.add_effect("helped", actor, [target], event_target=target, turn_boundary=[actor, "start"])
        self.event("help_granted", actor, target, summary=f"{self.name(actor)}干扰{self.name(target)}，为队友创造攻击机会。")

    def stabilize(self, actor, args):
        self.keys(args, "target")
        target = args.get("target")
        reason = stabilize_refusal(self.state, self.grid, actor, target)
        require(reason is None, reason)
        self.spend(actor, "action")
        _, total, rolls = self.ability_check_roll(actor, "wis", self.skill_modifier(actor, "wis", "medicine"))
        success = total >= 10
        self.event("stabilize_check", actor, target, rolls=rolls, dc=10, success=success, ability="wis",
                   skill="medicine", **self.jack_roll_details(actor, "medicine"),
                   summary=f"{self.name(actor)}对{self.name(target)}进行医药检定。")
        if success:
            row = self.actors[target]
            row["stable"] = True
            row.pop("death_successes", None)
            row.pop("death_failures", None)
            self.schedule_stable_recovery(target)
            self.event("stabilized", actor, target, summary=f"{self.name(target)}的伤势已经稳定。")

    def advance_rescue(self, actor, args):
        self.keys(args)
        reason = rescue_refusal(self.state, actor)
        require(reason is None, reason)
        if encounter.status(self.state) == "paused":
            self.resume_encounter(actor)
        if self.combat():
            if self.current_actor() == actor:
                self.end_turn(actor, {})
            return
        from .monster_ai import rescue_command

        party = (actor, "ally")
        # Resolve a single exploration interval. A burning floor or active
        # beam must not be skipped when the patient is already stable.
        for member in party:
            self.resume(self.moving_area_entries({member: None}, None, end=True))
            if self.state.get("pending"):
                return
            self.oil_hazard(member)
        self.explore_seconds(6, rescue=True)
        for member in party:
            self.ember_hazard(member)
        command = rescue_command(self, "ally", actor)
        if command is not None and command.kind == "move":
            self.resume({"kind": "move", "actor": "ally", "path": command.args["path"], "processed": [],
                         "exploration": True, "following": True})
            command = rescue_command(self, "ally", actor)
        if command is not None and command.kind != "move":
            self.execute(command)
        for member in party:
            self.death_save(member)
        if self.actors[actor]["hp"] != 0 or "dead" in self.conditions(actor):
            return
        # A lost companion's injuries or wake time cannot change the public clock.
        survivors = [member for member in party if self.visible(member) and "dead" not in self.conditions(member)]
        if self.state.get("encounter") or self.state.get("hostile_opener") or self.state.get("pending"):
            return
        # As in solo exploration, dormant automated foes stand down after
        # stabilization. Never mark an encounter cleared or bypass a live turn.
        disengaged = [key for key, row in self.actors.items() if row.get("ai_stood_down_for") == actor
                      or self.state.get("auto_monsters") and row.get("ai")]
        if all(self.actors[member]["hp"] > 0 or self.actors[member].get("stable") for member in survivors) and all(
            rest_site_refusal(self.state, self.grid, member, disengaged=disengaged) is None
            and not self.moving_area_entries({member: None}, None, end=True) for member in survivors
        ):
            downed = [member for member in survivors if self.actors[member]["hp"] == 0]
            for member in downed:
                if "stable_recover_at_sec" not in self.actors[member]:
                    self.schedule_stable_recovery(member)
            wake = min(self.actors[member]["stable_recover_at_sec"] for member in downed)
            self.explore_seconds(max(0, wake - self.state["clock_sec"]))

    def advance_dying_player(self, actor):
        # Preserve turn-end hazards and run the normal start-of-turn death save once.
        if self.end_turn_moonbeam(actor, dying=True):
            return
        self.finish_dying_turn(actor)

    def finish_dying_turn(self, actor):
        self._turn_boundary(actor, "end")
        if "dead" not in self.conditions(actor):
            self.advance_clock(6)
            self.state["turn_id"] += 1
            self._turn_boundary(actor, "start")
            self.actors[actor]["resources"]["movement_ft"] = self.speed(actor)
            # The player can fall again after recovering from a retreat. Apply the
            # same stand-down rule only at a real stabilization, never on load.
            if self.actors[actor].get("stable") and self.state.get("auto_monsters"):
                for other in encounter.living_hostiles(self.state, self.actors):
                    if self.actors[other].get("ai"):
                        self.actors[other]["ai_stood_down_for"] = actor

    def end_turn(self, actor, args):
        self.keys(args)
        if can_roll_death_save(self.state, actor):
            self.advance_dying_player(actor)
            return
        self.active(actor)
        if self.end_turn_moonbeam(actor, dying=False):
            return
        self.finish_turn(actor)

    def finish_turn(self, actor):
        self._turn_boundary(actor, "end")
        self.settle_encounters()
        if not self.combat():
            return
        encounter = self.state["encounter"]
        encounter["index"] += 1
        if encounter["index"] == len(encounter["order"]):
            encounter["index"] = 0
            encounter["round"] += 1
            self.advance_clock(6)
        self.state["turn_id"] += 1
        next_actor = self.current_actor()
        self._turn_boundary(next_actor, "start")
        dead = "dead" in self.conditions(next_actor)
        self.event("turn_started", next_actor, round=encounter["round"],
                   public=not dead, summary="" if dead else f"轮到{self.name(next_actor)}行动。")

    def _turn_boundary(self, actor, phase, *, reset_resources=True):
        if phase == "end":
            self.actors[actor].pop("m24_dashes", None)
            self.actors[actor].pop("attack_action", None)
            if m27_enabled(self.state):
                self.actors[actor].pop("light_trigger_turn", None)
                self.actors[actor].pop("light_triggers", None)
            self.actors[actor]["resources"].pop("extra_action", None)
            self.oil_hazard(actor)
            self.grease_entry(actor, trigger="turn_end")
            self.expire_oil(at_turn_end=True)
            self.expire_burning_web(at_turn_end=True)
            rage = effect_key(self.state, actor, "rage", owner=True)
            if rage and not rage_maintained(self.state, self.effects[rage]):
                self.remove_effect(rage, "not_maintained")
        for effect_id, effect in list(self.effects.items()):
            if effect.get("turn_boundary") == [actor, phase]:
                if effect["kind"] in ("ghoul_claw", "haste_lethargy") and effect["applied_turn"] == self.state["turn_id"]:
                    continue
                if effect["kind"] == "vicious_mockery" and phase == "start":
                    effect["turn_boundary"] = [actor, "end"]
                elif effect["kind"] == "guiding_bolt" and phase == "start":
                    # The first initiative turn can reuse the action window of the opener.
                    if reset_resources or self.state["turn_id"] + 2 != effect["exploration_expiry_turn"]:
                        effect["turn_boundary"] = [actor, "end"]
                elif (effect["kind"] == "ray_of_frost" or effect["kind"] in _MASTERY_EFFECTS) and (
                    effect["cast_turn"] == self.state["turn_id"]
                ):
                    # Winning initiative can reuse the exploration opener's turn.
                    continue
                else:
                    self.remove_effect(effect_id, "turn_boundary")
            elif (phase == "end" and effect["kind"] == "starry_wisp" and actor == effect["owner"]
                  and self.state["turn_id"] > effect["cast_turn"]):
                self.remove_effect(effect_id, "turn_boundary")
            elif phase == "end" and effect["kind"] == "hold_person" and actor in effect["targets"]:
                if self.spell_save(actor, "wis", effect, **({"spell_id": "hold_person"}
                                                            if self.grid.lighting_enabled else {})):
                    effect["targets"].remove(actor)
                    if not effect["targets"]:
                        self.remove_effect(effect_id, "save")
        if phase == "start":
            if reset_resources:
                # A bound actor may spend its action escaping and then use its remaining movement.
                bound = (self.effect_on(actor, "web") or self.effect_on(actor, "entangle")
                         or m25_enabled(self.state) and self.effect_on(actor, "hypnotic_pattern"))
                allowance = movement_allowance(self.state, actor) if bound else self.speed(actor)
                self.actors[actor]["resources"] = _new_resources(allowance)
            self.death_save(actor)
            self.ember_hazard(actor)
            self.burning_web_damage(actor)
            self.web_entry(actor)

    def wait(self, actor, args):
        self.keys(args, "seconds")
        seconds = args.get("seconds")
        require(self.state["mode"] == "exploration" and type(seconds) is int and 0 < seconds <= 86400, "invalid_wait")
        if encounter.companion(self.state) is not None:
            require(self.actors[actor]["hp"] > 0, "incapacitated")
        elapsed = self.explore_seconds(seconds, stop_on_aid=True)
        summary = f"等待在 {elapsed} 秒后中断。" if elapsed < seconds else ""
        self.event("time_advanced", actor, seconds=elapsed, summary=summary)

    def recover_consciousness(self, actor, args):
        self.keys(args)
        reason = stable_recovery_refusal(self.state, self.grid, actor)
        require(reason is None, reason)
        self.settle_solo_withdrawal(actor)
        row = self.actors[actor]
        if "stable_recover_at_sec" not in row:
            self.schedule_stable_recovery(actor)
        remaining = max(0, row["stable_recover_at_sec"] - self.state["clock_sec"])
        if remaining:
            self.explore_seconds(remaining)
        self.heal(actor, actor, 1, kind="stable_recovered", seconds=remaining)
        row["resources"]["movement_ft"] = self.speed(actor)

    def schedule_stable_recovery(self, actor):
        hours = self.roller(actor).dice("1d4").total
        self.actors[actor]["stable_recover_at_sec"] = self.state["clock_sec"] + 3600 * hours

    def explore_seconds(self, seconds, *, refresh=True, rescue=False, stop_on_aid=False):
        start = self.state["clock_sec"]
        previous_tick = start // 6
        until = start + seconds
        for actor, row in self.actors.items():
            cell = row.get("pos")
            if cell is not None and (fire := burning_web_at(self.state, cell)) and fire["expires_at_sec"] <= until:
                self.burning_web_damage(actor)
        # Aid can drop a resting character to zero. Resolve each expiration
        # at its own clock boundary, then process any subsequent death saves.
        if m26_enabled(self.state):
            deadlines = {effect["expires_at_sec"] for effect in self.effects.values()
                         if effect["kind"] == "aid" and self.state["clock_sec"] < effect["expires_at_sec"] < until}
            pc = self.state.get("player_id")
            for deadline in sorted(deadlines):
                active = stop_on_aid and pc in self.actors and self.actors[pc]["hp"] > 0
                self.explore_until(deadline, rescue)
                if active and self.actors[pc]["hp"] == 0:
                    # Preserve manual rescue/death saves. The companion cannot
                    # collect a full rest when the party stopped partway.
                    if self.rest_interruptions is not None:
                        self.rest_interruptions.update((pc, "ally"))
                    until = deadline
                    break
        if not seconds or self.state["clock_sec"] < until:
            self.explore_until(until, rescue)
        ticks = self.state["clock_sec"] // 6 - previous_tick
        if ticks and encounter.status(self.state) != "paused":
            # An actual exploration interval can start a fresh action window. A
            # paused encounter keeps its initiative phase and reaction resources.
            self.state["turn_id"] += ticks
            for effect_id, effect in list(self.effects.items()):
                if ((effect["kind"] in ("guiding_bolt", "vicious_mockery", "starry_wisp", "ray_of_frost")
                     or effect["kind"] in _MASTERY_EFFECTS)
                        and effect["exploration_expiry_turn"] <= self.state["turn_id"]):
                    self.remove_effect(effect_id, "turn_boundary")
            if refresh:
                for person, row in self.actors.items():
                    row["resources"] = _new_resources(self.speed(person))
        return self.state["clock_sec"] - start

    def explore_until(self, until, rescue):
        start = self.state["clock_sec"]
        previous_tick = start // 6
        # A long wait, march or rest cannot freeze a dying companion. In
        # explicit rescue the companion acts before the two death saves.
        ally = encounter.companion(self.state)
        if ally is not None and not rescue and not self.state.get("encounter"):
            tick = (previous_tick + 1) * 6
            # An unseen death-save sequence lasts at most five rolls. Split
            # those same clock boundaries even for a healthy lost companion,
            # or public summon expirations can change order and disclose it.
            split = (self.grid.lighting_enabled or m26_enabled(self.state)) and not self.visible("ally")
            while tick <= until and (
                split and tick <= (previous_tick + 5) * 6
                or ally["hp"] == 0 and ally.get("death_saves")
                and not ally.get("stable") and "dead" not in self.conditions("ally")
            ):
                # A fall caused by Aid expiring on this tick starts saves on the next one.
                was_downed = ally["hp"] == 0
                self.advance_clock(tick - self.state["clock_sec"])
                if was_downed or not m26_enabled(self.state):
                    self.death_save("ally")
                tick += 6
        if start == until or self.state["clock_sec"] < until:
            self.advance_clock(until - self.state["clock_sec"])

    def advance_clock(self, seconds):
        self.refresh_attunements()
        before = self.state["clock_sec"]
        self.state["clock_sec"] += seconds
        if m26_enabled(self.state):
            self.recharge_wands(before)
        self.expire_oil()
        self.expire_burning_web()
        for effect_id, effect in list(self.effects.items()):
            if effect["kind"] != "oil" and effect.get("expires_at_sec", self.state["clock_sec"] + 1) <= self.state["clock_sec"]:
                self.remove_effect(effect_id, "expired")
        if m25_enabled(self.state) and not self.state.get("encounter"):
            for effect_id, effect in list(self.effects.items()):
                if effect["kind"] == "haste_lethargy" and self.state["clock_sec"] >= effect["applied_at_sec"] + 6:
                    self.remove_effect(effect_id, "expired")
        self.expire_hand()
        for summon_id, summon in list(self.state["summons"].items()):
            if summon.get("kind") != "mage_hand" and summon["expires_at_sec"] <= self.state["clock_sec"]:
                self.remove_summon(summon_id, "expired")

        if encounter.companion(self.state) is not None:
            for member in (self.state.get("player_id"), "ally"):
                row = self.actors[member]
                wake = row.get("stable_recover_at_sec")
                if (row.get("stable") and row["hp"] == 0 and wake is not None
                        and wake <= self.state["clock_sec"] and "dead" not in self.conditions(member)):
                    self.heal(member, member, 1, kind="stable_recovered")
        self.refresh_attunements()

    def recharge_wands(self, before):
        meta = self.state["meta"]
        first, interval = meta.get("first_dawn_sec"), meta.get("dawn_interval_sec")
        if type(first) is not int or type(interval) is not int or interval <= 0:
            return
        def dawns_at(clock):
            return max(0, 1 + (clock - first) // interval)

        crossed = dawns_at(self.state["clock_sec"]) - dawns_at(before)
        player = self.state.get("player_id")
        for item_id, obj in sorted(self.state["objects"].items()):
            if not _valid_wand(obj) or not obj.get("recharges_at_dawn"):
                continue
            held = obj.get("holder") == player and not obj.get("hidden")
            for _ in range(crossed):
                if obj["charges"] >= obj["max_charges"]:
                    break
                roll = self.roller(private=not held).dice("1d6+1")
                restored = min(roll.total, obj["max_charges"] - obj["charges"])
                obj["charges"] += restored
                self.event("wand_recharged", player if held else None, public=held, rolls=[roll], item_id=item_id,
                           restored=restored, charges_left=obj["charges"], wand_of_magic_missiles=True,
                           summary=f"破晓时魔杖恢复 {restored} 点充能。")

    def refresh_attunements(self):
        if not m22_enabled(self.state):
            return
        clock = self.state["clock_sec"]
        for oid, obj in self.state["objects"].items():
            owner = obj.get("attuned_to")
            if owner is None:
                continue
            row = self.actors.get(owner)
            origin = row.get("pos") if row else None
            holder_id = obj.get("holder")
            holder = self.actors.get(holder_id) or self.state["summons"].get(holder_id, {})
            dest = origin if obj.get("holder") == owner else (holder.get("pos") or obj.get("pos"))
            reason = None
            if row is None or "dead" in self.conditions(owner):
                reason = "death"
            elif not meets_attunement_requirement(row, obj):
                reason = "prerequisite_lost"
            elif origin is not None and dest is not None and distance_ft(origin, dest) > 100:
                separated_at = obj.setdefault("attunement_separated_since_sec", clock)
                if clock - separated_at >= 86400:
                    reason = "separation"
            else:
                obj.pop("attunement_separated_since_sec", None)
            if reason is not None:
                obj["attuned_to"] = None
                obj.pop("attunement_separated_since_sec", None)
                self.event("item_unattuned", owner, object_id=oid, equipment_id=obj["equipment_id"], reason=reason,
                           public=owner == self.state.get("player_id"),
                           summary=f"{obj['name']}的同调已解除。")

    def muffle_illusion(self, caster):
        effect = owned_effect(self.state, caster, "minor_illusion")
        if effect is None or not self.grid.silence_cells:
            return
        for actor in tuple(effect["observers"]):
            origin = self.actors[actor].get("pos")
            if actor != caster and (origin is None or not self.grid.sound_path(origin, effect["pos"])):
                effect["observers"].pop(actor)
        if (self.events and self.events[-1].kind == "illusion_created"
                and silenced_at(self.state, effect["pos"])):
            self.events[-1] = replace(self.events[-1], summary="幻象的声音被沉默术压住了。")

    def illusion_on_move(self, actor):
        module = _optional_rules("minor_illusion")
        if module is None:
            return
        muffled = []
        if m26_enabled(self.state) and self.grid.silence_cells:
            origin = self.actors[actor]["pos"]
            muffled = [effect for effect in self.effects.values() if effect["kind"] == "minor_illusion"
                       and effect["form"] == "sound" and actor not in effect["observers"]
                       and not self.grid.sound_path(origin, effect["pos"])]
        module.on_move(self, actor)
        for effect in muffled:
            effect["observers"].pop(actor, None)

    def expire_hand(self):
        if any(summon.get("kind") == "mage_hand" for summon in self.state["summons"].values()):
            module = _mage_hand()
            # The draft cursor may have advanced before a move caused by an attack.
            self.state["rng_cursor"] = self.dice.cursor
            self.adopt(module.expire(self.state, _HandServices(self.rules)))

    def add_effect(self, kind, actor, targets, *, concentration=False, duration_sec=None,
                   event_target=None, public=True, **details):
        event_number = self.state["event_seq"] + 1
        if (self.private_area_active or self.private_dice is not None) and (
            not public or not self.visible(actor) or event_target in self.actors and not self.visible(event_target)
        ):
            event_number = self.state.get("private_area_seq", 0) - 1
        effect_id = f"{kind}:{actor}:{event_number}"
        if concentration:
            self.actors[actor]["concentration"] = effect_id
        effect = {"kind": kind, "owner": actor, "targets": list(targets), "concentration": concentration, **details}
        if m23_enabled(self.state) and (actor, kind) in self.cast_levels:
            effect["cast_level"] = self.cast_levels[actor, kind]
        if duration_sec is not None:
            effect["expires_at_sec"] = self.state["clock_sec"] + duration_sec
        self.effects[effect_id] = effect
        cast_facts = ({"cast_id": effect["cast_id"], "spell_id": kind}
                      if m26_enabled(self.state) and kind in _M26_SPELLS and effect.get("cast_id") else {})
        self.event("effect_started", actor, event_target, public=public,
                   effect_id=effect_id, effect=kind, targets=list(targets), **cast_facts)
        return effect_id

    def effect_on(self, actor, kind):
        return any(effect["kind"] == kind and actor in effect["targets"] for effect in self.effects.values())

    def reveal(self, actor, reason, *, public=True):
        for effect_id, effect in list(self.effects.items()):
            if effect["kind"] == "hidden" and effect["owner"] == actor:
                self.remove_effect(effect_id, reason, public=public)

    def refresh_hidden(self):
        for effect_id, effect in list(self.effects.items()):
            if effect["kind"] != "hidden":
                continue
            actor = effect["owner"]
            origin = self.actors[actor]["pos"]
            if origin is None:
                continue
            for other, row in _enemy_observers(self.state, actor):
                if (other == "ally" and encounter.companion(self.state) is not None
                        or self.grid.lighting_enabled and self.actors[actor].get("team") == "party"
                        and not self.visible(other)):
                    continue
                conditions = self.conditions(other)
                sensing = blindsight_reaches(self.state, self.grid, other, row["pos"], origin)
                seeing = visible_cell(self.state, self.grid, other, origin)
                if conditions & _NO_ACTION or not (sensing or seeing):
                    continue
                if any(effect_key(self.state, actor, light) is not None for light in ("faerie_fire", "starry_wisp")):
                    self.remove_effect(effect_id, "detected")
                    break
                passive = row.get("passive_perception")
                if passive is None:
                    passive = 10 + self.skill_modifier(other, "wis", "perception")
                passive += int(magic_item_active(self.state, other, "stone_of_good_luck"))
                if (hex_check_disadvantage(self.state, other, "wis")
                        or not sensing and (position(origin) in self.grid.lightly_obscured
                                            or dim_perception(self.state, self.grid, other, origin))):
                    passive -= 5
                if passive >= effect["detection_dc"]:
                    self.remove_effect(effect_id, "detected")
                    break

    def remove_effect(self, effect_id, reason, *, public=True):
        effect = self.effects.get(effect_id)
        if effect is None:
            return
        target = effect["targets"][0] if effect["kind"] in (
            "longstrider", "ray_of_frost", "stunning_strike_slow", "haste", "weapon_slow",
        ) else None
        before_speed = movement_allowance(self.state, target) if target is not None else 0
        speeds = self.guardian_speeds() if effect["kind"] == "spirit_guardians" else {}
        del self.effects[effect_id]
        if tags := self.state.get("scene_tags"):
            self.state["scene_tags"] = [tag for tag in tags if tag["effect_id"] != effect_id]
        self.adjust_movement_budget(speeds)
        if target is not None:
            # Keep any already-spent movement so a later refresh cannot grant it again.
            if effect["kind"] == "haste":
                self.adjust_movement_budget({target: before_speed})
                self.apply_haste_lethargy(target, effect, reason)
            else:
                self.actors[target]["resources"]["movement_ft"] += movement_allowance(self.state, target) - before_speed
        if effect["kind"] in ("grease", "web", "fog_cloud", "entangle") or effect["kind"] in _M26_AREAS:
            self.grid = tactical_grid(self.state)
        if effect["kind"] == "aid" and m26_enabled(self.state):
            for beneficiary in effect["targets"]:
                self.sync_aid(beneficiary, reason, cast_id=effect.get("cast_id"))
        owner = effect["owner"]
        if self.actors[owner].get("concentration") == effect_id:
            del self.actors[owner]["concentration"]
        for summon_id, summon in list(self.state["summons"].items()):
            if summon.get("concentration") == effect_id:
                self.remove_summon(summon_id, reason)
        kind = effect["kind"]
        target = effect["targets"][0] if kind in ("guiding_bolt", "turn_undead", "grapple", "longstrider", "helped",
                                                   "haste", "haste_lethargy", "aid") or kind in _MASTERY_EFFECTS else None
        if kind == "hypnotic_pattern":
            if "pattern_parent" in effect:
                target = effect["targets"][0]
            else:
                for key, child in list(self.effects.items()):
                    if child.get("pattern_parent") == effect_id:
                        self.remove_effect(key, reason, public=public)
        if self.private_dice is not None and effect_id.rsplit(":", 1)[-1].startswith("-"):
            public = False
        cast_facts = ({"cast_id": effect["cast_id"], "spell_id": kind}
                      if m26_enabled(self.state) and kind in _M26_SPELLS and effect.get("cast_id") else {})
        self.event("effect_ended", owner, target, public=public, effect_id=effect_id, effect=kind,
                   reason=reason, **cast_facts)
        if kind == "helped" and reason != "attack_roll":
            self.event("help_expired", owner, target, public=public, reason=reason)
        if kind == "turn_undead":
            self.event("undead_turn_ended", owner, target, reason=reason,
                       summary=f"{self.name(target)}身上的驱散效果结束了。")
        elif kind == "grapple":
            self.event("grapple_ended", owner, target, reason=reason,
                       summary=f"{self.name(target)}脱离了{self.name(owner)}的擒抱。")
        elif kind == "hidden":
            self.event("hidden_ended", owner, public=public, reason=reason, summary=f"{self.name(owner)}结束了隐匿。")
        elif kind == "ready" and reason != "used":
            self.event("ready_expired", owner, reason=reason, summary=f"{self.name(owner)}的预备动作结束了。")
        elif kind == "rage":
            self.event("rage_ended", owner, reason=reason, uses=self.actors[owner]["features"]["rage"]["uses"],
                       summary=f"{self.name(owner)}的狂暴结束了。")
        elif kind == "innate_sorcery":
            self.event("innate_sorcery_ended", owner, reason=reason, remaining_sec=0, dc_bonus=0,
                       uses=self.actors[owner]["features"]["innate_sorcery"]["uses"],
                       summary=f"{self.name(owner)}的天生魔力结束了。")
        elif kind == "fog_cloud":
            self.event("fog_cloud_ended", owner, reason=reason, spell_id=kind,
                       slot_level=effect["slot_level"], radius_ft=effect["radius_ft"], summary="云雾散去了。")
        elif kind == "sacred_weapon":
            self.event("sacred_weapon_ended", owner, reason=reason, weapon_id=effect["weapon_id"],
                       attack_bonus=effect["attack_bonus"], duration_sec=600,
                       summary=f"{effect['weapon_name']}的圣化效果结束了。")
        elif kind == "wild_shape":
            self.restore_wild_shape(owner, effect, reason)
        elif kind == "shillelagh":
            self.event("shillelagh_ended", owner, public=public, reason=reason, spell_id=kind,
                       weapon_id=effect["weapon_id"], summary=f"{self.name(owner)}的橡棍术结束了。")

    def remove_condition(self, actor, target, condition, source_feature, **details):
        row = self.actors[target]
        if condition in row["conditions"]:
            row["conditions"] = [value for value in row["conditions"] if value != condition]
        for key, effect in list(self.effects.items()):
            if target not in effect["targets"]:
                continue
            conditions = effect_conditions(effect, target)
            if condition not in conditions:
                continue
            if len(conditions) == 1:
                if len(effect["targets"]) == 1:
                    self.remove_effect(key, "condition_removed")
                else:
                    effect["targets"].remove(target)
            else:
                effect.setdefault("removed_conditions", {}).setdefault(target, []).append(condition)
        self.event("condition_removed", actor, target, condition=condition, source_feature=source_feature, **details,
                   summary=f"{self.name(target)}的{_RESTORED_CONDITION_NAMES[condition]}状态已解除。")

    def drop_concentration(self, actor, args):
        self.keys(args, *("spell_id",) if m25_enabled(self.state) else ())
        if "spell_id" in args:
            key = self.actors[actor].get("concentration")
            require(key in self.effects and self.effects[key]["kind"] == args["spell_id"], "no_concentration")
        self.end_concentration(actor, "voluntary")

    def end_concentration(self, actor, reason):
        if effect_id := self.actors[actor].get("concentration"):
            self.remove_effect(effect_id, reason)

    def end_incapacitated_effects(self, actor):
        if not self.conditions(actor) & _NO_ACTION:
            return
        self.actors[actor].pop("attack_action", None)
        self.refresh_grapples()
        self.end_concentration(actor, "incapacitated")
        for effect_id, effect in list(self.effects.items()):
            if effect["kind"] in ("turn_undead", "ready", "rage", "wild_shape") and effect["owner"] == actor:
                self.remove_effect(effect_id, "caster_incapacitated")

    def remove_summon(self, summon_id, reason):
        summon = self.state["summons"].pop(summon_id)
        for item in self.state["objects"].values():
            if item.get("holder") == summon_id:
                item.update(holder=summon.get("zone"), pos=summon["pos"], zone=summon.get("zone"))
        summary = "灵体武器消散了。" if summon.get("kind") == "spiritual_weapon" else ""
        self.event("summon_ended", summon["owner"], reason=reason, summon_id=summon_id, summary=summary,
                   public=not self.grid.lighting_enabled or summon["owner"] == self.state.get("player_id")
                   or self.cell_known_to_player(summon["pos"]))

    def rest_eligible(self, actor, *, short=True):
        reason = rest_refusal(self.state, self.grid, actor, short=short, public_only=m22_enabled(self.state))
        require(reason is None, reason)

    def level_up(self, actor, args):
        self.keys(args, "feat_id", "ability_increases", "target_level")
        target_level = args.get("target_level", 4)
        require(type(target_level) is int and target_level in (4, 5), "invalid_target_level")
        if target_level == 5:
            self.keys(args, "target_level")
            reason = level_up_refusal(self.state, self.grid, actor, 5)
            require(reason is None, reason)
            self.level_five(actor)
            return
        reason = level_up_refusal(self.state, self.grid, actor)
        require(reason is None, reason)
        feat = args.get("feat_id")
        require(isinstance(feat, str) and feat in LEVEL_FOUR_FEATS, "invalid_feat")
        row = self.actors[actor]
        base_abilities = row.get("normal_abilities", row["abilities"])
        if feat == "ability_score_improvement":
            increases = args.get("ability_increases")
            require(isinstance(increases, dict) and increases.keys() <= ABILITIES
                    and all(type(value) is int and 1 <= value <= 2 for value in increases.values())
                    and sum(increases.values()) == 2, "invalid_ability_increases")
            require(all(base_abilities.get(key, 10) + value <= 20 for key, value in increases.items()),
                    "ability_score_limit")
        else:
            require("ability_increases" not in args, "unexpected_arguments")
            increases = {}

        hp_gain = self.advance_to_four(actor, increases)
        row.setdefault("feats", []).append(feat)
        self.state["meta"] = {**(self.state.get("meta") or {}), "m22_rules": True}
        self.event("level_up", actor, level=4, feat_id=feat, hp_gain=hp_gain,
                   ability_increases=increases, summary=f"{self.name(actor)}升至4级，获得{LEVEL_FOUR_FEATS[feat]['name']}。")

    def advance_to_four(self, actor, increases, *, companion=False):
        row = self.actors[actor]
        class_id = advancement_class(row)
        base_abilities = row.get("normal_abilities", row["abilities"])
        hp_gain = level_four_hp_delta(row, increases)
        before = deepcopy(row)
        row["level"] = 4
        row["class_id"] = class_id
        row["normal_max_hp"] = row.get("normal_max_hp", row["max_hp"]) + hp_gain
        if m26_enabled(self.state):
            row["max_hp"] = effective_max_hp(row)
        else:
            row["max_hp"] += hp_gain
        if not companion or row["hp"] > 0:
            row["hp"] = min(row["max_hp"], row["hp"] + hp_gain)
        row.setdefault("hit_die", CLASSES[class_id]["hit_die"])
        dice = hit_dice_view(before)
        row["max_hit_dice"] = (dice["max"] if dice else 3) + 1
        row["hit_dice"] = (dice["current"] if dice else 3) + 1
        row["normal_abilities"] = {**base_abilities, **{key: base_abilities.get(key, 10) + value
                                                       for key, value in increases.items()}}
        for key, value in increases.items():
            row["abilities"][key] = row["abilities"].get(key, 10) + value
        self.update_level_four_modifiers(actor, before)
        if m27_enabled(self.state) and not companion:
            _fill_weapon_mastery(self.state, actor)

        if class_id in ("bard", "cleric", "druid", "sorcerer", "wizard"):
            maximum = row["max_slots"].get("2", 0)
            row["max_slots"]["2"] = max(maximum, 3)
            row["slots"]["2"] = row["slots"].get("2", 0) + max(0, 3 - maximum)
        if not companion and class_id in LEVEL_FOUR_SPELLS:
            row["spells"] = list(dict.fromkeys((*row.get("spells", ()), *LEVEL_FOUR_SPELLS[class_id])))
        if class_id in LEVEL_FOUR_POOL_GAINS:
            pool_id, gain = LEVEL_FOUR_POOL_GAINS[class_id]
            pool = row["features"][pool_id]
            pool["max_uses"] += gain
            pool["uses"] += gain
            if pool_id == "second_wind" and "fighter_level" in pool:
                pool["fighter_level"] = 4
        if class_id == "bard":
            pool = bardic_inspiration(row)
            maximum = max(1, self.modifier(actor, "cha"))
            pool["uses"] = min(maximum, pool["uses"] + max(0, maximum - pool["max_uses"]))
            pool["max_uses"] = maximum
        if class_id == "monk":
            row["traits"] = list(dict.fromkeys((*row.get("traits", ()), "slow_fall")))
        return hp_gain

    def level_five(self, actor):
        row = self.actors[actor]
        class_id = advancement_class(row)
        before_speed = movement_allowance(self.state, actor)
        hp_gain = level_four_hp_delta(row, {})
        pb_gain = 3 - self.proficiency(actor)
        row.update(level=5, class_id=class_id, proficiency_bonus=3)
        normal = row.get("normal_max_hp", row["max_hp"])
        row["max_hp"] += hp_gain
        row["normal_max_hp"] = normal + hp_gain if m24_enabled(self.state) else row["max_hp"]
        if m26_enabled(self.state):
            row["max_hp"] = effective_max_hp(row)
        row["hp"] = min(row["max_hp"], row["hp"] + hp_gain)
        dice = hit_dice_view(row)
        row.update(hit_die=CLASSES[class_id]["hit_die"], max_hit_dice=5,
                   hit_dice=(dice["current"] if dice else 4) + 1)
        for profile in row.get("attacks", ()):
            weapon = profile["id"].split(":", 1)[0]
            if weapon in self.rules.weapons and weapon != "unarmed":
                profile["attack_bonus"] += pb_gain
        for ability in row.get("save_modifiers", {}).keys() & set(row.get("save_proficiencies", ())):
            row["save_modifiers"][ability] += pb_gain
        if "perception" in row.get("skill_proficiencies", ()) and "passive_perception" in row:
            row["passive_perception"] += pb_gain * (2 if "perception" in row.get("skill_expertise", ()) else 1)
        if class_id in ("paladin", "ranger"):
            self.increase_slot_capacity(row, {"1": 4, "2": 2})
        elif class_id == "warlock":
            row["slots"]["3"] = row["slots"].pop("2", 0)
            row["max_slots"]["3"] = row["max_slots"].pop("2", 2)
        elif class_id in LEVEL_FIVE_SPELLS:
            self.increase_slot_capacity(row, {"1": 4, "2": 3, "3": 2})
        added = LEVEL_FIVE_SPELLS.get(class_id, ())
        if m24_enabled(self.state):
            added += M24_LEVEL_FIVE_SPELLS.get(class_id, ())
        if m25_enabled(self.state):
            added += M25_LEVEL_FIVE_SPELLS.get(class_id, ())
            if "revivify" in added and "revivify_diamond" not in self.state["objects"]:
                self.state["objects"]["revivify_diamond"] = {
                    "equipment_id": "revivify_diamond", "name": "300 gp 钻石",
                    "holder": actor, "pos": None, "zone": None,
                }
        if m26_enabled(self.state):
            added += M26_LEVEL_FIVE_SPELLS.get(class_id, ())
        if added:
            row["spells"] = list(dict.fromkeys((*row.get("spells", ()), *added)))
        self.level_five_class_features(row, class_id)
        self.state["meta"] = {**(self.state.get("meta") or {}), "m23_rules": True}
        row["resources"]["movement_ft"] += movement_allowance(self.state, actor) - before_speed
        self.event("level_up", actor, level=5, hp_gain=hp_gain, proficiency_bonus=3,
                   summary=f"{self.name(actor)}升至5级，熟练加值提升至+3。")
        ally = "ally"
        companion = encounter.companion(self.state)
        if (m24_enabled(self.state) and companion is not None and companion.get("level") == 3
                and "dead" not in self.conditions(ally)):
            ability = PRIMARY_ABILITIES[advancement_class(self.actors[ally])]
            gain = self.advance_to_four(ally, {ability: 2}, companion=True)
            self.event("companion_level_up", ally, level=4, hp_gain=gain, ability_increases={ability: 2},
                       summary=f"{self.name(ally)}随队升至4级。")

    @staticmethod
    def increase_slot_capacity(row, capacities):
        for rank, capacity in capacities.items():
            maximum = row["max_slots"].get(rank, 0)
            if capacity > maximum:
                row["max_slots"][rank] = capacity
                row["slots"][rank] = row["slots"].get(rank, 0) + capacity - maximum

    @staticmethod
    def level_five_class_features(row, class_id):
        features = row.get("features", {})
        gains = {"paladin": ("lay_on_hands", 5), "ranger": ("favored_enemy", 1),
                 "monk": ("monks_focus", 1), "sorcerer": ("sorcery_points", 1)}
        if class_id in gains:
            pool, gain = gains[class_id]
            features[pool]["max_uses"] += gain
            features[pool]["uses"] += gain
        if class_id == "fighter" and "second_wind" in features:
            features["second_wind"]["fighter_level"] = 5
        if class_id == "wizard" and "arcane_recovery" in features:
            features["arcane_recovery"].update(wizard_level=5, max_slot_level_sum=3)
        if class_id == "bard":
            features["bardic_inspiration"]["recharge"] = "short_rest"
        if class_id == "barbarian":
            row["traits"] = list(dict.fromkeys((*row.get("traits", ()), "fast_movement")))

    def update_level_four_modifiers(self, actor, before):
        row = self.actors[actor]
        changes = {key: ability_modifier(row, key) - ability_modifier(before, key) for key in ABILITIES}
        for profile in row.get("attacks", ()):
            spec = self.rules.weapons.get(profile["id"].split(":", 1)[0], {})
            tags = spec.get("ability")
            if tags == "finesse":
                delta = max(self.modifier(actor, key) for key in ("str", "dex")) - max(
                    ability_modifier(before, key) for key in ("str", "dex")
                )
            else:
                delta = changes.get(profile.get("attack_ability") or tags, 0)
            profile["attack_bonus"] += delta
            profile["damage_modifier"] = profile.get("damage_modifier", 0) + delta
        if "save_modifiers" in row:
            row["save_modifiers"] = {key: value + changes.get(key, 0) for key, value in row["save_modifiers"].items()}
        if "passive_perception" in row:
            row["passive_perception"] += changes["wis"]
        if "initiative_bonus" in row:
            row["initiative_bonus"] += changes["dex"]

        dex = self.modifier(actor, "dex")
        ac = {
            "wizard": 10 + dex, "rogue": 12 + dex, "ranger": 12 + dex, "warlock": 12 + dex, "bard": 12 + dex,
            "druid": 16 + min(2, dex), "fighter": 16, "cleric": 18, "paladin": 18,
            "barbarian": 10 + dex + self.modifier(actor, "con"), "monk": 10 + dex + self.modifier(actor, "wis"),
            "sorcerer": 10 + dex + self.modifier(actor, "cha"),
        }[row["class_id"]]
        row.update(ac=ac, normal_ac=ac)

    def short_rest(self, actor, args):
        self.keys(args, "hit_dice", "recover_slots")
        self.rest_eligible(actor)
        self.complete_short_rest(actor, args)

    def attune_item(self, actor, args):
        self.attune(actor, args, remove=False)

    def unattune_item(self, actor, args):
        self.attune(actor, args, remove=True)

    def attune(self, actor, args, *, remove):
        self.keys(args, "target", "hit_dice", "recover_slots")
        target = args.get("target")
        reason = attunement_refusal(self.state, self.grid, actor, target, remove=remove)
        require(reason is None, reason)
        self.complete_short_rest(actor, args, target=target, remove=remove)

    def complete_short_rest(self, actor, args, *, target=None, remove=False):
        dice = args.get("hit_dice")
        if "hit_dice" in args:
            require(type(dice) is int and 0 <= dice <= self.hit_dice_left(actor), "invalid_hit_dice")
        recovery = self.arcane_recovery_plan(actor, args["recover_slots"]) if "recover_slots" in args else {}
        companion = self.resting_companion(actor)
        self.rest_interruptions = set() if target is not None or m22_enabled(self.state) else None
        try:
            elapsed = self.explore_seconds(3600, stop_on_aid=True)
            interrupted = self.rest_interruptions or set()
        finally:
            self.rest_interruptions = None
        if actor in interrupted or (target is not None and attunement_refusal(
            self.state, self.grid, actor, target, remove=remove
        )):
            details = {"seconds": elapsed} if elapsed < 3600 else {}
            self.event("short_rest_interrupted", actor, summary=f"{self.name(actor)}的短休中断。", **details)
            if companion and companion not in interrupted and self.resting_companion(actor):
                self.apply_short_rest(companion, self.hit_dice_left(companion), {})
            return
        if target is not None:
            obj = self.state["objects"][target]
            obj["attuned_to"] = None if remove else actor
            obj.pop("attunement_separated_since_sec", None)
            if not remove and obj.get("wearable"):
                obj["worn_by"] = actor
            kind, action = ("item_unattuned", "解除同调") if remove else ("item_attuned", "完成同调")
            self.event(kind, actor, object_id=target, equipment_id=obj["equipment_id"],
                       summary=f"{self.name(actor)}与{obj['name']}{action}。")
            self.settled_events = []
        self.apply_short_rest(actor, dice, recovery)
        if companion and companion not in interrupted and (target is None or self.resting_companion(actor)):
            self.apply_short_rest(companion, self.hit_dice_left(companion), {})

    def resting_companion(self, actor, *, short=True):
        if (encounter.companion(self.state) is None or actor != self.state.get("player_id")
                or not self.visible("ally") or rest_refusal(self.state, self.grid, "ally", short=short)):
            return None
        return "ally"

    def apply_short_rest(self, actor, dice, recovery):
        row = self.actors[actor]
        focus = monk_focus(row)
        focus_before = focus["uses"] if focus is not None else 0
        shapes = wild_shape_uses(row)
        shapes_before = shapes.get("uses", 0)
        inspiration = bardic_inspiration(row) if tier_two(self.state, actor, "bard") else None
        inspiration_before = inspiration["uses"] if inspiration else 0
        self.recharge(actor, "short_rest")
        if inspiration and (restored := inspiration["uses"] - inspiration_before) > 0:
            self.event("bardic_inspiration_restored", actor, restored=restored, current=inspiration["uses"],
                       max=inspiration["max_uses"], summary=f"{self.name(actor)}恢复了 {restored} 次诗人激励。")
        self.event("short_rest", actor, seconds=3600, summary=f"{self.name(actor)}完成了短休。")
        self.report_wild_shape_recovery(actor, shapes, shapes_before)
        if tier_two(self.state, actor, "sorcerer") and not row.get("sorcerous_restoration_used"):
            points = sorcery_points(row)
            recovered = min(2, points["max_uses"] - points["uses"])
            if recovered > 0:
                points["uses"] += recovered
                row["sorcerous_restoration_used"] = True
                self.event("sorcerous_restoration", actor, restored=recovered, current=points["uses"],
                           max=points["max_uses"], summary=f"{self.name(actor)}以术法恢复取回了 {recovered} 点术法点。")
        if focus is not None and (restored := focus["uses"] - focus_before) > 0:
            self.event("focus_points_restored", actor, restored=restored, current=focus["uses"], max=focus["max_uses"],
                       summary=f"{self.name(actor)}恢复了 {restored} 点专注。")
        if (level := pact_slot_level(row)) is not None:
            rank = str(level)
            maximum = row.get("max_slots", row["slots"])[rank]
            restored = maximum - row["slots"].get(rank, 0)
            if restored > 0:
                row["slots"][rank] = maximum
                self.event("pact_slots_restored", actor, slot_level=level, amount=restored, current=maximum,
                           summary=f"{self.name(actor)}恢复了 {restored} 个契约法术位。")
        if recovery:
            row["features"]["arcane_recovery"]["uses"] -= 1
            for rank, count in recovery.items():
                row["slots"][rank] = row["slots"].get(rank, 0) + count
            self.event("feature_used", actor, feature_id="arcane_recovery", recovered_slots=dict(recovery),
                       summary=f"{self.name(actor)}用奥术回想恢复了法术位。")
        if dice is None:
            self.rest_choice(actor)
        else:
            for _ in range(dice):
                if row["hp"] >= row["max_hp"]:
                    break
                self.spend_hit_die(actor)

    def arcane_recovery_plan(self, actor, ranks):
        row = self.actors[actor]
        feature = row.get("features", {}).get("arcane_recovery", {})
        require(feature.get("uses", 0) > 0, "arcane_recovery_unavailable")
        wizard_level = feature.get("wizard_level", row.get("level", 1))
        cap = min(feature.get("max_slot_level_sum", (wizard_level + 1) // 2), (wizard_level + 1) // 2)
        require(isinstance(ranks, list) and ranks and len(ranks) <= 10
                and all(type(rank) is int and 1 <= rank <= 5 for rank in ranks)
                and sum(ranks) <= cap, "invalid_arcane_recovery")
        plan = Counter(map(str, ranks))
        require(all(row["slots"].get(rank, 0) + count <= row["max_slots"].get(rank, 0)
                    for rank, count in plan.items()), "invalid_arcane_recovery")
        return plan

    def hit_dice_left(self, actor):
        dice = hit_dice_view(self.actors[actor])
        return dice["current"] if dice else 0

    def spend_hit_die(self, actor):
        row = self.actors[actor]
        dice = hit_dice_view(row)
        require(row["hp"] < row["max_hp"] and dice and dice["current"] > 0, "no_hit_die_needed")
        row["hit_dice"] = dice["current"] - 1
        roll = self.dice.dice(f"1d{dice['die']}{self.modifier(actor, 'con'):+d}")
        self.heal(actor, actor, max(1, roll.total), [roll], kind="short_rest_healing")

    def rest_choice(self, actor):
        row = self.actors[actor]
        if row["hp"] < row["max_hp"] and self.hit_dice_left(actor) > 0:
            self.window("decision", actor, "是否再花一枚生命骰恢复？", [
                PendingOption("hit_die", "花一枚生命骰", "short_rest_hit_die"),
                PendingOption("finish_rest", "结束短休", "finish_rest"),
            ], {"kind": "short_rest"})

    def recharge(self, actor, rest):
        row = self.actors[actor]
        for entry in row.get("daily_spells", {}).values():
            if entry.get("recharge") == rest:
                entry["uses"] = entry["max_uses"]
        recharge_at = ("short_rest", "long_rest") if rest == "long_rest" else ("short_rest",)
        for feature in row.get("feature_uses", {}).values():
            if feature.get("recharge") in recharge_at:
                feature["current"] = feature["max"]
        for feature in row.get("features", {}).values():
            if feature.get("recharge") in recharge_at:
                feature["uses"] = feature["max_uses"]
            elif rest == "short_rest" and feature.get("short_rest_recover"):
                feature["uses"] = min(feature["max_uses"], feature["uses"] + feature["short_rest_recover"])

    def is_enemy(self, actor, target):
        team = self.actors[target].get("team")
        return team not in (None, "neutral", self.actors[actor].get("team"))

    def maintain_rage(self, actor, reason):
        if not self.combat() or self.current_actor() != actor:
            return
        rage = rage_state(self.state, actor)
        if rage is not None and not rage_maintained(self.state, rage):
            rage["maintained_turn"] = self.state["turn_id"]
            self.event("rage_extended", actor, reason=reason, uses=self.actors[actor]["features"]["rage"]["uses"],
                       summary=f"{self.name(actor)}延续了狂暴。")

    def use_rage(self, actor, feature_id):
        reason = rage_refusal(self.state, actor, feature_id)
        require(reason is None, reason)
        if feature_id == "end_rage":
            self.remove_effect(effect_key(self.state, actor, "rage", owner=True), "voluntary")
            return
        self.spend(actor, "bonus")
        if feature_id == "extend_rage":
            self.maintain_rage(actor, "bonus_action")
            return
        feature = self.actors[actor]["features"]["rage"]
        feature["uses"] -= 1
        self.end_concentration(actor, "rage")
        self.add_effect("rage", actor, [actor], duration_sec=600, started_turn=self.state["turn_id"])
        self.event("rage_started", actor, reason="bonus_action", uses=feature["uses"],
                   summary=f"{self.name(actor)}进入了狂暴。")

    def monk_strike_target(self, actor, target, *, hostile=False):
        require(isinstance(target, str) and target in self.actors and target != actor
                and self.actors[target]["hp"] > 0 and (not hostile or self.is_enemy(actor, target)),
                "invalid_target")
        self.attack_geometry(actor, target, {"reach_ft": 5})
        require(actor_visible(self.state, self.grid, actor, target), "unseen_target")

    def use_monk_feature(self, actor, feature_id, args):
        spend_focus = feature_id == "flurry_of_blows"
        if feature_id in ("patient_defense", "step_of_the_wind"):
            self.keys(args, "feature_id", "spend_focus")
            spend_focus = args.get("spend_focus")
            require(type(spend_focus) is bool, "invalid_spend_focus")
        reason = monk_bonus_refusal(self.state, actor, feature_id, spend_focus=spend_focus)
        require(reason is None, reason)
        row = self.actors[actor]
        if feature_id == "martial_arts":
            self.keys(args, "feature_id", "target")
            self.monk_strike_target(actor, args.get("target"))
        elif feature_id == "flurry_of_blows":
            self.keys(args, "feature_id", "strikes")
            strikes = args.get("strikes")
            require(isinstance(strikes, list) and len(strikes) == 2, "invalid_flurry_strikes")
            for strike in strikes:
                require(isinstance(strike, dict), "invalid_flurry_strikes")
                self.keys(strike, "target", "technique", "push_ft")
                self.monk_strike_target(actor, strike.get("target"), hostile=True)
                technique = strike.get("technique")
                if "technique" in strike:
                    require(technique in ("addle", "push", "topple")
                            and "open_hand_technique" in row.get("traits", ()), "invalid_open_hand_technique")
                if "push_ft" in strike:
                    require(technique == "push" and type(strike["push_ft"]) is int
                            and strike["push_ft"] in (5, 10, 15), "invalid_push_distance")
        self.spend(actor, "bonus")
        if spend_focus:
            monk_focus(row)["uses"] -= 1
        if feature_id == "martial_arts":
            target = args["target"]
            self.event(feature_id, actor, strike_index=0, summary=f"{self.name(actor)}施展了武艺附赠徒手打击。")
            self.mark_hostility(actor, [target])
            self.start_attack(actor, target, {**self.weapon_attack_profile(actor, "unarmed"), "strike_index": 0})
        elif feature_id == "flurry_of_blows":
            self.event(feature_id, actor, spend_focus=True, summary=f"{self.name(actor)}消耗 1 点专注发动疾风连击。")
            self.settled_events = []
            self.resume({"kind": "flurry_of_blows", "actor": actor, "strikes": strikes, "strike_index": 0})
        else:
            if feature_id == "patient_defense":
                maneuvers = ("disengage", "dodge") if spend_focus else ("disengage",)
                name, benefit = "坚毅防御", "撤离并闪避" if spend_focus else "撤离"
            else:
                maneuvers = ("dash", "disengage") if spend_focus else ("dash",)
                name, benefit = "疾步如风", "疾走并撤离" if spend_focus else "疾走"
            for maneuver in maneuvers:
                self.apply_maneuver(actor, maneuver)
            cost = "消耗 1 点专注，" if spend_focus else "免费"
            self.event(feature_id, actor, spend_focus=spend_focus, maneuvers=list(maneuvers),
                       summary=f"{self.name(actor)}施展{name}，{cost}{benefit}。")

    def flurry_strike(self, frame):
        actor = frame["actor"]
        if self.conditions(actor) & _NO_ACTION or not frame["strikes"]:
            return None
        strike, *remaining = frame["strikes"]
        index = frame["strike_index"]
        after = {**frame, "strikes": remaining, "strike_index": index + 1}
        target = strike["target"]
        try:
            self.monk_strike_target(actor, target, hostile=True)
        except IllegalCommand:
            return after
        profile = {**self.weapon_attack_profile(actor, "unarmed"), "flurry_of_blows": True, "strike_index": index}
        if "technique" in strike:
            profile["technique"] = strike["technique"]
        if strike.get("technique") == "push":
            profile["push_ft"] = strike.get("push_ft", 15)
        self.mark_hostility(actor, [target])
        return self.attack_frame(actor, target, profile, after=after)

    def use_sorcerer_feature(self, actor, feature, args):
        row = self.actors[actor]
        if feature == "innate_sorcery":
            self.keys(args, "feature_id")
            reason = sorcery_feature_refusal(self.state, actor, feature)
            require(reason is None, reason)
            self.spend(actor, "bonus")
            pool = row["features"]["innate_sorcery"]
            pool["uses"] -= 1
            if active := effect_key(self.state, actor, feature, owner=True):
                self.effects[active]["expires_at_sec"] = self.state["clock_sec"] + 60
            else:
                self.add_effect(feature, actor, [actor], duration_sec=60)
            self.event("innate_sorcery_started", actor, uses=pool["uses"], duration_sec=60, dc_bonus=1,
                       summary=f"{self.name(actor)}开启了天生魔力。")
            return
        self.keys(args, "feature_id", "slot_level")
        level = args.get("slot_level")
        reason = sorcery_feature_refusal(self.state, actor, feature, level)
        require(reason is None, reason)
        rank = str(level)
        points = sorcery_points(row)
        if feature == "create_spell_slot":
            self.spend(actor, "bonus")
            cost = SORCERY_SLOT_COST[level]
            points["uses"] -= cost
            row["slots"][rank] = row["slots"].get(rank, 0) + 1
            created = row.setdefault("created_spell_slots", {})
            created[rank] = created.get(rank, 0) + 1
            self.event("spell_slot_created", actor, slot_level=level, cost=cost, sorcery_points=points["uses"],
                       slots_left=row["slots"][rank],
                       summary=f"{self.name(actor)}消耗 {cost} 点术法点，创造了一个 {level} 环法术位。")
        else:
            left = expend_spell_slot(row, level)
            points["uses"] += level
            self.event("spell_slot_converted", actor, slot_level=level, gained=level, sorcery_points=points["uses"],
                       slots_left=left,
                       summary=f"{self.name(actor)}将一个 {level} 环法术位转化为 {level} 点术法点。")

    def tier_two_conversion(self, actor, feature, args):
        gives_slot = feature == "wild_resurgence_slot"
        self.keys(args, "feature_id", *(("slot_level",) if not gives_slot else ()))
        level = args.get("slot_level")
        reason = tier_two_conversion_refusal(self.state, actor, feature, level)
        require(reason is None, reason)
        row = self.actors[actor]
        if gives_slot:
            wild_shape_uses(row)["uses"] -= 1
            row["slots"]["1"] = row["slots"].get("1", 0) + 1
            row["wild_resurgence_slot_used"] = True
            self.event(feature, actor, slot_level=1, summary=f"{self.name(actor)}以荒野复苏恢复了一环法术位。")
            return
        expend_spell_slot(row, level)
        if feature == "font_of_inspiration":
            pool = bardic_inspiration(row)
            label = "以灵感之源恢复了一次诗人激励"
        else:
            pool = wild_shape_uses(row)
            row["wild_resurgence_shape_turn"] = self.state["turn_id"]
            label = "以荒野复苏恢复了一次荒野形态"
        pool["uses"] += 1
        self.event(feature, actor, slot_level=level, uses=pool["uses"], summary=f"{self.name(actor)}{label}。")

    def use_feature(self, actor, args):
        feature_id = args.get("feature_id")
        shift = None
        if "shift_to" in args:
            self.keys(args, "feature_id", "shift_to")
            require(feature_id == "second_wind", "unexpected_arguments")
            dest = position(args["shift_to"])
            reason = tactical_shift_refusal(self.state, self.grid, actor, dest)
            require(reason is None, reason)
            shift = self.half_speed_move(actor, dest, "tactical_shift")
            require(shift is not None, "invalid_tactical_shift_destination")
        if isinstance(feature_id, str) and feature_id in TIER_TWO_CONVERSIONS:
            self.tier_two_conversion(actor, feature_id, args)
            return
        if feature_id in _DRUID_FEATURES:
            self.use_druid_feature(actor, feature_id, args)
            return
        if feature_id in _SORCERER_FEATURES:
            self.use_sorcerer_feature(actor, feature_id, args)
            return
        if feature_id in _MONK_BONUS_FEATURES:
            self.use_monk_feature(actor, feature_id, args)
            return
        if feature_id == "lay_on_hands":
            self.lay_on_hands(actor, args)
            return
        if feature_id == "turn_undead":
            self.keys(args, "feature_id", "targets")
        elif shift is None:
            self.keys(args, "feature_id")
        if feature_id in ("rage", "extend_rage", "end_rage"):
            self.use_rage(actor, feature_id)
            return
        if feature_id == "end_sacred_weapon":
            self.able(actor)
            key = effect_key(self.state, actor, "sacred_weapon", owner=True)
            require(key is not None, "no_sacred_weapon")
            self.remove_effect(key, "voluntary")
            return
        require(feature_id in ("second_wind", "action_surge", "turn_undead", "steady_aim"), "unsupported_feature")
        if feature_id == "steady_aim":
            reason = steady_aim_refusal(self.state, actor)
            require(reason is None, reason)
            self.spend(actor, "bonus")
            for kind in ("steady_aim_lock", "steady_aim"):
                self.add_effect(kind, actor, [actor], turn_boundary=[actor, "end"])
            self.actors[actor]["resources"]["movement_ft"] = 0
            self.event("feature_used", actor, feature_id=feature_id,
                       summary=f"{self.name(actor)}屏息稳瞄，本回合移速归零，下一次攻击将获得优势。")
            return
        self.able(actor)
        if self.combat():
            self.active(actor)
        row = self.actors[actor]
        if feature_id == "turn_undead":
            self.turn_undead(actor, args.get("targets"))
            return
        feature = row.get("features", {}).get(feature_id, {})
        require(feature.get("uses", 0) > 0, "feature_unavailable")
        if feature_id == "second_wind":
            self.spend(actor, "bonus")
            roll = self.roller(actor).dice(f"1d10+{feature.get('fighter_level', row.get('level', 1))}")
            self.heal(actor, actor, roll.total, [roll])
        else:
            require(row.get("action_surge_turn") != self.state["turn_id"], "feature_unavailable")
            row["action_surge_turn"] = self.state["turn_id"]
            row["resources"]["extra_action"] = True
        feature["uses"] -= 1
        label = "回气" if feature_id == "second_wind" else "动作如潮"
        self.event("feature_used", actor, feature_id=feature_id, uses=feature["uses"],
                   summary=f"{self.name(actor)}使用了{label}。")
        if shift:
            self.resume(shift)

    def touch_target(self, actor, target, *, visible=True):
        require(isinstance(target, str) and target in self.actors and "dead" not in self.conditions(target),
                "invalid_target")
        origin, dest = self.actors[actor]["pos"], self.actors[target]["pos"]
        require(origin is not None and dest is not None and distance_ft(origin, dest) <= 5
                and (actor == target or self.grid.has_clear_path(origin, dest)), "out_of_range")
        require(not visible or actor_visible(self.state, self.grid, actor, target), "unseen_target")

    def lay_on_hands(self, actor, args):
        self.keys(args, "feature_id", "target", "mode", "amount")
        if self.combat():
            self.active(actor)
        target, mode = args.get("target", actor), args.get("mode", "heal")
        if encounter.companion(self.state) is not None:
            require("target" in args, "invalid_target")
            reason = party_target_refusal(self.state, self.grid, actor, target, reach=5)
            require(reason is None, reason)
        else:
            self.touch_target(actor, target)
        require(mode in ("heal", "cure_poison") and (mode == "heal" or "amount" not in args), "invalid_lay_on_hands")
        limit = lay_on_hands_points(self.state, actor, target, mode)
        points = args.get("amount", limit)
        require(type(points) is int and 1 <= points <= limit, "invalid_lay_on_hands_amount")
        self.spend(actor, "bonus")
        feature = self.actors[actor]["features"]["lay_on_hands"]
        feature["uses"] -= points
        purpose = "圣手治疗" if mode == "heal" else "圣手解毒"
        self.event("lay_on_hands", actor, target, mode=mode, points_spent=points, pool_remaining=feature["uses"],
                   summary=f"{self.name(actor)}施展了{purpose}。")
        if mode == "heal":
            self.heal(actor, target, points)
        else:
            self.remove_condition(actor, target, "poisoned", "lay_on_hands")

    def turn_undead(self, actor, targets):
        row = self.actors[actor]
        feature = row.get("features", {}).get("channel_divinity", {})
        require(row.get("class_id") == "cleric" and feature.get("uses", 0) > 0, "feature_unavailable")
        require(isinstance(targets, list) and targets
                and all(isinstance(target, str) for target in targets), "invalid_targets")
        require(len(set(targets)) == len(targets), "duplicate_target")
        for target in targets:
            require(target in self.actors and self.actors[target].get("creature_type") == "undead"
                    and encounter.in_play(self.actors[target]) and "dead" not in self.conditions(target),
                    "invalid_target")
            require(actor_visible(self.state, self.grid, actor, target), "unseen_target")
            require(distance_ft(row["pos"], self.actors[target]["pos"]) <= 30, "out_of_range")

        self.spend(actor, "action", magic=True)
        feature["uses"] -= 1
        self.event("feature_used", actor, feature_id="turn_undead", uses=feature["uses"],
                   summary=f"{self.name(actor)}引导神力驱散不死生物。")
        self.mark_hostility(actor, targets)
        dc = 8 + self.modifier(actor, "wis") + self.proficiency(actor)
        failed = []
        for target in targets:
            if self.saving_throw(target, "wis", dc, kind="turn_undead_save", source=actor):
                continue
            conditions = {"frightened", "incapacitated"} - set(self.actors[target].get("condition_immunities", ()))
            effect = next((effect for effect in self.effects.values() if effect["kind"] == "turn_undead"
                           and effect["owner"] == actor and target in effect["targets"]), None)
            if effect is None:
                self.add_effect("turn_undead", actor, [target], duration_sec=60, event_target=target,
                                conditions=sorted(conditions))
            else:
                effect.update(expires_at_sec=self.state["clock_sec"] + 60, conditions=sorted(conditions))
            labels = [label for condition, label in (("frightened", "恐慌"), ("incapacitated", "失能"))
                      if condition in conditions]
            status = f"，陷入{'和'.join(labels)}" if labels else ""
            self.event("undead_turned", actor, target, summary=f"{self.name(target)}受到驱散{status}。")
            if tier_two(self.state, actor, "cleric"):
                roll = self.roller(actor, target).dice(f"{max(1, self.modifier(actor, 'wis'))}d8")
                self.damage(actor, target, roll.total, "radiant", rolls=[roll], kind="sear_undead", sear_undead=True)
            failed.append(target)
        for target in failed:
            self.end_incapacitated_effects(target)

    def report_wild_shape_recovery(self, actor, pool, before):
        restored = pool.get("uses", 0) - before
        if restored > 0:
            self.event("wild_shape_restored", actor, restored=restored, current=pool["uses"], max=pool["max_uses"],
                       summary=f"{self.name(actor)}恢复了 {restored} 次荒野形态。")

    def use_druid_feature(self, actor, feature, args):
        reason = druid_feature_refusal(self.state, self.grid, actor, feature)
        require(reason is None, reason)
        if feature == "lands_aid":
            self.lands_aid(actor, args)
            return
        self.keys(args, "feature_id", *(("form_id",) if feature == "wild_shape" else ()))
        if feature == "end_wild_shape":
            self.spend(actor, "bonus")
            self.remove_effect(effect_key(self.state, actor, "wild_shape", owner=True), "voluntary")
            return
        form_id = args.get("form_id")
        require(isinstance(form_id, str) and form_id in WILD_SHAPE_FORMS, "invalid_wild_shape")
        self.spend(actor, "bonus")
        if previous := effect_key(self.state, actor, "wild_shape", owner=True):
            self.remove_effect(previous, "new_form")
        if staff := effect_key(self.state, actor, "shillelagh", owner=True):
            self.remove_effect(staff, "weapon_merged")
        row = self.actors[actor]
        pool = wild_shape_uses(row)
        pool["uses"] -= 1
        form = WILD_SHAPE_FORMS[form_id]
        fields = ("ac", "speed_ft", "darkvision_ft", "blindsight_ft", "reach_ft", "size", "armor_category",
                  "shield", "shield_equipped", "stealth_disadvantage", "weapons", "attacks", "weapon_counts",
                  "save_modifiers", "passive_perception", "multiattack", "initiative_bonus")
        original = {key: row[key] for key in fields if key in row}
        physical = {key: row["abilities"].get(key, 10) for key in form["abilities"]}
        before = movement_allowance(self.state, actor)
        row.update(wild_shape_form=form_id, size="medium", reach_ft=5,
                   ac=form["ac"], speed_ft=form["speed_ft"], darkvision_ft=form["darkvision_ft"],
                   blindsight_ft=form["blindsight_ft"], armor_category="none", shield=False,
                   shield_equipped=False, stealth_disadvantage=False, weapons=[], weapon_counts={},
                   attacks=[dict(form["attack"])], multiattack=1)
        row["abilities"].update(form["abilities"])
        if "initiative_bonus" in original:
            row["initiative_bonus"] += self.modifier(actor, "dex") - (physical["dex"] - 10) // 2
        row["save_modifiers"] = {key: value for key, value in row.get("save_modifiers", {}).items()
                                 if key not in physical}
        row["passive_perception"] = 10 + self.skill_modifier(actor, "wis", "perception")
        row["resources"]["movement_ft"] += movement_allowance(self.state, actor) - before
        row["temp_hp"] = max(row["temp_hp"], row["level"])
        duration = 3600 * max(1, row["level"] // 2)
        self.add_effect("wild_shape", actor, [actor], duration_sec=duration, form_id=form_id,
                        original=original, physical=physical, restore_fields=list(fields))
        self.event("wild_shape_started", actor, form_id=form_id, form_name=form["name"],
                   current=pool["uses"], max=pool["max_uses"], duration_sec=duration, temp_hp=row["temp_hp"],
                   summary=f"{self.name(actor)}化身为{form['name']}。")

    def restore_wild_shape(self, actor, effect, reason):
        row = self.actors[actor]
        before = movement_allowance(self.state, actor)
        for field in effect["restore_fields"]:
            row.pop(field, None)
        row.update(effect["original"])
        row["abilities"].update(effect["physical"])
        row.pop("wild_shape_form", None)
        row["resources"]["movement_ft"] += movement_allowance(self.state, actor) - before
        self.event("wild_shape_ended", actor, form_id=effect["form_id"], reason=reason, temp_hp=row["temp_hp"],
                   summary=f"{self.name(actor)}恢复了人形。")

    def long_rest(self, actor, args):
        self.keys(args, *("mastery_swaps",) if m27_enabled(self.state) else ())
        masteries = mastery_swap_plan(self.state, actor, args["mastery_swaps"]) if "mastery_swaps" in args else None
        self.rest_eligible(actor, short=False)
        row = self.actors[actor]
        last = row.get("last_long_rest_at_sec")
        require(last is None or self.state["clock_sec"] - last >= 16 * 3600, "long_rest_cooldown")
        companion = self.resting_companion(actor, short=False)
        ally_last = self.actors[companion].get("last_long_rest_at_sec") if companion else None
        self.rest_interruptions = set() if m24_enabled(self.state) else None
        try:
            elapsed = self.explore_seconds(8 * 3600, stop_on_aid=True)
            interrupted = self.rest_interruptions or set()
        finally:
            self.rest_interruptions = None
        if actor in interrupted or m24_enabled(self.state) and self.actors[actor]["hp"] <= 0:
            details = {"seconds": elapsed} if elapsed < 8 * 3600 else {}
            self.event("long_rest_interrupted", actor, summary=f"{self.name(actor)}的长休中断。", **details)
        else:
            self.apply_long_rest(actor)
            if masteries is not None:
                row["mastered_weapon_ids"] = masteries
                self.event("weapon_mastery_changed", actor, mastered_weapon_ids=masteries,
                           summary=f"{self.name(actor)}调整了武器精通。")
        if (companion and companion not in interrupted
                and (not m24_enabled(self.state) or self.actors[companion]["hp"] > 0)
                and (ally_last is None or self.state["clock_sec"] - 8 * 3600 - ally_last >= 16 * 3600)):
            self.apply_long_rest(companion)

    def apply_long_rest(self, actor):
        row = self.actors[actor]
        row["last_long_rest_at_sec"] = self.state["clock_sec"]
        row["max_hp"] = row.get("normal_max_hp", row["max_hp"])
        if m24_enabled(self.state):
            row.pop("max_hp_reduction", None)
        if m26_enabled(self.state):
            row["max_hp"] = effective_max_hp(row)
        row["hp"] = row["max_hp"]
        row["temp_hp"] = 0
        if dice := hit_dice_view(row):
            row["hit_dice"] = dice["max"]
        if "normal_abilities" in row:
            row["abilities"] = deepcopy(row["normal_abilities"])
        slots = row.get("max_slots")
        if slots is None and row.get("class_name") in ("法师", "牧师") and 1 <= row.get("level", 1) <= 5:
            slots = full_caster_slots(row.get("level", 1))
        if slots is not None:
            row["slots"] = deepcopy(slots)
        row.pop("created_spell_slots", None)
        row.pop("sorcerous_restoration_used", None)
        row.pop("wild_resurgence_slot_used", None)
        row["exhaustion"] = max(0, exhaustion_level(row) - 1)
        row["resources"] = _new_resources(self.speed(actor))
        row.pop("slot_turn", None)
        row.pop("leveled_cast_turn", None)
        row.pop("quickened_turn", None)
        points = sorcery_points(row)
        previous_points = points.get("uses", 0)
        inspiration = bardic_inspiration(row)
        previous_uses = inspiration.get("uses", 0)
        shapes = wild_shape_uses(row)
        shapes_before = shapes.get("uses", 0)
        self.recharge(actor, "long_rest")
        self.event("long_rest", actor, seconds=8 * 3600, summary=f"{self.name(actor)}完成了长休。")
        self.report_wild_shape_recovery(actor, shapes, shapes_before)
        if (restored := points.get("uses", 0) - previous_points) > 0:
            self.event("sorcery_points_restored", actor, restored=restored, current=points["uses"],
                       max=points["max_uses"], summary=f"{self.name(actor)}恢复了 {restored} 点术法点。")
        if (restored := inspiration.get("uses", 0) - previous_uses) > 0:
            self.event("bardic_inspiration_restored", actor, restored=restored, current=inspiration["uses"],
                       max=inspiration["max_uses"], summary=f"{self.name(actor)}恢复了 {restored} 次诗人激励。")

    def interaction_visible(self, actor, dest, *, door=False):
        if door:
            return visible_surface(self.state, self.grid, actor, dest)
        return visible_cell(self.state, self.grid, actor, dest)

    def interact_object(self, actor, args):
        self.keys(args, "action", "target", "item_id", "beneficiary", "action_source")
        action_source = args.get("action_source")
        self.able(actor)
        if self.combat():
            self.active(actor)
        target = args.get("target")
        action = args.get("action")
        if action_source == "haste":
            require(action in _HASTE_UTILIZE and "item_id" not in args and "beneficiary" not in args
                    and (action not in ("equip", "unequip") or target == "shield"),
                    "invalid_haste_action")
            require(haste_action_available(self.state, actor), "haste_action_unavailable")
        require(action == "drink" or "beneficiary" not in args, "unexpected_arguments")
        door = next((edge for edge in self.state["grid"].get("edges", ())
                     if edge["kind"] == "door" and edge["id"] == target), None)
        obj = door or self.state["objects"].get(target)
        if action in ("light", "extinguish"):
            require("item_id" not in args, "unexpected_arguments")
            reason = brazier_refusal(self.state, self.grid, actor, target, action, self.rules, action_source=action_source)
            require(reason is None, reason)
            if self.combat():
                self.spend_action(actor, action_source, resource="bonus" if action == "light" else "action")
            self.set_brazier(actor, target, action == "light")
            if not self.combat():
                self.explore_seconds(6)
            return
        if m25_enabled(self.state) and action in ("equip", "unequip") and target == "shield":
            row = self.actors[actor]
            equip = action == "equip"
            require("item_id" not in args and row.get("base_shield") is True
                    and row.get("class_id") in SHIELD_TRAINED_CLASSES and equip == bool(row.get("base_shield_doffed"))
                    and not worn_shield(self.state, actor), "shield_unavailable")
            if self.combat():
                self.spend_action(actor, action_source)
            row["base_shield_doffed"] = not equip
            self.event(f"object_{action}", actor, object_id=target, equipment_id="shield", worn=equip,
                       summary=f"{self.name(actor)}{'举起' if equip else '卸下'}了盾牌。")
            if not self.combat():
                self.explore_seconds(6)
            return
        if m24_enabled(self.state) and action in ("equip", "unequip"):
            equip = action == "equip"
            require("item_id" not in args, "unexpected_arguments")
            reason = shield_equip_refusal(self.state, actor, target, equip=equip)
            require(reason is None, reason)
            if self.combat():
                self.spend(actor, "action")
            if equip:
                obj["worn_by"] = actor
            else:
                obj.pop("worn_by", None)
            self.event(f"object_{action}", actor, object_id=target, equipment_id="shield_plus_1", worn=equip,
                       summary=f"{self.name(actor)}{'举起' if equip else '卸下'}了+1 盾牌。")
            if not self.combat():
                self.explore_seconds(6)
            return
        if action == "drink":
            require("item_id" not in args and door is None, "cannot_drink")
            self.drink_potion(actor, target, args.get("beneficiary", actor))
            return
        require(obj is not None and not obj.get("hidden"), "unavailable_object")
        if action == "take":
            require(not _already_held(self.state, actor, target), "already_held")
        origin = self.actors[actor]["pos"]
        dest = door["cells"][0] if door else obj.get("pos")
        require(dest is not None and distance_ft(origin, dest) <= 5
                and (self.grid.has_clear_path_to_surface(origin, dest) if door
                     else self.grid.has_clear_path(origin, dest)), "unreachable_object")
        if self.grid.fog_cloud_cells or self.grid.lighting_enabled:
            require(self.interaction_visible(actor, dest, door=bool(door)), "unreachable_object")
        if action == "open":
            require(door is not None and obj["closed"] and not obj["locked"], "cannot_open")
            obj["closed"] = False
            summary = f"{self.name(actor)}打开了{obj['name']}。"
        elif m25_enabled(self.state) and action == "close":
            require(door is not None and not obj["closed"], "cannot_close")
            threshold = set(map(position, door["cells"]))
            # Authorization can only use doorway occupants the actor can see.
            occupied = any(row.get("pos") is not None and position(row["pos"]) in threshold
                           and "dead" not in self.conditions(person)
                           and actor_visible(self.state, self.grid, actor, person)
                           for person, row in self.actors.items())
            require(not occupied, "cannot_close")
            obj["closed"] = True
            summary = f"{self.name(actor)}关上了{obj['name']}。"
        elif action == "unlock":
            require(door is not None and obj["locked"] is True, "cannot_unlock")
            selected = args.get("item_id")
            if selected == "thieves_tools":
                self.pick_lock(actor, door)
                return
            keys = [key for key, item in self.state["objects"].items() if item.get("holder") == actor
                    and item.get("unlocks") == target and key in obj.get("unlock_by", ())]
            require(selected in keys if selected is not None else len(keys) == 1, "wrong_key")
            obj["locked"] = False
            summary = f"{self.name(actor)}打开了{obj['name']}的锁。"
        elif action == "pull":
            require(not door and obj.get("kind") == "mechanism" and obj.get("toggled") is False,
                    "unavailable_mechanism")
            controls = obj.get("controls")
            if controls is not None:
                linked = next((edge for edge in self.state["grid"].get("edges", ())
                               if edge["kind"] == "door" and edge["id"] == controls), None)
                require(linked is not None and target in linked.get("unlock_by", ()), "unavailable_mechanism")
                linked["locked"] = False
            obj["toggled"] = True
            summary = f"{self.name(actor)}拨动了{obj['name']}。"
        elif action == "take":
            require(not door and obj.get("kind", "item") == "item" and not obj.get("fixed")
                    and not obj.get("worn_by") and obj.get("holder") in (None, obj.get("zone")),
                    "object_not_loose")
            if (weapon_id := obj.get("weapon_id")) in self.rules.weapons and "thrown_range_ft" in self.rules.weapons[weapon_id]:
                row = self.actors[actor]
                quantity = weapon_quantity(row, weapon_id)
                row.setdefault("weapon_counts", {})[weapon_id] = quantity + 1
                if m27_enabled(self.state) and obj.get("light_primary") == [actor, self.state["turn_id"]]:
                    trigger = row.get("light_triggers", {}).get(weapon_id)
                    if row.get("light_trigger_turn") == self.state["turn_id"] and trigger:
                        trigger["held"] = True
                del self.state["objects"][target]
            else:
                obj.update(holder=actor, pos=None, zone=None)
            summary = f"{self.name(actor)}拿起了{obj['name']}。"
        else:
            raise IllegalCommand("unsupported_interaction")
        if self.combat():
            self.spend_action(actor, action_source)
        else:
            self.explore_seconds(6)
        if action in ("open", "close", "pull"):
            self.reveal(actor, "noise")
        self.grid = tactical_grid(self.state)
        if action in ("open", "close"):
            self.refresh_guardians()
        details = {"weapon_id": obj["weapon_id"]} if action == "take" and "weapon_id" in obj else {}
        self.event("object_" + action, actor, summary=summary, object_id=target, **details)

    def set_brazier(self, actor, target, lit, *, public=None):
        row = self.state["objects"][target]
        shown = self.cell_known_to_player(row["pos"]) if public is None else public
        row["lit"] = lit
        self.event("brazier_changed", actor, target, lit=lit, public=shown,
                   summary=f"{row['name']}{'点燃了' if lit else '熄灭了'}。")

    def drink_potion(self, actor, target, beneficiary):
        reason = potion_refusal(self.state, self.grid, actor, target, beneficiary, self.rules)
        require(reason is None, reason)
        obj = self.state["objects"][target]
        equipment_id = obj["equipment_id"]
        potion = self.rules.equipment[equipment_id]
        if self.combat():
            self.spend(actor, potion["cost"])
        else:
            if m22_enabled(self.state):
                # Administer first so a dying companion can receive the potion
                # before the next exploration death save.
                self.apply_potion(actor, target, beneficiary, potion, equipment_id)
                self.explore_seconds(6)
                return
            self.explore_seconds(6)
        self.apply_potion(actor, target, beneficiary, potion, equipment_id)

    def apply_potion(self, actor, target, beneficiary, potion, equipment_id):
        obj = self.state["objects"][target]
        self.state["objects"][target].update(spent=True, holder=None, pos=None, zone=None)
        roll = self.dice.dice(potion["healing"])
        name = obj.get("name", potion["zh"])
        summary = (f"{self.name(actor)}饮下了{name}。" if beneficiary == actor
                   else f"{self.name(actor)}给{self.name(beneficiary)}喂下了{name}。")
        self.event("potion_used", actor, beneficiary if beneficiary != actor else None, object_id=target,
                   equipment_id=equipment_id, summary=summary)
        details = {"greater_healing": True} if equipment_id == "potion_of_greater_healing" else {}
        self.heal(actor, beneficiary, roll.total, [roll], **details)

    def pick_lock(self, actor, door):
        tool = self.state["objects"].get("thieves_tools", {})
        require(tool.get("holder") == actor and not tool.get("spent"), "lockpick_unavailable")
        dc = door.get("lockpick_dc")
        require(type(dc) is int and dc > 0, "cannot_unlock")
        combat = self.combat()
        if combat:
            self.spend(actor, "action")
        row = self.actors[actor]
        proficient = "thieves_tools" in row.get("tool_proficiencies", ())
        advantage = proficient and "sleight_of_hand" in row.get("skill_proficiencies", ())
        modifier = self.modifier(actor, "dex") + (self.proficiency(actor) if proficient else 0)
        modifier += int(magic_item_active(self.state, actor, "stone_of_good_luck"))
        _, total, rolls = self.test_roll(actor, modifier, advantage=advantage,
                                         disadvantage=bool(self.conditions(actor) & {"poisoned", "frightened"})
                                         or hex_check_disadvantage(self.state, actor, "dex"))
        success = total >= dc
        if not combat:
            self.explore_seconds(6)
        self.event("lockpick_check", actor, rolls=rolls, ability="dex", object_id=door["id"],
                   dc=dc, success=success, total=total,
                   summary=f"{self.name(actor)}尝试用盗贼工具撬开{door['name']}，{'成功' if success else '失败'}。")
        if success:
            door["locked"] = False
            self.event("object_unlock", actor, object_id=door["id"], summary=f"{self.name(actor)}打开了{door['name']}的锁。")

    def jack_skill_bonus(self, actor, skill, *, tool=None):
        row = self.actors[actor]
        if (skill and jack_of_all_trades(row) and skill not in row.get("skill_proficiencies", ())
                and tool not in row.get("tool_proficiencies", ())):
            return self.proficiency(actor) // 2
        return 0

    def jack_roll_details(self, actor, skill, *, tool=None):
        if self.jack_skill_bonus(actor, skill, tool=tool):
            return {"jack_of_all_trades": True}
        return {}

    def skill_modifier(self, actor, ability, skill, *, tool=None):
        row = self.actors[actor]
        modifier = self.modifier(actor, ability)
        if skill in row.get("skill_proficiencies", ()):
            modifier += self.proficiency(actor) * (2 if skill in row.get("skill_expertise", ()) else 1)
        elif tool in row.get("tool_proficiencies", ()):
            modifier += self.proficiency(actor)
        else:
            modifier += self.jack_skill_bonus(actor, skill, tool=tool)
        form = WILD_SHAPE_FORMS.get(row.get("wild_shape_form"), {})
        return max(modifier, form.get("skills", {}).get(skill, modifier))

    def mundane_action(self, actor):
        reason = mundane_action_refusal(self.state, actor)
        require(reason is None, reason)
        if self.combat():
            self.spend(actor, "action")

    def search(self, actor, args):
        self.keys(args)
        self.mundane_action(actor)
        ability, skill = max((("wis", "perception"), ("int", "investigation")),
                             key=lambda pair: self.skill_modifier(actor, *pair))
        row = self.actors[actor]
        origin = row.get("pos")
        impaired = bool(self.conditions(actor) & {"poisoned", "frightened"})
        lightly_obscured = origin is not None and position(origin) in self.grid.lightly_obscured
        dim_cells = set()
        if self.grid.lighting_enabled:
            ability, skill = "wis", "perception"
            # The second die depends on the public footprint, never on where a hidden trap happens to be.
            dim_cells = {cell for cell in self.grid.cells
                         if distance_ft(origin, cell) <= 30 and visible_cell(self.state, self.grid, actor, cell)
                         and (cell in self.grid.lightly_obscured or dim_perception(self.state, self.grid, actor, cell))}
            lightly_obscured = bool(dim_cells)
        if m26_enabled(self.state):
            ability = "wis"
            skill = max(("perception", "survival"), key=lambda name: self.skill_modifier(actor, ability, name))
        impaired |= hex_check_disadvantage(self.state, actor, ability)
        modifier = self.skill_modifier(actor, ability, skill) + int(magic_item_active(self.state, actor, "stone_of_good_luck"))
        _, total, rolls = self.test_roll(actor, modifier,
                                         disadvantage=impaired or skill == "perception" and lightly_obscured)
        bright_total = rolls[0].rolls[0] + rolls[0].modifier if dim_cells and not impaired else total
        found = []
        for key, trap in sorted(self.state.get("traps", {}).items()):
            check_total = total if position(trap["pos"]) in dim_cells else bright_total
            if (trap.get("armed") and not trap.get("discovered") and check_total >= trap["discover_dc"]
                    and visible_cell(self.state, self.grid, actor, trap["pos"])
                    and distance_ft(origin, trap["pos"]) <= 30
                    and self.cell_known_to_player(trap["pos"])):
                trap["discovered"] = True
                found.append((key, trap))
        revealed = []
        if m26_enabled(self.state):
            for effect in active_area_effects(self.state, "spike_growth"):
                if actor not in effect["recognized_by"] and any(
                    visible_cell(self.state, self.grid, actor, cell)
                    and (total if skill == "perception" and position(cell) in dim_cells
                         else bright_total if skill == "perception" else total) >= effect["save_dc"]
                    for cell in effect["cells"]
                ):
                    effect["recognized_by"].append(actor)
                    revealed.append(effect)
        success = bool(found or revealed)
        self.event("search_check", actor, rolls=rolls, ability=ability, skill=skill, total=total, success=success,
                   **({"bright_total": bright_total} if dim_cells else {}), **self.jack_roll_details(actor, skill),
                   summary=f"{self.name(actor)}仔细搜查了周围。" if success else "你仔细搜查一番，没有发现异常。")
        for effect in revealed:
            self.event("spike_growth_revealed", actor, public=actor == self.state.get("player_id"),
                       spell_id="spike_growth", cast_id=effect.get("cast_id"), summary="你识破了伪装的荆棘。")
        for key, trap in found:
            self.event("trap_discovered", actor, trap_id=key, pos=trap["pos"], name=trap["name"],
                       summary=f"{self.name(actor)}发现了{trap['name']}。")
        if not self.combat():
            self.explore_seconds(6)

    def disarm_trap(self, actor, args):
        self.keys(args, "target")
        key = args.get("target")
        trap = self.state.get("traps", {}).get(key) if isinstance(key, str) else None
        reason = trap_disarm_refusal(self.state, self.grid, actor, trap)
        require(reason is None, reason)
        self.mundane_action(actor)
        proficient = "thieves_tools" in self.actors[actor].get("tool_proficiencies", ())
        modifier = self.modifier(actor, "dex") + (self.proficiency(actor) if proficient else 0)
        _, total, rolls = self.ability_check_roll(actor, "dex", modifier)
        dc = trap["disarm_dc"]
        success = total >= dc
        self.event("disarm_trap", actor, rolls=rolls, trap_id=key, dc=dc, total=total, success=success)
        if success:
            trap["armed"] = False
        summary = f"{self.name(actor)}解除了{trap['name']}。" if success else f"{self.name(actor)}未能解除{trap['name']}。"
        self.event("trap_disarmed" if success else "trap_disarm_failed", actor, trap_id=key, summary=summary)
        if not self.combat():
            self.explore_seconds(6)

    def cell_known_to_player(self, cell):
        player = self.state.get("player_id")
        return player is None or visible_cell(self.state, self.grid, player, cell)

    def trap_trigger(self, actor):
        row = self.actors[actor]
        cell = row["pos"]
        triggered = False
        for key, trap in sorted(self.state.get("traps", {}).items()):
            if (not trap.get("armed") or list(trap["pos"]) != cell or not encounter.in_play(row)
                    or "dead" in self.conditions(actor)):
                continue
            triggered = True
            trap["armed"] = False
            reveal = actor == self.state.get("player_id") or self.cell_known_to_player(cell) and self.visible(actor)
            if reveal:
                trap["discovered"] = True
            self.event("trap_triggered", actor, trap_id=key, pos=cell, public=reveal,
                       summary=f"{self.name(actor)}触发了{trap['name']}。")
            saved = self.saving_throw(actor, "dex", trap["save_dc"], kind="trap_save", trap_id=key, public=reveal)
            roll = self.roller(actor, private=not reveal).dice(trap["damage"])
            amount = roll.total // 2 if saved else roll.total
            if amount:
                self.damage(None, actor, amount, trap["damage_type"], rolls=[roll],
                            anonymous_source=self.grid.lighting_enabled and not reveal)
            adverse = trap.get("on_failed_save") or {}
            duration = adverse.get("duration_sec")
            if (not saved and adverse.get("condition") == "poisoned" and type(duration) is int and duration > 0
                    and "dead" not in self.conditions(actor) and "poisoned" not in row.get("condition_immunities", ())):
                self.add_effect("poisoned", actor, [actor], condition="poisoned", duration_sec=duration, public=reveal)
                self.event("condition_applied", actor, public=reveal, condition="poisoned",
                           summary=f"{self.name(actor)}中毒了。")
        return triggered

    def oil_at(self, cell):
        x, y = position(cell)
        return self.effects.get(f"oil:{x},{y}")

    def use_oil(self, actor, args):
        self.keys(args, "item_id", "action", "target", "pos")
        self.able(actor)
        if self.combat():
            self.active(actor)
        row = self.actors[actor]
        item = self.state["objects"].get(args.get("item_id"), {})
        require(item.get("equipment_id") == "oil_flask" and item.get("holder") == actor
                and not item.get("spent"), "oil_not_held")
        origin = row["pos"]
        action = args.get("action")
        if action == "pour":
            dest = position(args.get("pos"))
            require("target" not in args and distance_ft(origin, dest) <= 5
                    and self.grid.has_clear_path(origin, dest) and dest not in self.grid.movement_blocked,
                    "invalid_oil_space")
            require(self.oil_at(dest) is None, "already_oiled")
            self.spend(actor, "action")
            item.update(spent=True, holder=None, pos=None, zone=None)
            self.effects[f"oil:{dest[0]},{dest[1]}"] = {
                "kind": "oil", "owner": actor, "targets": [], "pos": list(dest), "concentration": False,
            }
            self.event("oil_poured", actor, pos=list(dest), summary=f"{self.name(actor)}在地上倒了一瓶灯油。")
            self.ignite_ember_surface(dest)
            if not self.combat():
                self.explore_seconds(6)
            return
        target = args.get("target")
        require(action == "throw" and "pos" not in args and isinstance(target, str)
                and target in self.actors and "dead" not in self.conditions(target), "invalid_oil_target")
        dest = self.actors[target]["pos"]
        cover = self.grid.cover_bonus(origin, dest)
        require(cover is not None and distance_ft(origin, dest) <= 20, "invalid_oil_target")
        self.spend(actor, "action")
        item.update(spent=True, holder=None, pos=None, zone=None)
        self.reveal(actor, "noise")
        self.event("oil_thrown", actor, target, summary=f"{self.name(actor)}掷出一瓶灯油。")
        self.mark_hostility(actor, [target])
        if self.is_enemy(actor, target):
            self.maintain_rage(actor, "enemy_save")
        if not self.saving_throw(target, "dex", 8 + self.modifier(actor, "dex") + self.proficiency(actor),
                                 extra=cover, cover_bonus=cover):
            for effect_id, effect in list(self.effects.items()):
                if effect["kind"] == "oil_coating" and target in effect["targets"]:
                    self.remove_effect(effect_id, "renewed")
            self.add_effect("oil_coating", actor, [target], duration_sec=60)
        if not self.combat() and not self.state.get("hostile_opener"):
            self.explore_seconds(6)

    def ignite_oil(self, actor, patch, *, visible_hostility_only=False, public=None):
        if "ignited_by" in patch:
            return
        patch.update(ignited_by=actor, expires_at_sec=self.state["clock_sec"] + 12, damaged_on={})
        if self.combat():
            patch["expires_at_turn_end"] = self.state["turn_id"] + 2 * len(self.state["encounter"]["order"])
        self.mark_hostility(actor, [person for person, row in self.actors.items()
                                    if row["pos"] == patch["pos"] and (not visible_hostility_only or self.visible(person))])
        self.event("oil_ignited", actor, pos=patch["pos"],
                   public=self.cell_known_to_player(patch["pos"]) if public is None else public,
                   summary="地上的灯油燃了起来。")
        self.ignite_web(patch["pos"], public=public)

    def expire_oil(self, *, at_turn_end=False):
        for key, patch in list(self.effects.items()):
            if patch["kind"] != "oil" or "ignited_by" not in patch:
                continue
            if self.combat() and "expires_at_turn_end" in patch:
                expired = at_turn_end and self.state["turn_id"] >= patch["expires_at_turn_end"]
            else:
                expired = self.state["clock_sec"] >= patch["expires_at_sec"]
            if expired:
                del self.effects[key]
                actor = self.state.get("player_id")
                origin = self.actors.get(actor, {}).get("pos")
                if actor is None or origin is not None and self.grid.can_see(origin, patch["pos"]):
                    self.event("oil_expired", pos=patch["pos"], summary="地上的灯油烧尽了。")

    def oil_hazard(self, actor):
        row = self.actors[actor]
        if not row.get("pos") or "dead" in self.conditions(actor):
            return
        patch = self.oil_at(row["pos"])
        if patch is None or "ignited_by" not in patch:
            return
        turn = self.state["turn_id"]
        if patch["damaged_on"].get(actor) != turn:
            patch["damaged_on"][actor] = turn
            self.damage(patch["ignited_by"], actor, 5, "fire", environmental=True)

    def cast_grease(self, actor, spell, slot, anchor, dc, options):
        origin = position(self.actors[actor]["pos"])
        covered = grease_footprint(self.grid, origin, anchor, spell.range_ft)
        affected = self.spell_area_targets(covered)
        options = self.bind_heightened(actor, options, affected, area=True)
        cast = self.spend_spell(actor, "grease", spell, slot, **options)
        context = self.spell_save_context(actor, "grease", dc, cast)
        context.pop("owner")
        key = self.add_effect("grease", actor, [], duration_sec=spell.duration_sec,
                              cells=[list(cell) for cell in covered], entered_on={}, **context)
        self.grid = tactical_grid(self.state)
        self.mark_hostility(actor, affected)
        self.event("grease_created", actor, summary="地面覆上一层滑腻的油脂。")
        for person in sorted(affected):
            self.grease_save(person, self.effects[key], "cast")

    def grease_entry(self, actor, *, before=None, trigger="enter"):
        row = self.actors[actor]
        if row.get("pos") is None or "dead" in self.conditions(actor):
            return
        current_pos = row["pos"]
        areas = [area for area in self.effects.values()
                 if area["kind"] == "grease" and current_pos in area.get("cells", ())]
        if trigger == "enter":
            turn_id = self.state["turn_id"]
            areas = [area for area in areas if list(before) not in area["cells"]
                     and area["entered_on"].get(actor) != turn_id]
            for area in areas:
                area["entered_on"][actor] = turn_id
        if areas:
            selected = max(areas, key=self.effect_save_dc)
            self.mark_hostility(selected["owner"], [actor])
            self.grease_save(actor, selected, trigger)

    def grease_save(self, actor, area, trigger):
        success = self.spell_save(actor, "dex", area, kind="grease_save", trigger=trigger)
        row = self.actors[actor]
        if not success and "prone" not in self.conditions(actor) and "prone" not in row.get("condition_immunities", ()):
            row["conditions"] = [*row["conditions"], "prone"]
            self.event("condition_applied", actor, condition="prone", summary=f"{self.name(actor)}滑倒了。")

    def cast_web(self, actor, spell, slot, anchor, dc, options):
        cells = web_footprint(self.grid, self.actors[actor]["pos"], anchor, spell.range_ft)
        require(cells, "invalid_web_anchor")
        affected = [person for person in self.spell_area_targets(cells) if encounter.in_play(self.actors[person])]
        options = self.bind_heightened(actor, options, affected, area=True)
        cast = self.spend_spell(actor, "web", spell, slot, **options)
        context = self.spell_save_context(actor, "web", dc, cast)
        context.pop("owner")
        web_id = self.add_effect("web", actor, [], concentration=True, duration_sec=spell.duration_sec,
                                 cells=[list(cell) for cell in cells], condition="restrained", checked_on={}, burning={},
                                 **context)
        web = self.effects[web_id]
        self.grid = tactical_grid(self.state)
        self.event("web_created", actor, summary="粘稠的蛛网铺展开来。")
        for cell in cells:
            if self.grid.hazards.get(cell) == "ember":
                self.ignite_ember_surface(cell)
            elif (patch := self.oil_at(cell)) and "ignited_by" in patch:
                self.ignite_web(cell)
        self.mark_hostility(actor, affected)
        for person in sorted(affected):
            self.web_save(person, web, "cast")

    def cast_entangle(self, actor, spell, slot, anchor, dc, options):
        cells = web_footprint(self.grid, self.actors[actor]["pos"], anchor, spell.range_ft,
                              invalid_anchor="invalid_entangle_anchor")
        require(cells, "invalid_entangle_anchor")
        affected = [person for person in self.spell_area_targets(cells) if person != actor]
        options = self.bind_heightened(actor, options, affected, area=True)
        cast = self.spend_spell(actor, "entangle", spell, slot, **options)
        context = self.spell_save_context(actor, "entangle", dc, cast)
        context.pop("owner")
        footprint = [list(cell) for cell in cells]
        key = self.add_effect("entangle", actor, [], concentration=True, duration_sec=spell.duration_sec,
                              cells=footprint, condition="restrained", **context)
        self.grid = tactical_grid(self.state)
        viewer = self.state.get("player_id")
        shown = [list(cell) for cell in cells if viewer is None or visible_cell(self.state, self.grid, viewer, cell)]
        anchor_known = viewer in (None, actor) or visible_cell(self.state, self.grid, viewer, anchor)
        self.event("entangle_created", actor, public=anchor_known or bool(shown), cells=shown,
                   duration_sec=spell.duration_sec, **({"pos": list(anchor)} if anchor_known else {}),
                   summary="纠缠术催生的藤蔓铺展开来。")
        self.mark_hostility(actor, [person for person in affected if self.visible(person)])
        for person in sorted(affected):
            saved = self.spell_save(person, "str", self.effects[key], kind="entangle_save", source=actor)
            if not saved and "restrained" not in self.actors[person].get("condition_immunities", ()):
                self.effects[key]["targets"].append(person)

    def cast_fog_cloud(self, actor, spell, slot, anchor, options):
        origin = self.actors[actor]["pos"]
        require(fog_cloud_anchor_ok(self.grid, origin, anchor, spell.range_ft), "invalid_fog_cloud_anchor")
        radius = slot * 20
        cells = self.grid.circle_cells(anchor, radius)
        self.spend_spell(actor, "fog_cloud", spell, slot, radius_ft=radius, **options)
        self.add_effect("fog_cloud", actor, [], concentration=True, duration_sec=spell.duration_sec,
                        cells=[list(cell) for cell in cells], slot_level=slot, radius_ft=radius)
        self.grid = tactical_grid(self.state)
        self.event("fog_cloud_created", actor, spell_id="fog_cloud", slot_level=slot, radius_ft=radius,
                   summary=f"云雾术形成了一片半径 {radius} 英尺的浓雾。")

    def web_save(self, actor, web, trigger):
        turn = self.state["turn_id"]
        if (actor in web["targets"] or web["checked_on"].get(actor) == turn
                or "restrained" in self.actors[actor].get("condition_immunities", ())):
            return
        web["checked_on"][actor] = turn
        if not self.spell_save(actor, "dex", web, kind="web_save", trigger=trigger):
            web["targets"].append(actor)
            self.event("web_restrained", actor, summary=f"{self.name(actor)}被蛛网束缚了。")

    def web_entry(self, actor, before=None):
        row = self.actors[actor]
        if row.get("pos") is None or not encounter.in_play(row) or "dead" in self.conditions(actor):
            return
        for web in webs_at(self.state, row["pos"]):
            if before is None or list(before) not in web["cells"]:
                self.web_save(actor, web, "start" if before is None else "enter")

    def web_release(self, actor, web, reason):
        web["targets"].remove(actor)
        self.event("web_released", actor, reason=reason, summary=f"{self.name(actor)}解除了蛛网束缚。")

    def refresh_web_targets(self):
        for web in self.effects.values():
            if web["kind"] != "web":
                continue
            for actor in list(web["targets"]):
                if self.actors[actor]["pos"] not in web["cells"]:
                    self.web_release(actor, web, "left_web")

    def escape_web(self, actor, args):
        self.escape_restraint(actor, args, "web", "web_escape", "蛛网")

    def escape_entangle(self, actor, args):
        self.escape_restraint(actor, args, "entangle", "escape_entangle", "藤蔓纠缠")

    def escape_restraint(self, actor, args, kind, event, label):
        self.keys(args)
        key = effect_key(self.state, actor, kind)
        if kind == "entangle":
            reason = entangle_escape_refusal(self.state, actor)
            require(reason is None, reason)
            self.spend(actor, "action")
        else:
            require(key is not None, "not_restrained_by_web")
            self.mundane_action(actor)
        effect = self.effects[key]
        dc = self.effect_save_dc(effect)
        _, total, rolls = self.ability_check_roll(actor, "str", self.skill_modifier(actor, "str", "athletics"))
        success = total >= dc
        outcome = "挣脱了" if success else "未能挣脱"
        self.event(event, actor, rolls=rolls, dc=dc, ability="str", skill="athletics", total=total,
                   **self.jack_roll_details(actor, "athletics"),
                   success=success, summary=f"{self.name(actor)}{outcome}{label}。")
        if success:
            effect["targets"].remove(actor)
        if not self.combat():
            self.explore_seconds(6)

    def ignite_web(self, cell, *, public=None):
        x, y = position(cell)
        key = f"{x},{y}"
        fire = burning_web_at(self.state, cell)
        ignited = False
        for web in webs_at(self.state, cell):
            if key in web["burning"]:
                continue
            if fire is None:
                fire = {"pos": list(cell), "expires_at_sec": self.state["clock_sec"] + 6, "damaged": []}
                if self.combat():
                    fire["expires_at_turn_end"] = self.state["turn_id"] + len(self.state["encounter"]["order"])
            web["burning"][key] = deepcopy(fire)
            ignited = True
        if ignited:
            self.event("web_ignited", pos=list(cell), public=self.cell_known_to_player(cell) if public is None else public,
                       summary="一格蛛网燃烧起来了。")

    def burning_web_damage(self, actor):
        row = self.actors[actor]
        cell = row.get("pos")
        if cell is None or "dead" in self.conditions(actor):
            return
        fire = burning_web_at(self.state, cell)
        if fire is None or actor in fire["damaged"]:
            return
        x, y = position(cell)
        for web in webs_at(self.state, cell):
            if burning := web["burning"].get(f"{x},{y}"):
                burning["damaged"].append(actor)
        roll = self.roller(actor).dice("2d4")
        self.damage(None, actor, roll.total, "fire", rolls=[roll])

    def expire_burning_web(self, *, at_turn_end=False):
        burned = set()
        for effect_id, web in list(self.effects.items()):
            if web["kind"] != "web":
                continue
            for key, fire in list(web["burning"].items()):
                if self.combat() and "expires_at_turn_end" in fire:
                    expired = at_turn_end and self.state["turn_id"] >= fire["expires_at_turn_end"]
                else:
                    expired = self.state["clock_sec"] >= fire["expires_at_sec"]
                if expired:
                    web["cells"].remove(fire["pos"])
                    del web["burning"][key]
                    burned.add(position(fire["pos"]))
            if not web["cells"]:
                self.remove_effect(effect_id, "burned")
        if burned:
            self.grid = tactical_grid(self.state)
            self.refresh_web_targets()
            for cell in sorted(burned):
                self.event("web_burned", pos=list(cell), public=self.cell_known_to_player(cell),
                           summary="燃烧的蛛网化为了灰烬。")

    def ignite_ember_surface(self, cell):
        if self.grid.hazards.get(position(cell)) != "ember":
            return
        if (patch := self.oil_at(cell)) and "ignited_by" not in patch:
            self.ignite_oil(None, patch)
        else:
            self.ignite_web(cell)

    def ember_hazard(self, actor):
        row = self.actors[actor]
        cell = row.get("pos")
        if cell is None or self.grid.hazards.get(position(cell)) != "ember":
            return
        self.ignite_ember_surface(cell)
        if "dead" in self.conditions(actor) or row.get("ember_damage_turn") == self.state["turn_id"]:
            return
        row["ember_damage_turn"] = self.state["turn_id"]
        roll = self.roller(actor).dice("1d4")
        self.damage(None, actor, roll.total, "fire", rolls=[roll], kind="ember_damage")

    def enter_ground(self, actor, before, *, trigger_trap=True, teleport=False):
        triggered = trigger_trap and self.trap_trigger(actor)
        self.ember_hazard(actor)
        self.oil_hazard(actor)
        if encounter.in_play(self.actors[actor]) and "dead" not in self.conditions(actor):
            self.grease_entry(actor, before=before)
            self.web_entry(actor, before=before)
        return (not teleport and m26_enabled(self.state) and self.spike_growth_entry(actor, before)) or triggered

    def spike_growth_entry(self, actor, before):
        row = self.actors[actor]
        dest = row.get("pos")
        if dest is None or before is None or distance_ft(before, dest) != 5 or "dead" in self.conditions(actor):
            return False
        effects = [effect for effect in active_area_effects(self.state, "spike_growth") if list(dest) in effect["cells"]]
        if not effects:
            return False
        effect = max(effects, key=lambda row: row["expires_at_sec"])
        viewer = self.state.get("player_id")
        shown = self.visible(actor) and visible_cell(self.state, self.grid, viewer, dest)
        cast_view = {person for person in self.actors if self.visible(person)}
        if not shown:
            cast_view.discard(actor)
        before_conditions = self.conditions(actor)
        with self.area_events(visible_actors=cast_view):
            roll = self.roller(actor, private=not shown).dice("2d4")
            dealt = self.damage(None, actor, roll.total, "piercing", rolls=[roll], kind="spike_growth_damage",
                                environmental=True, anonymous_source=not shown, spike_growth=True,
                                spell_id="spike_growth", cast_id=effect.get("cast_id"))
            if dealt:
                witnesses = [viewer_id for viewer_id in self.actors if viewer_id == actor or (
                    actor_visible(self.state, self.grid, viewer_id, actor)
                    and visible_cell(self.state, self.grid, viewer_id, dest)
                )]
                # A hidden victim never reveals an area to the public viewer by taking damage.
                if not shown and viewer != actor and viewer in witnesses:
                    witnesses.remove(viewer)
                for viewer_id in sorted(witnesses):
                    if viewer_id not in effect["recognized_by"]:
                        effect["recognized_by"].append(viewer_id)
                        self.event("spike_growth_revealed", viewer_id, public=viewer_id == viewer,
                                   spell_id="spike_growth", cast_id=effect.get("cast_id"),
                                   summary="你识破了伪装的荆棘。")
        return row["hp"] <= 0 or bool((self.conditions(actor) - before_conditions) & _NO_ACTION)

    def maneuver(self, actor, args):
        self.keys(args, "maneuver", "bonus", "action_source")
        action_source = args.get("action_source")
        kind = args.get("maneuver")
        require(kind in ("dash", "disengage", "dodge", "stand", "hide"), "unsupported_maneuver")
        bonus = args.get("bonus", False)
        row = self.actors[actor]
        traits = row.get("traits", ())
        cunning = "cunning_action" in traits or row.get("class_id") == "rogue" and row.get("level", 1) >= 2
        require(type(bonus) is bool and (not bonus
                or kind in ("dash", "disengage", "hide") and cunning
                or kind == "disengage" and "nimble_escape" in traits), "bonus_unavailable")
        if action_source == "haste":
            require(kind in _HASTE_MANEUVERS and not bonus, "invalid_haste_action")
            require(haste_action_available(self.state, actor), "haste_action_unavailable")
        exploring_hide = kind == "hide" and not bonus and self.state["mode"] == "exploration"
        if not exploring_hide:
            self.active(actor)
        if kind == "hide":
            self.hide(actor, "bonus" if bonus else "action", exploration=exploring_hide, action_source=action_source)
            return
        if kind == "stand":
            self.able(actor)
            cost = self.stand_cost(actor)
            require(cost is not None, "cannot_stand")
            row["resources"]["movement_ft"] -= cost
            row["moved_turn"] = self.state["turn_id"]
            row["conditions"] = [value for value in row["conditions"] if value != "prone"]
            self.event("maneuver", actor, maneuver=kind, cost_ft=cost, summary=f"{self.name(actor)}站了起来。")
            return
        self.spend_action(actor, action_source, resource="bonus" if bonus else "action")
        self.apply_maneuver(actor, kind)
        maneuver_zh = {"dash": "疾走", "disengage": "撤离", "dodge": "闪避"}.get(kind, kind)
        self.event("maneuver", actor, maneuver=kind, summary=f"{self.name(actor)}执行了{maneuver_zh}。")

    def apply_maneuver(self, actor, kind):
        if kind == "dash":
            self.actors[actor]["resources"]["movement_ft"] += self.speed(actor)
            if m24_enabled(self.state) or m25_enabled(self.state):
                row = self.actors[actor]
                row["m24_dashes"] = row.get("m24_dashes", 0) + 1
        else:
            phase = "start" if kind == "dodge" else "end"
            self.add_effect(kind, actor, [actor], turn_boundary=[actor, phase])

    def hide(self, actor, resource, *, exploration, action_source=None):
        self.able(actor)
        require(hide_geometry(self.state, self.grid, actor), "observed_hide")
        if encounter.status(self.state) == "paused":
            require(self.current_actor() == actor, "not_active_turn")
        if not exploration or encounter.status(self.state) == "paused":
            self.spend_action(actor, action_source, resource=resource)
        modifier = self.skill_modifier(actor, "dex", "stealth")
        dc = 15
        _, total, rolls = self.ability_check_roll(actor, "dex", modifier,
                                                disadvantage=self.actors[actor].get("stealth_disadvantage", False))
        success = total >= dc
        if exploration:
            self.explore_seconds(6)
        self.event("hide_check", actor, rolls=rolls, ability="dex", skill="stealth", dc=dc,
                   **self.jack_roll_details(actor, "stealth"),
                   success=success, total=total, summary=f"{self.name(actor)}的隐匿检定{'成功' if success else '失败'}。")
        if success:
            hidden = next((effect for effect in self.effects.values()
                           if effect["kind"] == "hidden" and effect["owner"] == actor), None)
            if hidden is None:
                self.add_effect("hidden", actor, [actor], condition="invisible", detection_dc=total)
            else:
                hidden["detection_dc"] = total
            self.event("hidden_started", actor, summary=f"{self.name(actor)}藏了起来。")

    def stand_cost(self, actor):
        row = self.actors[actor]
        speed = self.speed(actor)
        cost = (speed + 1) // 2
        if "prone" in row["conditions"] and speed > 0 and cost <= row["resources"]["movement_ft"]:
            return cost
        return None

    def occupied(self, actor, *, also_exclude=None):
        return {position(row["pos"]) for other, row in self.actors.items()
                if other not in (actor, also_exclude) and row.get("pos") is not None and not row.get("dead")}

    def friendly_cells(self, actor):
        if encounter.companion(self.state) is None:
            return set()
        return {position(row["pos"]) for other, row in self.actors.items()
                if other != actor and row.get("team") == self.actors[actor].get("team")
                and row.get("pos") is not None and not row.get("dead")}

    def step_cost(self, actor, start, end, *, grid=None):
        cost = (grid or self.grid).step_cost_ft(start, end)
        if cost is not None:
            cost += crawl_cost(self.state, actor)
        return cost

    def drag_cost(self, actor, target):
        size = size_rank(self.actors[target])
        return 0 if size == _SIZE_RANK["tiny"] or size <= size_rank(self.actors[actor]) - 2 else 5

    def half_speed_move(self, actor, destination, feature, *, then=None):
        path = half_speed_paths(self.state, self.grid, actor).get(destination)
        if not path:
            return then
        return {"kind": "move", "actor": actor, "path": path, "processed": [],
                "exploration": not self.combat(), "free_movement_ft": self.speed(actor) // 2,
                "movement_feature": feature, "then": then}

    def move(self, actor, args):
        self.keys(args, "to", "path", "drag")
        exploration = self.state["mode"] == "exploration"
        if not exploration:
            self.active(actor)
        require(self.speed(actor) > 0, "cannot_move")
        drag = args.get("drag", False)
        require(type(drag) is bool, "invalid_drag")
        start = position(self.actors[actor]["pos"])
        grapple = effect_key(self.state, actor, "grapple", owner=True) if drag else None
        require(not drag or grapple is not None, "not_grappling")
        target = self.effects[grapple]["targets"][0] if grapple else None
        trailing = position(self.actors[target]["pos"]) if target else None
        occupied = self.occupied(actor, also_exclude=target)
        if self.private_dice is not None:
            viewer = self.state.get("player_id") if self.actors[actor].get("team") == "party" else actor
            occupied = {position(row["pos"]) for key, row in self.actors.items()
                        if key not in (actor, target) and row.get("pos") is not None and not row.get("dead")
                        and actor_visible(self.state, self.grid, viewer, key)}
        # A hidden friend must not reject a destination during preview. The stepper
        # still checks real occupancy before entering or stopping on any square.
        friends = self.friendly_cells(actor) & occupied if not target else set()
        blocked = occupied - friends
        surcharge = self.drag_cost(actor, target) if target else 0
        planning_grid = self.grid
        if m26_enabled(self.state):
            planning_grid = tactical_grid(self.state, observer=viewer)
        public_walk = None
        if self.grid.lighting_enabled and actor == self.state.get("player_id"):
            public_walk = {cell for cell in self.grid.cells if known_footing(self.state, self.grid, actor, cell)}
        if "path" in args:
            require("to" not in args and isinstance(args["path"], list), "invalid_path")
            path = [position(p) for p in args["path"]]
            if public_walk is not None:
                boundary = next((i for i, cell in enumerate(path) if cell not in public_walk), len(path))
                if boundary < len(path):
                    path = path[:boundary]
                    require(path, "blocked_path")
        else:
            dest = position(args.get("to"))
            path = planning_grid.path(start, dest, occupied=blocked, first_blocked=trailing,
                                  extra_ft=crawl_cost(self.state, actor) + surcharge, pass_through=friends,
                                  allowed=public_walk)
            if path is None and public_walk is not None and dest not in occupied and not target:
                # A dark destination can only guide movement to the closest confirmed foothold.
                allowance = None if exploration else self.actors[actor]["resources"]["movement_ft"]
                costs, previous = planning_grid.walk_costs(start, occupied=blocked, allowed=public_walk,
                                                       max_cost=allowance, extra_ft=crawl_cost(self.state, actor))
                candidates = [(distance_ft(cell, dest), cost, cell) for cell, cost in costs.items()
                              if cell not in friends and distance_ft(cell, dest) < distance_ft(start, dest)]
                if candidates:
                    cell = min(candidates)[-1]
                    path = []
                    while cell != start:
                        path.append(cell)
                        cell = previous[cell]
                    path.reverse()
        require(path is not None and (not path or path[-1] not in occupied), "blocked_path")
        total = 0
        for a, b in zip([start, *path], path):
            cost = self.step_cost(actor, a, b, grid=planning_grid)
            require(cost is not None and b not in blocked, "blocked_path")
            if target:
                require(b != trailing and a not in occupied and self.grid.step_cost_ft(trailing, a) is not None,
                        "blocked_path")
                trailing = a
            total += cost + surcharge
        if not exploration:
            require(total <= self.actors[actor]["resources"]["movement_ft"], "insufficient_movement")
        frame = {"kind": "move", "actor": actor, "path": [list(p) for p in path], "processed": [],
                 "exploration": exploration}
        if grapple:
            frame["grapple"] = grapple
        self.resume(frame)

    def follow_companion(self, origin, *, saw_ally=False, remaining=()):
        from .monster_ai import follow_path

        path = follow_path(self, origin, saw_ally=saw_ally, remaining=remaining)
        if path:
            self.resume({"kind": "move", "actor": "ally", "path": path, "processed": [],
                         "exploration": True, "following": True})

    def _opportunities(self, actor, before, after, processed, *, dragged=None):
        if self.effect_on(actor, "disengage"):
            return {}
        eligible = {}
        for reactor in self.state["encounter"]["order"]:
            row = self.actors[reactor]
            if (reactor in (actor, dragged) or reactor in processed or row.get("team") == self.actors[actor].get("team")
                    or not row["resources"]["reaction"] or self.conditions(reactor) & _NO_ACTION
                    or self.effect_on(reactor, "open_hand_addle")
                    or not actor_visible(self.state, self.grid, reactor, actor)):
                continue
            if self.private_dice is not None:
                if not self.grid.has_clear_path(row["pos"], before):
                    continue
                if reactor in ("ally", self.state.get("player_id")) and not self.visible(actor):
                    continue
                if reactor == "ally" and not self.visible(reactor):
                    continue
            for profile in self.attack_profiles(reactor).values():
                reach = profile.get("reach_ft")
                if reach is not None and distance_ft(row["pos"], before) <= reach < distance_ft(row["pos"], after):
                    eligible[reactor] = profile
                    break
        return eligible

    def step(self, frame):
        actor, path = frame["actor"], frame["path"]
        if not path:
            return frame.get("then")
        row = self.actors[actor]
        before, after = position(row["pos"]), position(path[0])
        if (self.grid.lighting_enabled and actor == self.state.get("player_id")
                and not known_footing(self.state, self.grid, actor, after)):
            self.finish_pass_through(frame)
            self.event("move_stopped", actor, pos=row["pos"], summary=f"{self.name(actor)}停在未确认的暗处前。")
            return frame.get("then")
        self.refresh_grapples()
        grapple = self.effects.get(frame.get("grapple"))
        target = grapple["targets"][0] if grapple else None
        trailing = position(self.actors[target]["pos"]) if target else None
        occupied = self.occupied(actor, also_exclude=target)
        if len(path) > 1 and not target:
            occupied -= self.friendly_cells(actor)
        cost = self.step_cost(actor, before, after)
        speed = self.speed(actor)
        exploration = frame.get("exploration", False)
        free_movement = frame.get("free_movement_ft")
        if target and cost is not None:
            cost += self.drag_cost(actor, target)
        if (cost is None or after in occupied or speed == 0
                or frame.get("grapple") and not grapple
                or target and (after == trailing or before in occupied
                               or self.grid.step_cost_ft(trailing, before) is None)
                or free_movement is not None and (free_movement < cost or self.conditions(actor) & _NO_ACTION)
                or free_movement is None and not exploration and row["resources"]["movement_ft"] < cost):
            self.finish_pass_through(frame)
            companion_move = actor == "ally" and encounter.companion(self.state) is not None
            if free_movement is None and self.private_dice is not None and actor != self.state.get("player_id") and not exploration:
                row["resources"]["movement_ft"] = 0
            self.event("move_stopped", actor, pos=row["pos"], public=not companion_move,
                       summary=f"{self.name(actor)}停在原处。")
            return frame.get("then")
        reactors = ({} if exploration or free_movement is not None else
                    self._opportunities(actor, before, after, frame["processed"], dragged=target))
        if self.private_dice is not None and len(reactors) > 1 and actor == self.state.get("player_id"):
            visible = {other: profile for other, profile in reactors.items() if self.visible(other)}
            reactors = visible or dict(list(reactors.items())[:1])
        if reactors:
            if len(reactors) > 1:
                choices = {f"opportunity:{i}": other for i, other in enumerate(reactors, 1)}
                options = [
                    PendingOption(key, self.name(other) if self.visible(other) else ("未现身的威胁" if self.private_dice is not None
                                                                                 else f"未现身的威胁 {i}"),
                                  "opportunity_attack")
                    for i, (key, other) in enumerate(choices.items(), 1)
                ]
                self.window("decision", actor, "选择先结算哪个借机攻击。", options,
                            {"kind": "order_opportunities", "move": frame, "reactors": reactors, "choices": choices})
            else:
                reactor, profile = next(iter(reactors.items()))
                self.opportunity(reactor, profile, frame)
            return None
        candidates = self.ready_before_movement(actor, target) if target else self.ready_before_movement(actor)
        visible_before = self.visible(actor)
        target_visible_before = target is not None and self.visible(target)
        saw_ally = (self.grid.lighting_enabled and exploration and actor == self.state.get("player_id")
                    and encounter.companion(self.state) is not None and self.visible("ally"))
        if after in self.friendly_cells(actor):
            frame.setdefault("last_open_cell", list(before))
        else:
            frame.pop("last_open_cell", None)
        self.place_actor(actor, after)
        if target:
            self.place_actor(target, before)
        self.refresh_grapples()
        self.refresh_web_targets()
        self.refresh_hidden()
        if free_movement is not None:
            frame["free_movement_ft"] -= cost
        elif not exploration:
            row["resources"]["movement_ft"] -= cost
        elif not frame.get("following"):
            self.explore_seconds(ceil(6 * cost / speed))
        row["moved_turn"] = self.state["turn_id"]
        omit_origin = self.private_dice is not None and not visible_before
        self.event("moved", actor, **({} if omit_origin else {"from_pos": list(before), "cost_ft": cost}),
                   to_pos=list(after), summary=f"{self.name(actor)}移到 {after}。",
                   **({"movement_feature": frame["movement_feature"]} if free_movement is not None else {}))
        self.expire_hand()
        triggered = self.enter_ground(actor, before, trigger_trap=actor != "ally"
                                      or encounter.companion(self.state) is None)
        if target:
            self.event("grapple_dragged", actor, target, to_pos=list(before),
                       **({"from_pos": list(trailing)}
                          if target_visible_before or self.private_dice is None else {}),
                       summary=f"{self.name(actor)}把{self.name(target)}拖到了 {before}。")
            triggered = self.enter_ground(target, trailing) or triggered
            self.refresh_grapples()
        self.illusion_on_move(actor)
        follow = {"kind": "move_arrival", "actor": actor, "halt": triggered,
                  "after": {**frame, "path": path[1:], "processed": []}}
        if actor == self.state.get("player_id") and encounter.companion(self.state) is not None:
            follow.update(party_trail_from=list(before), exploration=exploration)
            if saw_ally:
                follow["saw_ally"] = True
        follow = {"kind": "ready_reactions", "candidates": candidates, "after": follow}
        entries = {actor: before}
        if target:
            entries[target] = trailing
        return self.arrival_entries(actor, entries, follow)

    def arrival_entries(self, actor, entries, follow):
        # The landing and its newly encountered creatures share one aura
        # footprint, visibility snapshot and damage roll, before initiative.
        if (actor == self.state.get("player_id") and m24_enabled(self.state)
                and owned_effect(self.state, actor, "spirit_guardians")
                and (template_id := encounter.zone_template(self.state, actor))):
            self.spawn_encounter_actors(template_id)
        return self.moving_area_entries(entries, follow)

    def finish_pass_through(self, frame):
        if prior := frame.get("last_open_cell"):
            actor = frame["actor"]
            if prior == self.actors[actor]["pos"] or position(prior) in self.occupied(actor):
                return
            self.place_actor(actor, position(prior))

    def finish_move_arrival(self, frame):
        actor = frame["actor"]
        following = frame["after"]
        then = (following or {}).get("then")
        if not encounter.in_play(self.actors[actor]) or "dead" in self.conditions(actor):
            if following:
                self.finish_pass_through(following)
            return then
        if frame.get("halt") and following:
            self.finish_pass_through(following)
        if frame.get("party_trail_from") is not None and not frame["halt"]:
            trail = {position(cell) for cell in self.state.get("companion_trail", ())}
            trail.update((position(frame["party_trail_from"]), position(self.actors[actor]["pos"])))
            self.state["companion_trail"] = [list(cell) for cell in sorted(trail)]
            if frame.get("exploration"):
                self.follow_companion(frame["party_trail_from"], saw_ally=frame.get("saw_ally", False),
                                      remaining=following["path"] if self.grid.lighting_enabled else ())
        if (following and following.get("last_open_cell") and following["path"]
                and position(self.actors[actor]["pos"]) in self.friendly_cells(actor)):
            return following
        # A withdrawal taken during a reaction cannot switch the encounter
        # underneath the interrupted movement or attack continuation.
        if then is None and self.enter_encounter_zone(actor):
            if following and following["path"]:
                self.event("move_stopped", actor, pos=self.actors[actor]["pos"], summary="遭遇战打断了余下的移动。")
            return then
        return then if frame["halt"] else following

    def place_actor(self, actor, dest):
        if self.state.get("auto_monsters") and (
            actor == self.state.get("player_id") or actor == "ally" and encounter.companion(self.state) is not None
        ):
            from .monster_ai import remember_player
            remember_player(self)
        row = self.actors[actor]
        row["pos"] = list(dest)
        for effect in self.effects.values():
            if (effect["kind"] == "moonbeam" and actor in effect.get("shape_locked", ())
                    and position(dest) not in self.grid.circle_cells(effect["pos"], 5)):
                effect["shape_locked"].remove(actor)
        if self.state.get("auto_monsters") and encounter.companion(self.state) is not None:
            from .monster_ai import remember_player
            remember_player(self)
        for zone_id, zone in self.state["zones"].items():
            if "bounds" in zone and all(
                lo <= coordinate <= hi for (lo, hi), coordinate in zip(zip(*zone["bounds"]), dest)
            ):
                row["zone"] = zone_id
                break

    def resume(self, frame):
        while frame is not None:
            kind = frame["kind"]
            if kind == "move":
                frame = self.step(frame)
            elif kind == "attack_damage":
                frame = self.finish_attack(frame)
            elif kind == "attack_aftermath":
                frame = self.attack_aftermath(frame)
            elif kind == "repelling_blast":
                frame = self.repelling_step(frame)
            elif kind == "thunderwave_pushes":
                frame = self.thunderwave_pushes(frame)
            elif kind == "moonbeam_entries":
                frame = self.next_moonbeam_entry(frame)
            elif kind == "spirit_guardians_pulse":
                frame = self.spirit_guardians_pulse(frame)
            elif kind == "moonbeam_turn_end":
                if frame["dying"]:
                    self.finish_dying_turn(frame["actor"])
                else:
                    self.finish_turn(frame["actor"])
                frame = None
            elif kind == "flurry_of_blows":
                frame = self.flurry_strike(frame)
            elif kind == "rebuke_queue":
                frame = self.rebuke_queue(frame)
            elif kind == "missiles":
                frame = self.missiles(frame)
            elif kind == "scorching_rays":
                frame = self.scorching_rays(frame)
            elif kind == "eldritch_beams":
                frame = self.next_eldritch_beam(frame)
            elif kind == "ready_reactions":
                if frame.get("area_ready"):
                    with self.area_events():
                        frame = self.ready_reactions(frame)
                else:
                    frame = self.ready_reactions(frame)
            elif kind == "move_arrival":
                frame = self.finish_move_arrival(frame)
            elif kind == "monster_multiattack":
                frame = self.monster_strike(frame)
            elif kind == "multiattack":
                target = frame["target"]
                if (frame["remaining"] and not self.conditions(frame["actor"]) & _NO_ACTION
                        and encounter.in_play(self.actors[target]) and "dead" not in self.conditions(target)):
                    after = {**frame, "remaining": frame["remaining"] - 1}
                    frame = self.attack_frame(frame["actor"], target, frame["profile"], after=after)
                else:
                    frame = None
            elif kind == "exploration_tick":
                self.explore_seconds(frame["seconds"])
                frame = None
            else:
                raise IllegalCommand("invalid_continuation")

    def window(self, kind, responder, prompt, options, frame, rolls=None):
        window_id = f"{self.state['state_version'] + 1}:{self.state['event_seq'] + 1}"
        if self.private_area_active:
            frame = {**frame, "private_area": True}
        if m24_enabled(self.state) and self.area_visible_actors is not None:
            frame["area_visible_actors"] = sorted(self.area_visible_actors)
        self.state["pending"] = PendingWindow(window_id, kind, responder, prompt, tuple(options),
                                              frame, rolls or {}).to_dict()

    def open_ruling(self, actor, args, kind):
        self.keys(args, "spell_id", "slot_level", "target", "pos", "intent", "player_intent", "form")
        require(actor == self.state.get("player_id", "pc"), "invalid_actor")
        intent = args.get("player_intent", args.get("intent", ""))
        require(isinstance(intent, str) and 0 < len(intent.strip()) <= 1000, "invalid_intent")
        if self.combat():
            self.active(actor)
        self.able(actor)
        target = args.get("target")
        origin = self.actors[actor].get("pos")
        require(origin is not None, "invalid_position")
        if target is not None:
            require(isinstance(target, str) and target != actor and target in self.actors
                    and self.visible(target) and encounter.in_play(self.actors[target]), "unavailable_target")
        spell_id = args.get("spell_id") if kind == "cast_narrative_spell" else None
        outcome = None
        frame = {"kind": kind, "actor_id": actor, "target": target, "player_intent": intent.strip()}
        if kind == "cast_narrative_spell":
            require(isinstance(spell_id, str) and spell_id in NARRATIVE_TAG_KINDS, "spell_not_executable")
            spell = self.rules.spells[spell_id]
            default_slot = (pact_slot_level(self.actors[actor]) or spell.level) if spell.level else 0
            slot = args.get("slot_level", default_slot)
            require(type(slot) is int and (slot == 0 if spell.level == 0 else spell.level <= slot <= 9),
                    "invalid_slot_level")
            require(not ("V" in spell.components and actor_silenced(self.state, actor)), "silenced")
            targeted_spell = spell_id in ("charm_person", "suggestion")
            require(not targeted_spell or target is not None, "unavailable_target")
            if target is not None:
                self.check_target(actor, target, spell)
            if "pos" in args:
                cell = position(args["pos"])
                require(visible_cell(self.state, self.grid, actor, cell)
                        and self.grid.has_clear_path(origin, cell), "unavailable_target")
                require(distance_ft(origin, cell) <= spell.range_ft, "out_of_range")
            cast = self.spend_spell(actor, spell_id, spell, slot)
            frame.update(spell_id=spell_id, spell_name=spell.zh, spell_level=spell.level, slot_spent=slot)
            if targeted_spell:
                row = self.actors[target]
                caster_languages = self.actors[actor].get("languages")
                languages = row.get("languages")
                unheard = spell_id == "suggestion" and (
                    "deafened" in self.conditions(target) or not self.grid.sound_path(origin, row["pos"])
                    or languages is not None and not set(languages).intersection(
                        caster_languages if caster_languages is not None else ("common",)))
                if ("charmed" in row.get("condition_immunities", ()) or unheard
                        or spell_id == "charm_person" and row.get("creature_type") != "humanoid"):
                    outcome = "immune"
                else:
                    context = self.spell_save_context(actor, spell_id, 8 + self.spellcasting(actor)[1], cast)
                    advantage = spell_id == "charm_person" and self.combat() and self.is_enemy(actor, target)
                    outcome = "succeeded" if self.spell_save(
                        target, "wis", context, source=actor, spell_id=spell_id, advantage=advantage,
                    ) else "failed"
                    frame["save_dc"] = self.effect_save_dc(context)
        else:
            self.spend(actor, "action")
            if target is not None and ("deafened" in self.conditions(target)
                                       or not self.grid.sound_path(origin, self.actors[target]["pos"])):
                outcome = "immune"
            frame.update(spell_name="交涉", spell_level=0, slot_spent=0)
        frame["save_outcome"] = outcome
        self.event("narrative_spell_cast" if spell_id else "social_attempt", actor, target,
                   spell_id=spell_id, slot_spent=frame["slot_spent"], save_outcome=outcome)
        self.window("awaiting_ruling", actor, "", [], frame)

    def finalize_ruling(self, args):
        pending = self.state.get("pending")
        pending_id = args["pending_id"]
        require(isinstance(pending_id, str) and bool(pending_id) and pending is not None
                and pending["kind"] == "awaiting_ruling" and pending["pending_id"] == pending_id,
                "stale_pending")
        payload = args["ruling_payload"]
        require(isinstance(payload, dict), "invalid_ruling")
        ruling = payload.get("ruling")
        require(isinstance(ruling, str) and ruling in ("accept", "partial", "bounded_refusal", "resisted", "concentration_broken"),
                "invalid_ruling")
        frame = pending["continuation"]
        actor, target, spell_id = frame["actor_id"], frame["target"], frame.get("spell_id")
        if frame["save_outcome"] in ("immune", "succeeded"):
            ruling = "resisted"
        self.state["pending"] = None
        tag = payload.get("bound_tag", payload.get("scene_tag"))
        if ruling in ("accept", "partial") and (spell_id is not None or tag is not None):
            if tag is not None:
                require(isinstance(tag, dict), "invalid_scene_tag")
                kind = tag.get("kind")
                label = tag.get("label", tag.get("summary_zh"))
                require(isinstance(kind, str) and kind in NARRATIVE_TAG_KINDS[spell_id]
                        and isinstance(label, str) and 0 < len(label.strip()) <= 48
                        and re.search(r"[㐀-鿿]", label)
                        and not any(char in label for char in "\r\n")
                        and not _COORDINATE_TEXT.search(label), "invalid_scene_tag")
            spell = self.rules.spells.get(spell_id)
            effect_id = self.add_effect(
                f"narrative_{spell_id or 'social_attempt'}", actor, [target] if target else [],
                duration_sec=spell.duration_sec if spell else 60,
                concentration=bool(spell and spell.concentration), event_target=target, spell_id=spell_id,
                slot_level=frame["slot_spent"],
                **({"condition": "charmed"} if spell_id == "charm_person" else {}),
            )
            if tag is not None:
                tags = self.state.get("scene_tags", [])
                self.state["scene_tags"] = [*tags, {
                    "id": effect_id, "effect_id": effect_id, "kind": kind, "label": label.strip(),
                    "spell_name": frame["spell_name"], "concentration": bool(spell and spell.concentration),
                }][-5:]
        self.event("narrative_ruling", actor, target, ruling=ruling, spell_id=spell_id)
        if not self.combat() and self.state["mode"] == "exploration":
            self.explore_seconds(6, stop_on_aid=True)

    def opportunity(self, reactor, profile, move):
        args = {"target": move["actor"]}
        instance = profile.get("weapon_instance_id")
        frozen_weapon = {"weapon_id": profile["weapon_id"]} if instance and m27_enabled(self.state) else {}
        options = [PendingOption("opportunity_attack", "借机攻击", "attack",
                                 {**args, **frozen_weapon, **({"weapon_instance_id": instance} if instance else {})})]
        if not instance and reactor == self.state.get("player_id"):
            dest = self.actors[move["actor"]]["pos"]
            for oid in self.state["objects"]:
                item = weapon_instance(self.state, reactor, oid)
                if item is None:
                    continue
                weapon = item["weapon_id"]
                frozen_weapon = {"weapon_id": weapon} if m27_enabled(self.state) else {}
                reach = self.rules.weapons[weapon].get("reach_ft")
                if reach is not None and distance_ft(self.actors[reactor]["pos"], dest) <= reach:
                    options.append(PendingOption(f"opportunity_attack:{oid}", f"用{item['name']}借机攻击", "attack",
                                                 {**args, **frozen_weapon, "weapon_instance_id": oid}))
        options.append(PendingOption("pass", "放弃", "pass"))
        self.window("reaction", reactor, "是否发动借机攻击？", options,
                    {"kind": "opportunity", "move": move, "profile": profile})

    def respond(self, actor, args):
        self.keys(args, "pending_id", "option_id")
        pending = self.state["pending"]
        choice = args.get("option_id")
        option = next((opt for opt in pending["options"] if opt["option_id"] == choice), None)
        require(actor == pending["responder_id"] and args.get("pending_id") == pending["pending_id"]
                and option is not None, "invalid_pending_choice")
        frame = pending["continuation"]
        self.state["pending"] = None
        if frame["kind"] == "order_opportunities":
            reactor = frame.get("choices", {}).get(choice, choice)
            self.opportunity(reactor, frame["reactors"][reactor], frame["move"])
            return
        if frame["kind"] == "opportunity":
            move = frame["move"]
            move["processed"].append(actor)
            if option["command_kind"] == "attack":
                profile = frame["profile"]
                if instance := option["args"].get("weapon_instance_id"):
                    weapon = option["args"].get("weapon_id") if m27_enabled(self.state) else "mace"
                    profile = self.weapon_attack_profile(actor, weapon, weapon_instance_id=instance)
                    require(profile is not None and "reach_ft" in profile, "weapon_unavailable")
                self.spend(actor, "reaction")
                source = {"action_source": "opportunity"} if m27_enabled(self.state) else {}
                self.start_attack(actor, move["actor"], {**profile, **source}, after=move)
            else:
                self.resume(move)
            return
        if frame["kind"] == "cleave":
            self.respond_cleave(actor, frame, option)
            return
        if frame["kind"] == "ready_response":
            self.respond_ready(actor, frame, choice)
            return
        if frame["kind"] == "counterspell":
            self.respond_counterspell(actor, frame, option)
            return
        if frame["kind"] == "hellish_rebuke":
            if "area_visible_actors" in frame:
                with self.area_events(visible_actors=frame["area_visible_actors"]):
                    after = self.respond_rebuke(actor, frame, option)
                self.resume(after)
            else:
                self.resume(self.respond_rebuke(actor, frame, option))
            return
        if frame["kind"] == "stunning_strike":
            self.respond_stunning_strike(actor, frame["attack"], choice)
            return
        if frame["kind"] == "cunning_strike":
            attack = frame["attack"]
            attack["cunning_choice"] = choice.split(":", 1)[0]
            if "destination" in option["args"]:
                attack["cunning_destination"] = option["args"]["destination"]
            self.resume(self.finish_attack(attack))
            return
        if frame["kind"] == "uncanny_dodge":
            self.resume(self.respond_uncanny_dodge(actor, frame, choice))
            return
        if frame["kind"] == "cutting_words_attack":
            self.resume(self.respond_cutting_words_attack(actor, frame["attack"], choice))
            return
        if frame["kind"] == "cutting_words_damage":
            self.resume(self.respond_cutting_words_damage(actor, frame, choice))
            return
        if frame["kind"] == "alert_initiative_swap":
            current = self.state["encounter"]
            require(actor == self.state.get("player_id") and current["encounter_id"] == frame["encounter_id"],
                    "invalid_pending_choice")
            if choice == "swap_initiative":
                scores = current["scores"]
                scores[actor], scores["ally"] = scores["ally"], scores[actor]
                current["order"] = sorted(scores, key=lambda person: (-scores[person], person))
                self.event("initiative_swapped", actor, "ally", initiative=scores[actor], ally_initiative=scores["ally"],
                           summary=f"{self.name(actor)}运用警觉与{self.name('ally')}交换了先攻。")
            self.start_first_turn(actor)
            return
        if frame["kind"] == "deflect_attacks":
            self.resume(self.respond_deflect(actor, frame, choice))
            return
        if frame["kind"] == "deflect_redirect":
            self.resume(self.respond_redirect(actor, frame, option))
            return
        if frame["kind"] == "divine_smite":
            attack = frame["attack"]
            require(actor == attack["actor"] and any(
                candidate.option_id == choice for candidate in self.smite_options(actor, attack["profile"])
            ), "divine_smite_unavailable")
            self.resume(self.finish_attack(attack, smite=option["args"]))
            return
        if frame["kind"] == "short_rest":
            if choice == "hit_die":
                self.spend_hit_die(actor)
                self.rest_choice(actor)
            elif choice == "finish_rest":
                self.event("short_rest_finished", actor, summary="短休结束，剩余生命骰已保留。")
            return
        if frame["kind"] in ("attack_damage", "missiles"):
            if option["command_kind"] == "cast_spell":
                self.cast_shield(actor, option["args"]["slot_level"])
            self.resume(frame)
            return
        raise IllegalCommand("invalid_continuation")

    def attack_profiles(self, actor):
        row = self.actors[actor]
        if form_id := row.get("wild_shape_form"):
            form = WILD_SHAPE_FORMS[form_id]
            attack = form["attack"]
            return {attack["id"]: {**attack, "weapon_id": attack["id"], "wild_shape": True,
                                   "wolf_topple": form_id == "wolf"}}
        profiles = {}
        held = list(row.get("weapons", () if row.get("attacks") else ("unarmed",)))
        held.extend(weapon for weapon, quantity in row.get("weapon_counts", {}).items()
                    if quantity > 0 and weapon in self.rules.weapons and weapon not in held)
        for weapon in held:
            spec = dict(self.rules.weapons[weapon])
            ability = spec.pop("ability")
            strike_ability = self.weapon_ability(actor, ability)
            modifier = self.modifier(actor, strike_ability)
            spec["attack_bonus"] = modifier
            if (weapon == "unarmed" or weapon in row.get("weapon_proficiencies", ())
                    or m27_enabled(self.state) and weapon_proficient(row, weapon)):
                spec["attack_bonus"] += self.proficiency(actor)
            spec["damage_modifier"] = modifier
            spec["attack_ability"] = strike_ability
            spec["weapon_id"] = weapon
            if ability == "finesse":
                spec["finesse"] = True
            profiles[weapon] = spec
        for entry in row.get("attacks", ()):
            name = entry["id"]
            weapon_id = name.split(":", 1)[0]
            weapon = self.rules.weapons.get(weapon_id, {})
            profile = {**entry, "weapon_id": weapon_id}
            if ability := weapon.get("ability"):
                profile["attack_ability"] = entry.get("attack_ability") or self.weapon_ability(actor, ability)
                if ability == "finesse":
                    profile["finesse"] = True
            profiles[name] = profile
        if row.get("class_id") == "monk":
            die = martial_arts_die(row)
            profiles["unarmed"] = dict(self.rules.weapons["unarmed"], weapon_id="unarmed")
            for name, profile in profiles.items():
                weapon = profile["weapon_id"]
                if weapon != "unarmed" and weapon not in MONK_WEAPONS:
                    continue
                spec = self.rules.weapons[weapon]
                # Authored monk profiles include the Dexterity bonus even after gear changes.
                ability = self.weapon_ability(actor, "finesse" if die else spec["ability"])
                modifier = self.modifier(actor, ability)
                profile.update(attack_ability=ability, attack_bonus=self.proficiency(actor) + modifier,
                               damage_modifier=modifier)
                if die:
                    profile.pop("flat_damage", None)
                    base_dice = profile.get("damage", spec.get("damage", "1d0"))
                    base_sides = base_dice.removeprefix("1d")
                    if base_dice.startswith("1d") and base_sides.isdecimal() and int(base_sides) <= die:
                        profile["damage"] = f"1d{die}"
                    profile["martial_arts"] = True
        for weapon_id in list(profiles):
            profile = profiles[weapon_id]
            base = profile["weapon_id"]
            spec = self.rules.weapons.get(base, {})
            if (row.get("class_id") == "druid" and base == "quarterstaff"
                    and not weapon_quantity(row, base)):
                del profiles[weapon_id]
                continue
            if "archery" in row.get("traits", ()) and "range_ft" in spec and "reach_ft" not in spec:
                profile["attack_bonus"] += 2
            if "thrown_range_ft" not in spec:
                continue
            if not weapon_quantity(row, base):
                del profiles[weapon_id]
            elif weapon_id == base:
                ranged_id = f"{base}:ranged"
                ranged = dict(profiles.get(ranged_id, profiles[base]))
                ranged.pop("reach_ft", None)
                profiles[ranged_id] = {**ranged, "thrown": True, "range_ft": spec["thrown_range_ft"],
                                       "long_range_ft": spec["thrown_long_range_ft"]}
        if staff := owned_effect(self.state, actor, "shillelagh"):
            profile = profiles.get(staff["weapon_id"])
            if profile is not None and weapon_quantity(row, staff["weapon_id"]):
                bonus = self.modifier(actor, "wis")
                profile.update(damage=f"1d{10 if tier_two(self.state, actor, 'druid') else 8}{bonus:+d}",
                               attack_ability="wis", attack_bonus=self.proficiency(actor) + bonus,
                               damage_modifier=0, damage_type="force", shillelagh=True)
        if m23_enabled(self.state) or m27_enabled(self.state):
            for oid, obj in self.state["objects"].items():
                if weapon_instance(self.state, actor, oid):
                    profiles[oid] = self.instance_attack_profile(actor, oid, obj)
        if shield_in_use(self.state, actor):
            profiles = {key: profile for key, profile in profiles.items()
                        if not two_handed_weapon(self.state, profile.get("weapon_id"))}
        return profiles

    def instance_attack_profile(self, actor, oid, item):
        weapon = item["weapon_id"]
        profile = self.rules.weapons[weapon]
        die = martial_arts_die(self.actors[actor])
        row = self.actors[actor]
        if m27_enabled(self.state):
            if weapon not in MONK_WEAPONS:
                die = None
            ability = self.weapon_ability(actor, "finesse" if die else profile["ability"])
            mod = self.modifier(actor, ability)
            bonus = self.proficiency(actor) if weapon_proficient(row, weapon) else 0
            archery = 2 if "archery" in row.get("traits", ()) and "reach_ft" not in profile else 0
            sides = int(profile["damage"][2:])
            return {**profile, "weapon_id": weapon, "weapon_instance_id": oid, "name": item["name"],
                    "attack_ability": ability, "attack_bonus": mod + bonus + archery + item["attack_bonus_mod"],
                    "damage_modifier": mod + item["damage_bonus_mod"],
                    **({"damage": f"1d{max(die, sides)}", "martial_arts": True} if die else {})}
        ability = self.weapon_ability(actor, "finesse" if die else profile["ability"])
        mod = self.modifier(actor, ability)
        return {**profile, "weapon_id": weapon, "weapon_instance_id": oid, "name": item["name"],
                "attack_ability": ability, "attack_bonus": mod + self.proficiency(actor) + item["attack_bonus_mod"],
                "damage_modifier": mod + item["damage_bonus_mod"],
                **({"damage": f"1d{die}", "martial_arts": True} if die else {})}

    def weapon_ability(self, actor, ability):
        return max(("str", "dex"), key=lambda key: self.modifier(actor, key)) if ability == "finesse" else ability

    def weapon_attack_profile(self, actor, weapon, *, thrown=False, weapon_instance_id=None, action_source=None):
        if weapon_instance_id is not None:
            item = weapon_instance(self.state, actor, weapon_instance_id)
            if (item is None or item["weapon_id"] != weapon or thrown or m27_enabled(self.state)
                    and two_handed_weapon(self.state, weapon) and shield_in_use(self.state, actor)):
                return None
            return self.instance_attack_profile(actor, weapon_instance_id, item)

        if not isinstance(weapon, str) or thrown and ":" in weapon:
            return None
        profile = self.attack_profiles(actor).get(f"{weapon}:ranged" if thrown else weapon)
        if (profile is None and weapon == "unarmed" and not thrown
                and (self.actors[actor].get("class_id") in ("barbarian", "paladin", "ranger")
                     or tier_two(self.state, actor, "fighter")
                     or action_source == "haste" and not self.actors[actor].get("wild_shape_form")
                     and haste_action_available(self.state, actor))):
            strength = self.modifier(actor, "str")
            profile = {**self.rules.weapons["unarmed"], "weapon_id": weapon, "attack_ability": "str",
                       "attack_bonus": strength + self.proficiency(actor), "damage_modifier": strength}
        return profile if profile and (not thrown or profile.get("thrown")) else None

    def attack(self, actor, args):
        self.keys(args, "target", "weapon_id", "thrown", "reckless", "sacred_weapon", "sacred_radiant", "damage_type",
                  "weapon_instance_id", "action_source")
        action_source = args.get("action_source")
        thrown, reckless = args.get("thrown", False), args.get("reckless", False)
        sacred, radiant = args.get("sacred_weapon", False), args.get("sacred_radiant", False)
        require(all(type(value) is bool for value in (thrown, reckless, sacred, radiant)), "invalid_attack")
        if self.combat() or not self.state.get("encounters"):
            self.active(actor)
        self.able(actor)
        target = args.get("target")
        weapon = args.get("weapon_id", "unarmed")
        require(not (isinstance(weapon, str) and two_handed_weapon(self.state, weapon.split(":", 1)[0])
                     and shield_in_use(self.state, actor)), "two_handed_blocked_by_shield")
        require("weapon_instance_id" not in args or isinstance(args["weapon_instance_id"], str), "invalid_weapon_instance")
        profile = self.weapon_attack_profile(actor, weapon, thrown=thrown, weapon_instance_id=args.get("weapon_instance_id"),
                                             action_source=action_source)
        require(isinstance(target, str) and target in self.actors and target != actor and profile, "invalid_attack")
        if "damage_type" in args:
            require(not thrown and weapon == "quarterstaff"
                    and self.actors[actor].get("class_id") == "druid"
                    and args["damage_type"] in ("force", "bludgeoning"), "invalid_damage_type")
            require(args["damage_type"] == "bludgeoning" or profile.get("shillelagh"), "shillelagh_inactive")
            profile["damage_type"] = args["damage_type"]
        if not self.combat():
            require(encounter.hostile_roster(self.state, [target]), "invalid_attack")
        self.attack_geometry(actor, target, profile)
        if m27_enabled(self.state) and actor == self.state.get("player_id"):
            require(_m26_target_visible(self.state, self.grid, actor, target), "unseen_target")
        if (profile.get("thrown") or reckless or sacred or radiant or self.grid.fog_cloud_cells
                or self.grid.lighting_enabled or self.actors[actor].get("wild_shape_form")):
            require(actor_visible(self.state, self.grid, actor, target), "unseen_target")
        if reckless:
            reason = reckless_refusal(self.state, actor)
            require(reason is None, reason)
            require(profile.get("attack_ability") == "str", "reckless_requires_strength")
        if sacred:
            require(weapon != "unarmed" and self.is_melee_weapon(profile)
                    and sacred_weapon_available(self.state, actor), "sacred_weapon_unavailable")
        if radiant:
            require(sacred or self.sacred_weapon_effect(actor, profile) is not None, "sacred_weapon_required")
            profile = {**profile, "sacred_radiant": True}
        if action_source == "haste":
            self.spend_action(actor, action_source)
            profile = {**profile, "haste": True}
        elif action_source in _LIGHT_ATTACK_SOURCES:
            reason = light_attack_refusal(self.state, actor, profile, action_source)
            require(reason is None, reason)
            row = self.actors[actor]
            parent = _light_trigger(self.state, actor, profile)
            if action_source == "light":
                self.spend(actor, "bonus")
            row["light_attack_turn"] = self.state["turn_id"]
            profile = self.supplemental_attack(profile, actor, action_source, parent["attack_id"])
        else:
            self.spend_attack(actor)
        if m27_enabled(self.state):
            profile = {**profile, "action_source": action_source or "attack"}
        if sacred:
            self.activate_sacred_weapon(actor, profile)
        if reckless:
            rage = rage_state(self.state, actor)
            frenzy = (rage["started_turn"] if rage is not None and "frenzy" in self.actors[actor].get("traits", ()) else None)
            self.add_effect("reckless_attack", actor, [actor], turn_boundary=[actor, "start"], frenzy_rage_turn=frenzy)
        self.mark_hostility(actor, [target])
        remaining = self.actors[actor].get("multiattack", 1) - 1 if action_source is None else 0
        after = {"kind": "multiattack", "actor": actor, "target": target, "profile": profile,
                 "remaining": remaining} if remaining > 0 else None
        if after is not None:
            self.settled_events = self.settled_events or []
        self.start_attack(actor, target, profile, after=after)

    def monster_multiattack(self, actor, args):
        self.keys(args, "target", "strikes")
        self.active(actor)
        self.able(actor)
        target, strikes = args.get("target"), args.get("strikes")
        row = self.actors[actor]
        require(m24_enabled(self.state) and row.get("team") == "hostile"
                and isinstance(target, str) and target in self.actors and self.is_enemy(actor, target)
                and isinstance(strikes, list) and len(strikes) == 2
                and all(isinstance(strike, str) for strike in strikes), "invalid_multiattack")
        kind = row.get("ai")
        if kind == "ghoul":
            require(strikes == ["ghoul_bite", "ghoul_bite"], "invalid_multiattack")
        else:
            require(kind == "wight" and set(strikes) <= {"life_drain", "necrotic_longsword", "necrotic_longbow"}
                    and strikes.count("life_drain") <= 1, "invalid_multiattack")
        profiles = self.attack_profiles(actor)
        for strike in strikes:
            if strike == "life_drain":
                require(self.life_drain_target(actor, target), "invalid_target")
            else:
                require(strike in profiles, "invalid_multiattack")
                self.attack_geometry(actor, target, profiles[strike])
        self.spend(actor, "action")
        self.settled_events = self.settled_events or []
        self.resume({"kind": "monster_multiattack", "actor": actor, "target": target, "strikes": strikes})

    def monster_strike(self, frame):
        actor, target, strikes = frame["actor"], frame["target"], frame["strikes"]
        if (not strikes or not self.combat() or self.current_actor() != actor
                or self.conditions(actor) & _NO_ACTION or "dead" in self.conditions(target)):
            return None
        strike, *remaining = strikes
        after = {**frame, "strikes": remaining}
        if strike == "life_drain":
            return self.life_drain(actor, target, after) if self.life_drain_target(actor, target) else after
        profile = self.attack_profiles(actor).get(strike)
        if not profile or not actor_visible(self.state, self.grid, actor, target):
            return after
        try:
            self.attack_geometry(actor, target, profile)
        except IllegalCommand:
            return after
        return self.attack_frame(actor, target, profile, after=after)

    def life_drain_target(self, actor, target):
        src, dst = self.actors[actor], self.actors[target]
        return (src["pos"] is not None and dst["pos"] is not None and "dead" not in self.conditions(target)
                and actor_visible(self.state, self.grid, actor, target)
                and distance_ft(src["pos"], dst["pos"]) <= 5 and self.grid.has_clear_path(src["pos"], dst["pos"]))

    def life_drain(self, actor, target, after):
        view = {person for person in self.actors if self.visible(person)}
        known = actor in view and target in view
        with self.area_events(visible_actors=view):
            if self.saving_throw(target, "con", 13, kind="life_drain_save", source=actor,
                                 life_drain=True, public=known):
                return after
            roll = self.roller(actor, target).dice("1d8+2")
            hit = self.damage(actor, target, roll.total, "necrotic", rolls=[roll], life_drain=True,
                              anonymous_source=not known, visible_hostility_only=True)
        return self.offer_rebuke(actor, target, after) if known and hit else after

    def is_melee_weapon(self, profile):
        weapon = self.rules.weapons.get(profile.get("weapon_id"), {})
        return not profile.get("spell_id") and ("reach_ft" in weapon or "reach_ft" in profile)

    def sacred_weapon_effect(self, actor, profile):
        key = effect_key(self.state, actor, "sacred_weapon", owner=True)
        if (key is not None and self.effects[key]["weapon_id"] == profile.get("weapon_id")
                and self.effects[key].get("weapon_instance_id") == profile.get("weapon_instance_id")):
            return key
        return None

    def activate_sacred_weapon(self, actor, profile):
        if old := effect_key(self.state, actor, "sacred_weapon", owner=True):
            self.remove_effect(old, "replaced")
        self.actors[actor]["features"]["channel_divinity"]["uses"] -= 1
        attack_bonus = max(1, self.modifier(actor, "cha"))
        weapon = profile["weapon_id"]
        self.add_effect("sacred_weapon", actor, [actor], duration_sec=600,
                        weapon_id=weapon, weapon_name=profile.get("name", weapon), attack_bonus=attack_bonus,
                        **({"weapon_instance_id": profile["weapon_instance_id"]} if "weapon_instance_id" in profile else {}))
        self.event("sacred_weapon_started", actor, weapon_id=weapon, attack_bonus=attack_bonus, duration_sec=600,
                   reason="attack", summary=f"{self.name(actor)}圣化了{profile.get('name', weapon)}。")

    def ready(self, actor, args):
        self.keys(args, "trigger", "weapon_id", "spell_id", "thrown", "weapon_instance_id")
        weapon = args.get("weapon_id")
        require(not (isinstance(weapon, str) and two_handed_weapon(self.state, weapon.split(":", 1)[0])
                     and shield_in_use(self.state, actor)), "two_handed_blocked_by_shield")
        require("weapon_instance_id" not in args or "weapon_id" in args
                and isinstance(args["weapon_instance_id"], str), "invalid_weapon_instance")
        thrown = args.get("thrown", False)
        require(type(thrown) is bool, "invalid_ready")
        reason = ready_action_refusal(self.state, actor)
        require(reason is None, reason)
        trigger = args.get("trigger")
        require(trigger in ("hostile_enters_reach", "hostile_visible")
                and len({"weapon_id", "spell_id"} & args.keys()) == 1, "invalid_ready")
        concentration = "spell_id" in args
        cast = {}
        if concentration:
            require(not (m25_enabled(self.state) and self_haste(self.state, actor)), "haste_concentration_conflict")
            spell_id = args["spell_id"]
            require("thrown" not in args and trigger == "hostile_visible"
                    and spell_id in ("fire_bolt", "sacred_flame", "eldritch_blast", "vicious_mockery",
                                     *_DRUID_ATTACK_SPELLS), "invalid_ready")
            spell = self.rules.spells.get(spell_id)
            require(spell and spell.level == 0 and spell.cost == "action" and spell.executable, "invalid_ready")
            cast = self.spend_spell(actor, spell_id, spell, 0)
            self.end_concentration(actor, "new_concentration")
            name = spell.zh
        else:
            weapon_id = args["weapon_id"]
            profile = self.weapon_attack_profile(actor, weapon_id, thrown=thrown, weapon_instance_id=args.get("weapon_instance_id"))
            range_key = "reach_ft" if trigger == "hostile_enters_reach" else "range_ft"
            require(weapon_id != "unarmed" and profile is not None and range_key in profile, "invalid_ready")
            self.spend(actor, "action", magic=True)
            name = ("投掷" if profile.get("thrown") else "") + profile.get("name", weapon_id)
        if old := effect_key(self.state, actor, "ready", owner=True):
            self.remove_effect(old, "replaced")
        condition = "敌入近战触发" if trigger == "hostile_enters_reach" else "敌入视野与射程触发"
        action = {**args, "label": f"预备{name}（{condition}）"}
        if (args.get("spell_id") == "vicious_mockery" or args.get("spell_id") in _DRUID_ATTACK_SPELLS
                or args.get("spell_id") == "eldritch_blast" and tier_two(self.state, actor)):
            action.update(cast)
        self.add_effect("ready", actor, [], concentration=concentration, turn_boundary=[actor, "start"], action=action)
        self.event("ready_set", actor, trigger=trigger, summary=f"{self.name(actor)}{action['label']}。")

    def ready_target_valid(self, actor, target, action):
        row = self.actors[target]
        if (not self.combat() or not encounter.in_play(row) or "dead" in self.conditions(target)
                or not self.actors[actor]["resources"]["reaction"] or self.conditions(actor) & _NO_ACTION
                or row.get("team") in (None, "neutral", self.actors[actor].get("team"))
                or charmed_by(self.state, actor, target)
                or not actor_visible(self.state, self.grid, actor, target)):
            return False
        origin, dest = self.actors[actor]["pos"], row["pos"]
        if "weapon_id" in action:
            profile = self.weapon_attack_profile(actor, action["weapon_id"], thrown=action.get("thrown", False),
                                                 weapon_instance_id=action.get("weapon_instance_id")) or {}
            reach = profile.get("reach_ft" if action["trigger"] == "hostile_enters_reach" else "range_ft")
        else:
            reach = self.rules.spells[action["spell_id"]].range_ft
        return reach is not None and distance_ft(origin, dest) <= reach and self.grid.has_clear_path(origin, dest)

    def ready_before_movement(self, *targets):
        if not self.combat():
            return []
        order = self.state["encounter"]["order"]
        candidates = []
        for actor in order:
            effect_id = effect_key(self.state, actor, "ready", owner=True)
            if effect_id is None:
                continue
            action = self.effects[effect_id]["action"]
            for target in targets:
                if (target in order and self.actors[target].get("team") not in (None, "neutral", self.actors[actor].get("team"))
                        and not self.ready_target_valid(actor, target, action)):
                    candidates.append([effect_id, target])
        return candidates

    def ready_reactions(self, frame):
        for index, (effect_id, target) in enumerate(frame["candidates"]):
            effect = self.effects.get(effect_id)
            if effect is None or not self.ready_target_valid(effect["owner"], target, effect["action"]):
                continue
            actor = effect["owner"]
            self.event("ready_triggered", actor, target, summary=f"{self.name(actor)}的预备动作被触发了。")
            if self.settled_events is None:
                self.settled_events = []
            self.window("reaction", actor, "是否执行预备动作？", [
                PendingOption("use_ready", "执行预备动作", "use_ready"),
                PendingOption("pass_ready", "忽略本次触发", "pass"),
            ], {"kind": "ready_response", "effect_id": effect_id, "target": target,
                "after": {**frame, "candidates": frame["candidates"][index + 1:]}})
            return None
        return frame["after"]

    def respond_ready(self, actor, frame, choice):
        target = frame["target"]
        if choice == "pass_ready":
            self.event("ready_passed", actor, target, summary=f"{self.name(actor)}忽略了本次触发。")
            self.resume(frame["after"])
            return
        effect_id = frame["effect_id"]
        effect = self.effects.get(effect_id)
        require(effect is not None and effect["owner"] == actor
                and self.ready_target_valid(actor, target, effect["action"]), "invalid_ready_target")
        action = effect["action"]
        self.spend(actor, "reaction")
        self.remove_effect(effect_id, "used")
        self.event("ready_used", actor, target, summary=f"{self.name(actor)}执行了预备动作。")
        after = frame["after"]
        if action.get("spell_id") == "sacred_flame":
            self.resume(self.sacred_flame(actor, target, ready_attack=True, after=after))
            return
        if action.get("spell_id") == "vicious_mockery":
            self.resume(self.vicious_mockery(actor, target, {"cast_id": action["cast_id"]}, after=after))
            return
        if "weapon_id" in action:
            profile = self.weapon_attack_profile(actor, action["weapon_id"], thrown=action.get("thrown", False),
                                                 weapon_instance_id=action.get("weapon_instance_id"))
        elif action["spell_id"] == "eldritch_blast":
            profile = self.eldritch_blast_profile(actor, self.rules.spells["eldritch_blast"])
            if tier_two(self.state, actor):
                profile.update(ready_attack=True, **({key: action[key] for key in ("cast_id",) if key in action}))
                self.resume(self.eldritch_beam_frame(actor, profile, [(target, 0)] * 2, after=after))
                return
        elif (spell_id := action["spell_id"]) in _DRUID_ATTACK_SPELLS:
            profile = {**self.druid_spell_attack_profile(actor, spell_id, self.rules.spells[spell_id]),
                       "cast_id": action["cast_id"]}
        else:
            profile = self.fire_bolt_profile(actor, self.rules.spells["fire_bolt"])
        source = {"action_source": "ready"} if m27_enabled(self.state) else {}
        self.start_attack(actor, target, {**profile, **source, "ready_attack": True}, after=after)

    def attack_geometry(self, actor, target, profile, *, origin=None):
        self.able(actor)
        require("dead" not in self.conditions(target), "invalid_target")
        require(not charmed_by(self.state, actor, target), "charmed_by_target")
        origin = self.actors[actor]["pos"] if origin is None else origin
        dest = self.actors[target]["pos"]
        require(origin is not None and dest is not None, "invalid_target")
        distance = distance_ft(origin, dest)
        cover = self.grid.cover_bonus(origin, dest)
        require(cover is not None, "total_cover")
        limit = profile.get("long_range_ft", profile.get("range_ft", profile.get("reach_ft")))
        require(type(limit) is int and distance <= limit, "out_of_range")
        return distance, cover

    def unarmed_target(self, actor, target):
        if self.combat() or not self.state.get("encounters"):
            self.active(actor)
        self.able(actor)
        require(isinstance(target, str) and target in self.actors and target != actor, "invalid_target")
        row = self.actors[target]
        require(encounter.in_play(row) and row.get("pos") is not None, "invalid_target")
        if not self.combat():
            require(encounter.hostile_roster(self.state, [target]), "invalid_target")
        self.attack_geometry(actor, target, {"reach_ft": 5})
        require(actor_visible(self.state, self.grid, actor, target), "unseen_target")
        require(size_rank(row) <= size_rank(self.actors[actor]) + 1, "target_too_large")
        return row

    def unarmed_save(self, actor, target, kind, **context):
        self.spend_attack(actor)
        self.reveal(actor, kind)
        self.mark_hostility(actor, [target])
        strength = self.modifier(actor, "str")
        modifier = max(strength, self.modifier(actor, "dex")) if martial_arts_die(self.actors[actor]) else strength
        dc = 8 + modifier + self.proficiency(actor)
        ability = max(("str", "dex"), key=lambda ability: self.save_modifier(target, ability))
        saved = self.saving_throw(target, ability, dc, kind=f"{kind}_save", source=actor, **context)
        return saved, dc

    def grapple(self, actor, args):
        self.keys(args, "target")
        target = args.get("target")
        row = self.unarmed_target(actor, target)
        require(self.actors[actor].get("free_hand", True), "free_hand_required")
        require(not effect_key(self.state, actor, "grapple", owner=True), "already_grappling")
        require("grappled" not in self.conditions(target), "already_grappled")
        saved, dc = self.unarmed_save(actor, target, "grapple")
        if not saved and "grappled" not in row.get("condition_immunities", ()):
            self.add_effect("grapple", actor, [target], condition="grappled", event_target=target, save_dc=dc)
            self.event("grapple_started", actor, target, dc=dc,
                       summary=f"{self.name(actor)}擒抱住了{self.name(target)}。")

    def release_grapple(self, actor, args):
        self.keys(args)
        self.able(actor)
        if self.combat():
            self.active(actor)
        key = effect_key(self.state, actor, "grapple", owner=True)
        require(key is not None, "not_grappling")
        self.remove_effect(key, "released")

    def escape_grapple(self, actor, args):
        self.keys(args)
        self.able(actor)
        if self.combat():
            self.active(actor)
        key = effect_key(self.state, actor, "grapple")
        require(key is not None, "not_grappled")
        effect = self.effects[key]
        options = [(self.skill_modifier(actor, ability, skill), ability, skill)
                   for ability, skill in (("str", "athletics"), ("dex", "acrobatics"))]
        modifier, ability, skill = max(options, key=lambda option: option[0])
        self.spend(actor, "action")
        _, total, rolls = self.ability_check_roll(actor, ability, modifier)
        dc = effect["save_dc"]
        success = total >= dc
        outcome = "挣脱了擒抱" if success else "未能挣脱擒抱"
        self.event("escape_grapple", actor, effect["owner"], ability=ability, skill=skill,
                   **self.jack_roll_details(actor, skill),
                   dc=dc, total=total, success=success, rolls=rolls, summary=f"{self.name(actor)}{outcome}。")
        if success:
            self.remove_effect(key, "escaped")

    def refresh_grapples(self):
        for key, effect in list(self.effects.items()):
            if effect["kind"] != "grapple":
                continue
            actor, target = effect["owner"], effect["targets"][0]
            source = self.actors[actor]
            recipient = self.actors[target]
            if not encounter.in_play(source) or self.conditions(actor) & _NO_ACTION:
                self.remove_effect(key, "grappler_incapacitated")
            elif "dead" in self.conditions(target):
                self.remove_effect(key, "target_dead")
            elif (source.get("pos") is None or recipient.get("pos") is None
                  or distance_ft(source["pos"], recipient["pos"]) > 5):
                self.remove_effect(key, "out_of_reach")

    def shove(self, actor, args):
        self.keys(args, "target", "mode", "to")
        target, mode = args.get("target"), args.get("mode")
        require(mode in ("prone", "push") and (mode == "push" or "to" not in args), "invalid_shove")
        row = self.unarmed_target(actor, target)
        if mode == "push":
            before = position(row["pos"])
            choices = self.grid.shove_destinations(self.actors[actor]["pos"], before, occupied=self.occupied(target))
            try:
                dest = position(args["to"]) if "to" in args else next(iter(choices), None)
            except ValueError:
                raise IllegalCommand("shove_blocked") from None
            require(dest in choices, "shove_blocked")
        saved, _ = self.unarmed_save(actor, target, "shove", mode=mode)
        if saved:
            return
        if mode == "prone":
            prone = "prone" in self.conditions(target)
            applied = not prone and "prone" not in row.get("condition_immunities", ())
            if applied:
                row["conditions"] = [*row["conditions"], "prone"]
                summary = f"{self.name(actor)}将{self.name(target)}推倒在地。"
            else:
                summary = f"{self.name(target)}已经倒地。" if prone else f"{self.name(target)}没有倒下。"
            self.event("shove_prone", actor, target, condition="prone", applied=applied, summary=summary)
            return
        candidates = self.ready_before_movement(target)
        self.place_actor(target, dest)
        self.refresh_grapples()
        self.refresh_web_targets()
        self.refresh_hidden()
        self.event("shove_pushed", actor, target, from_pos=list(before), to_pos=list(dest),
                   summary=f"{self.name(actor)}将{self.name(target)}推退至 {dest}。")
        self.enter_ground(target, before)
        follow = {"kind": "ready_reactions", "candidates": candidates, "after": None}
        self.resume(self.moving_area_entries({target: before}, follow))

    def ac(self, actor, cover=0):
        return armor_class(self.state, actor) + cover

    def start_attack(self, actor, target, profile, *, after=None, origin=None):
        self.resume(self.attack_frame(actor, target, profile, after=after, origin=origin))

    def mark_attack_roll(self, actor):
        row = self.actors[actor]
        if self.combat() and self.current_actor() == actor and "reckless_attack" in row.get("traits", ()):
            row["attack_roll_turn"] = self.state["turn_id"]

    def consume_mockery(self, actor, mockery, *, anonymous=False):
        if mockery is not None:
            cast_id = self.effects[mockery]["cast_id"]
            self.remove_effect(mockery, "attack_roll", public=not anonymous)
            self.event("vicious_mockery_consumed", actor, public=not anonymous, cast_id=cast_id,
                       spell_id="vicious_mockery", summary=f"{self.name(actor)}用掉了恶言相加的下击劣势。")

    def smite_options(self, actor, profile):
        spell = self.rules.spells.get("divine_smite")
        row = self.actors[actor]
        if (spell is None or not spell.executable or "divine_smite" not in row.get("spells", ())
                or not self.combat() or self.current_actor() != actor or not self.is_melee_weapon(profile)):
            return []
        options = []
        free = row.get("features", {}).get("paladins_smite", {}).get("uses", 0)
        if free > 0 and spell_available(self.state, actor, "divine_smite", spell, 1, free=True):
            options.append(PendingOption("smite_free", "发动至圣斩（免费）", "divine_smite", {"slot_level": 1, "free": True}))
        for slot in range(1, 10):
            if spell_available(self.state, actor, "divine_smite", spell, slot):
                options.append(PendingOption(f"smite_slot_{slot}", f"消耗 {slot} 环发动至圣斩", "divine_smite",
                                             {"slot_level": slot, "free": False}))
        if options:
            options.append(PendingOption("pass_smite", "保留资源（不施放）", "divine_smite"))
        return options

    def supplemental_attack(self, profile, actor, source, parent_id):
        modifier = self.modifier(actor, profile["attack_ability"])
        use_style = source in _LIGHT_ATTACK_SOURCES and "two_weapon_fighting" in self.actors[actor].get("traits", ())
        reduction = 0 if use_style else max(0, modifier)
        return {**profile, "damage_modifier": profile.get("damage_modifier", 0) - reduction,
                "strike_index": 1, "action_source": source, "parent_attack_id": parent_id}

    def weapon_attack_identity(self, actor, target, profile):
        public = self.visible(actor) and self.visible(target)
        key = "weapon_attack_seq" if public else "private_weapon_attack_seq"
        count = self.state.get(key, 0) + (1 if public else -1)
        self.state[key] = count
        profile = {**profile, "attack_id": f"attack:{count}", "strike_index": profile.get("strike_index", 0),
                   "action_source": profile.get("action_source", "attack"),
                   "weapon_name": profile.get("name") or WEAPON_NAMES[profile["weapon_id"]]}
        if mastery := mastery_for_weapon(self.state, actor, profile["weapon_id"]):
            profile["mastery"] = mastery
        source = profile["action_source"]
        if source == "cleave":
            profile["cleave"] = True
        elif source == "nick":
            profile["nick"] = True
        elif source == "light":
            profile["light_offhand"] = True
        return profile

    def prime_light_attack(self, actor, profile, quantity):
        weapon = profile["weapon_id"]
        if actor != self.state.get("player_id") or weapon not in LIGHT_WEAPONS or not self.combat():
            return
        row = self.actors[actor]
        turn = self.state["turn_id"]
        if profile["action_source"] == "attack" and self.current_actor() == actor:
            if row.get("light_trigger_turn") != turn:
                row.update(light_trigger_turn=turn, light_triggers={})
            if weapon not in row["light_triggers"]:
                row["light_triggers"][weapon] = {"held": True, "attack_id": profile["attack_id"]}
                if profile.get("thrown"):
                    row["light_triggers"][weapon]["held"] = False
                    profile["light_primary_throw"] = True
                    return
        if profile.get("thrown") and quantity == 1 and row.get("light_trigger_turn") == turn:
            trigger = row["light_triggers"].get(weapon)
            if trigger and trigger["held"]:
                trigger["held"] = False
                profile["light_primary_throw"] = True

    def attack_frame(self, actor, target, profile, *, after=None, origin=None):
        distance, cover = self.attack_geometry(actor, target, profile, origin=origin)
        if m27_enabled(self.state) and profile.get("weapon_id") in WEAPON_MASTERY and not profile.get("spell_id"):
            profile = self.weapon_attack_identity(actor, target, profile)
            self.prime_light_attack(actor, profile, weapon_quantity(self.actors[actor], profile["weapon_id"]))
        sacred = self.sacred_weapon_effect(actor, profile)
        sacred_bonus = self.effects[sacred]["attack_bonus"] if sacred else 0
        if sacred and profile.get("sacred_radiant"):
            profile = {**profile, "damage_type": "radiant"}
        attacker = self.conditions(actor)
        defender = self.conditions(target)
        origin, dest = self.actors[actor]["pos"], self.actors[target]["pos"]
        sees_attacker = actor_visible(self.state, self.grid, target, actor)
        cutting_words = (sees_attacker and self.can_cutting_words(target)
                         and self.is_enemy(target, actor) and distance_ft(origin, dest) <= 60)
        protected_view = self.private_dice is not None
        anonymous = (self.actors[target].get("class_id") == "bard"
                     and target == self.state.get("player_id") and not sees_attacker
                     or protected_view and self.actors[target].get("team") == "party" and not self.visible(actor))
        player = self.state.get("player_id")
        protects_ally = (m22_enabled(self.state) and target == "ally" and encounter.companion(self.state) is not None
                         and not (anonymous or self.private_area_active) and self.visible(actor) and self.visible(target)
                         and self.actors[actor].get("team") == "hostile" and self.can_cutting_words(player)
                         and distance_ft(self.actors[player]["pos"], origin) <= 60)
        cutting_words = cutting_words or protects_ally
        blind_sensing = blindsight_reaches(self.state, self.grid, actor, origin, dest)
        blind_sensed = blindsight_reaches(self.state, self.grid, target, dest, origin)
        seeing = blind_sensing or self.grid.can_see(origin, dest, darkvision_ft=self.actors[actor].get("darkvision_ft", 0))
        seen = blind_sensed or self.grid.can_see(dest, origin, darkvision_ft=self.actors[target].get("darkvision_ft", 0))
        ranged = "reach_ft" not in profile
        thrown = profile.get("thrown", False)
        if thrown:
            weapon = profile["weapon_id"]
            row = self.actors[actor]
            quantity = weapon_quantity(row, weapon)
            require(quantity > 0, "weapon_unavailable")
            row.setdefault("weapon_counts", {})[weapon] = quantity - 1
        threatened = ranged and any(
            other != actor and row.get("team") != self.actors[actor].get("team")
            and not self.conditions(other) & _NO_ACTION
            and row.get("pos") is not None and distance_ft(origin, row["pos"]) <= 5
            and actor_visible(self.state, self.grid, other, actor)
            and (not protected_view or self.visible(other))
            and (not thrown or self.is_enemy(actor, other) and actor_visible(self.state, self.grid, actor, other))
            for other, row in self.actors.items()
        )
        mark = next((effect_id for effect_id, effect in self.effects.items()
                     if effect["kind"] == "guiding_bolt" and target in effect["targets"]), None)
        aim = effect_key(self.state, actor, "steady_aim")
        mockery = effect_key(self.state, actor, "vicious_mockery")
        grapple = effect_key(self.state, actor, "grapple")
        reckless = ((profile.get("attack_ability") == "str" and self.effect_on(actor, "reckless_attack"))
                    or self.effect_on(target, "reckless_attack"))
        innate = (sorcerer_spell(self.actors[actor], profile.get("spell_id"))
                  and innate_sorcery_remaining(self.state, actor))
        help_effect = next((key for key, effect in self.effects.items()
                            if effect["kind"] == "helped" and target in effect["targets"]
                            and effect["owner"] != actor and not self.is_enemy(actor, effect["owner"])), None)
        pack = ("pack_tactics" in self.actors[actor].get("traits", ())
                or WILD_SHAPE_FORMS.get(self.actors[actor].get("wild_shape_form"), {}).get("pack_tactics"))
        pack = bool(pack and self.adjacent_ally(actor, target))
        stun_advantage = [key for key, effect in self.effects.items() if effect["kind"] == "stunning_strike_advantage"
                          and target in effect["targets"]]
        sap = mastery_marks(self.state, "weapon_sap", actor)
        vex = mastery_marks(self.state, "weapon_vex", target, source=actor)
        heavy = HEAVY_WEAPONS.get(profile.get("weapon_id")) if m27_enabled(self.state) else None
        advantage = (vex or stun_advantage or help_effect is not None or mark is not None or aim is not None or reckless or innate
                     or self.effect_on(target, "faerie_fire") and actor_visible(self.state, self.grid, actor, target)
                     or bool(defender & {"paralyzed", "petrified", "restrained", "stunned", "unconscious"})
                     or "blinded" in defender and not blind_sensed
                     or pack
                     or "prone" in defender and distance <= 5 or "invisible" in attacker and not blind_sensed or not seen)
        disadvantage = (sap or heavy and self.actors[actor]["abilities"].get(heavy, 10) < 13
                        or mockery is not None or self.sunlight_sensitive(actor)
                        or bool(attacker & {"poisoned", "prone", "restrained", "frightened"})
                        or not blind_sensing and ("blinded" in attacker or "invisible" in defender)
                        or "prone" in defender and distance > 5 or not seeing
                        or grapple is not None and self.effects[grapple]["owner"] != target
                        or threatened or ranged and distance > profile["range_ft"]
                        or dodge_active(self.state, target) and seen and ("blinded" not in defender or blind_sensed)
                        and ("invisible" not in attacker or blind_sensed))
        natural, total, rolls = self.test_roll(actor, profile["attack_bonus"] + sacred_bonus, advantage=advantage,
                                               disadvantage=disadvantage, bless=True,
                                               private=protected_view and (anonymous or not self.visible(target)))
        self.mark_attack_roll(actor)
        for key in (*sap, *vex):
            self.remove_effect(key, "attack_roll", public=not anonymous and self.visible(target))
        for key in stun_advantage:
            self.remove_effect(key, "attack_roll", public=not anonymous)
        if help_effect is not None:
            self.remove_effect(help_effect, "attack_roll")
            self.event("help_consumed", actor, target)
        if self.is_enemy(actor, target):
            self.maintain_rage(actor, "enemy_attack")
        ac = self.ac(target, cover)
        inspired = None
        if natural not in (1, 20):
            total, inspired = self.inspire_roll(actor, total, ac, other=target, public=not anonymous, kind="attack")
        hit = natural == 20 or natural != 1 and total >= ac
        smite_pending = hit and bool(self.smite_options(actor, profile))
        shield_pending = hit and bool(self.shield_slots(target)) and not (protected_view and anonymous)
        deflect_pending = (hit and not (protected_view and anonymous) and self.can_deflect(target)
                           and (profile["damage_type"] in _PHYSICAL_DAMAGE
                                or profile.get("extra_damage_type") in _PHYSICAL_DAMAGE))
        if smite_pending and self.settled_events is None:
            self.settled_events = []
        before_roll = len(self.events)
        if not (deflect_pending or hit and cutting_words):
            self.event("attack_roll", actor, target, rolls=rolls, total=total,
                       public=not (smite_pending or shield_pending or anonymous),
                       summary=f"{self.name(actor)}对{self.name(target)}的攻击掷出 {total}。")
        self.reveal(actor, "attack_roll", public=not anonymous)
        self.consume_mockery(actor, mockery, anonymous=anonymous)
        if mark is not None:
            self.remove_effect(mark, "attack_roll")
        if aim is not None:
            self.remove_effect(aim, "attack_roll")
        frame = {"kind": "attack_damage", "actor": actor, "target": target, "profile": profile,
                 "natural": natural, "total": total, "cover": cover, "distance": distance,
                 "advantage": rolls[0].mode == "advantage", "after": after,
                 "attack_rolls": [roll.to_dict() for roll in rolls]}
        if self.grid.lighting_enabled and profile.get("spell_id") == "spiritual_weapon":
            frame["critical_distance"] = distance_ft(origin, dest)
        if inspired is not None:
            frame.update(inspiration_spent=inspired, inspiration_checked=True)
        if shield_pending and actor == "ally" and (inspired is not None or received_inspiration(self.state, actor)):
            frame["shield_opened"] = True
        if encounter.companion(self.state) is not None:
            if help_effect is not None:
                frame["help"] = True
            if pack:
                frame["pack_tactics"] = True
        if reckless:
            frame["reckless"] = True
        if sacred:
            frame["sacred_weapon"] = sacred
        if innate:
            frame["innate_sorcery"] = True
        if (hit and sees_attacker and not anonymous and target == player
                and tier_two(self.state, target, "rogue")):
            frame["uncanny_dodge"] = True
        if hit and cutting_words:
            frame["cutting_words_stage"] = "attack"
            if protects_ally:
                frame["cutting_words_responder"] = player
        if anonymous:
            frame["anonymous_source"] = True
        if shield_pending:
            # Entering a room may also open Shield before the sorcerer casts.
            if self.settled_events is None and (cutting_words or self.actors[target].get("class_id") in ("sorcerer", "bard")):
                self.settled_events = []
            if self.settled_events is not None:
                self.pending_event_cutoff = before_roll
            self.shield_window(target, frame, {"attack": [roll.to_dict() for roll in rolls]})
            return None
        return frame

    def finish_attack(self, frame, *, smite=None):
        actor, target = frame["actor"], frame["target"]
        natural, total = frame["natural"], frame["total"]
        target_ac = self.ac(target, frame["cover"])
        details = {"cover_bonus": frame["cover"]} if frame["cover"] else {}
        profile = frame["profile"]
        if (profile.get("spell_id") in _DRUID_ATTACK_SPELLS or profile.get("spell_id") == "eldritch_blast"
                or self.grid.lighting_enabled and profile.get("spell_id") == "spiritual_weapon"):
            details["spell_id"] = profile["spell_id"]
        if weapon_id := profile.get("weapon_id"):
            details["weapon_id"] = weapon_id
        if profile.get("thrown"):
            details["thrown"] = True
        if oid := profile.get("weapon_instance_id"):
            details.update(magical_weapon=True, weapon_instance_id=oid)
        for key in ("beam_index", "beam_count"):
            if key in profile:
                details[key] = profile[key]
        for flag in ("reckless", "help", "pack_tactics"):
            if frame.get(flag):
                details[flag] = True
        if frame.get("sacred_weapon"):
            details["sacred_weapon"] = True
        if profile.get("ready_attack"):
            details["ready_attack"] = True
        if profile.get("haste"):
            details["haste"] = True
        if m27_enabled(self.state):
            details.update({key: profile[key] for key in _M27_ATTACK_FACTS if key in profile})
        for key in ("martial_arts", "flurry_of_blows", "strike_index", "technique", "metamagic", "cast_id",
                    "wild_shape", "shillelagh"):
            if key in profile:
                details[key] = profile[key]
        if frame.get("innate_sorcery"):
            details["innate_sorcery"] = True
        if frame.get("cutting_words_stage") == "applied":
            details["cutting_words_total"] = total
        strike = ("第一击" if profile["strike_index"] == 0 else "第二击") if profile.get("flurry_of_blows") else "攻击"
        rolls = [_roll_record(row) for row in frame.get("attack_rolls", ())]
        anonymous = frame.get("anonymous_source", False)
        if (natural not in (1, 20) and total < target_ac and not frame.get("inspiration_checked")
                and (frame.get("shield_opened") or frame.get("cutting_words_stage") == "applied")):
            total, inspired = self.inspire_roll(actor, total, target_ac, other=target, public=not anonymous, kind="attack")
            if inspired is not None:
                frame.update(total=total, inspiration_spent=inspired, inspiration_checked=True)
                if total >= target_ac and not frame.get("shield_opened") and self.shield_slots(target):
                    frame["shield_opened"] = True
                    self.shield_window(target, frame)
                    return None
        if inspired := frame.get("inspiration_spent"):
            details.update(bardic_inspiration=True, bardic_inspiration_total=total)
        hit = natural == 20 or natural != 1 and total >= target_ac
        if not hit:
            self.event("attack_missed", actor, target, rolls=rolls, target_ac=target_ac, public=not anonymous, **details,
                       summary=f"{self.name(actor)}的{strike}落空。")
            if profile.get("thrown"):
                self.land_weapon(actor, target, weapon_id, sacred=frame.get("sacred_weapon"), public=not anonymous,
                                 light_primary=profile.get("light_primary_throw", False))
            if profile.get("mastery") == "graze":
                amount = self.modifier(actor, profile["attack_ability"])
                if amount > 0:
                    hurt = self.damage(actor, target, amount, profile["damage_type"],
                                       anonymous_source=anonymous, **details)
                    if hurt:
                        self.event("mastery_graze", actor, target, public=not anonymous, **details,
                                   summary=f"{self.name(actor)}的长柄刀擦伤了{self.name(target)}。")
                        if not anonymous:
                            return self.offer_rebuke(actor, target, frame["after"])
            return frame["after"]
        if profile.get("mastery") == "cleave" and "cleave_candidates" not in frame:
            self.freeze_cleave(frame)
        responder = frame.get("cutting_words_responder", target)
        if frame.get("cutting_words_stage") == "attack" and self.can_cutting_words(responder):
            if self.settled_events is None:
                self.settled_events = []
            self.cutting_words_window(responder, "attack", {"kind": "cutting_words_attack", "attack": frame},
                                      victim=target)
            return None
        if smite is None and (options := self.smite_options(actor, profile)):
            if self.settled_events is None:
                self.settled_events = []
            self.window("decision", actor, "攻击已命中。是否以附赠动作施放至圣斩？", options,
                        {"kind": "divine_smite", "attack": frame})
            return None
        if not frame.get("stunning_decided") and self.can_stunning_strike(actor, target, profile):
            self.settled_events = self.settled_events or []
            self.window("decision", actor, "是否消耗 1 点专注发动震慑击？", [
                PendingOption("stunning_strike", "发动震慑击", "stunning_strike"),
                PendingOption("pass_stunning_strike", "放弃", "stunning_strike"),
            ], {"kind": "stunning_strike", "attack": frame})
            return None
        critical = natural == 20 or (frame.get("critical_distance", frame["distance"]) <= 5 and bool(
            self.conditions(target) & {"paralyzed", "unconscious"}))
        mode = rolls[0].mode if rolls else ("advantage" if frame.get("advantage") else "normal")
        cunning = frame.get("cunning_choice")
        if (cunning is None and m25_enabled(self.state) and tier_two(self.state, actor, "rogue")
                and actor == self.state.get("player_id") and self.visible(target)
                and self.sneak_attack_available(actor, target, profile, mode)):
            self.cunning_strike_window(actor, target, frame)
            return None
        if cunning is not None and cunning != "cunning_strike_skip_sneak":
            details["cunning_strike"] = True
        first_hit_event = len(self.events)
        self.event("attack_hit", actor, target, rolls=rolls, target_ac=target_ac, critical=critical,
                   public=not (self.private_dice is not None and anonymous), **details,
                   summary=(f"{self.name(actor)}的{strike}命中了{self.name(target)}。" if profile.get("flurry_of_blows")
                            else f"{self.name(actor)}命中了{self.name(target)}。"))
        if smite:
            self.spend_spell(actor, "divine_smite", self.rules.spells["divine_smite"], smite["slot_level"], free=smite["free"])
            if smite["free"]:
                self.actors[actor]["features"]["paladins_smite"]["uses"] -= 1
        rolls = []
        dice = self.roller(actor, target, private=anonymous)
        fixed_damage = profile.get("flat_damage", 0) + profile.get("damage_modifier", 0)
        if profile.get("attack_ability") == "str" and rage_state(self.state, actor) is not None and (
                "reach_ft" in profile or profile.get("thrown")):
            fixed_damage += 2
        amount = fixed_damage
        if "damage" in profile:
            roll = dice.dice(profile["damage"], critical=critical, extra_dice=profile.get("extra_dice", 0))
            row = self.actors[actor]
            weapon_id = profile.get("weapon_id")
            if (m22_enabled(self.state) and actor == self.state.get("player_id")
                    and "savage_attacker" in row.get("feats", ()) and not profile.get("spell_id")
                    and weapon_id in self.rules.weapons and weapon_id != "unarmed"
                    and row.get("savage_attacker_turn") != self.state["turn_id"]):
                second = dice.dice(profile["damage"], critical=critical, extra_dice=profile.get("extra_dice", 0))
                chosen = max((roll, second), key=lambda group: group.total)
                roll = replace(roll, rolls=roll.rolls + second.rolls, kept=chosen.kept,
                               total=chosen.total, cursor_end=second.cursor_end)
                row["savage_attacker_turn"] = self.state["turn_id"]
                details["savage_attacker"] = True
            roll = replace(roll, modifier=roll.modifier + fixed_damage, total=roll.total + fixed_damage)
            rolls.append(roll)
            amount = roll.total
        elif fixed_damage:
            rolls.append(RngRoll(str(fixed_damage), (), (), fixed_damage, fixed_damage,
                                 cursor_start=dice.cursor, cursor_end=dice.cursor))
        if frame["advantage"] and profile.get("advantage_damage"):
            roll = dice.dice(profile["advantage_damage"], critical=critical)
            rolls.append(roll)
            amount += roll.total
        for extra in (
            self.sneak_attack(actor, target, profile, mode, critical, anonymous=anonymous, cunning=cunning),
            self.colossus_slayer(actor, target, profile, critical, anonymous=anonymous),
        ):
            if extra is not None:
                rolls.append(extra)
                amount += extra.total
        if profile.get("attack_ability") == "str":
            if frenzy_available(self.state, actor):
                roll = dice.dice("2d6", critical=critical)
                self.actors[actor]["frenzy_turn"] = self.state["turn_id"]
                self.event("frenzy", actor, target, rolls=[roll], raw_amount=roll.total,
                           damage_type=profile["damage_type"], critical=critical,
                           summary=f"{self.name(actor)}触发狂乱，追加 {roll.total} 点伤害。")
                rolls.append(roll)
                amount += roll.total
        bonus_damage = []
        if formula := profile.get("extra_damage_dice"):
            extra = dice.dice(formula, critical=critical)
            bonus_damage.append((extra.total, profile["extra_damage_type"], [extra]))
        if (mark := hunters_mark(self.state, actor)) and target in mark["targets"]:
            roll = dice.dice("1d6", critical=critical)
            self.event("hunters_mark_damage", actor, target, rolls=[roll], raw_amount=roll.total,
                       damage_type="force", critical=critical,
                       summary=f"{self.name(actor)}的猎人印记追加 {roll.total} 点力场伤害。")
            bonus_damage.append((roll.total, "force", (roll,)))
        if (curse := quarry_effect(self.state, actor, "hex")) and target in curse["targets"]:
            roll = dice.dice("1d6", critical=critical)
            self.event("hex_damage", actor, target, rolls=[roll], raw_amount=roll.total,
                       damage_type="necrotic", critical=critical,
                       summary=f"{self.name(actor)}的脆弱诅咒追加 {roll.total} 点黯蚀伤害。")
            bonus_damage.append((roll.total, "necrotic", (roll,)))
        if smite:
            creature_type = self.actors[target].get("creature_type")
            smite_dice = 1 + smite["slot_level"] + (creature_type in ("fiend", "undead"))
            roll = dice.dice(f"{smite_dice}d8", critical=critical)
            self.event("divine_smite", actor, target, rolls=[roll], critical=critical, damage_type="radiant",
                       raw_amount=roll.total, **smite, summary=f"{self.name(actor)}以至圣斩追加 {roll.total} 点光耀伤害。")
            bonus_damage.append((roll.total, "radiant", (roll,)))
        after = {"kind": "attack_aftermath", "actor": actor, "target": target, "profile": profile,
                 "sacred_weapon": frame.get("sacred_weapon"), "after": frame["after"]}
        packets = [(amount, profile["damage_type"], rolls), *bonus_damage]
        damage_details = {key: value for key, value in details.items() if key in (
            "spell_id", "martial_arts", "flurry_of_blows", "strike_index", "technique", "metamagic", "cast_id",
            "wild_shape", "shillelagh", "savage_attacker", "magical_weapon", "weapon_instance_id", "beam_index", "beam_count",
            "haste", "cunning_strike",
        )}
        if m27_enabled(self.state):
            damage_details.update({key: details[key] for key in _M27_ATTACK_FACTS if key in details})
            for key in ("cleave_candidates", "cleave_origin"):
                if key in frame:
                    after[key] = frame[key]
        if cunning in ("cunning_strike_trip", "cunning_strike_withdraw"):
            after["cunning_choice"] = cunning
            if "cunning_destination" in frame:
                after["cunning_destination"] = frame["cunning_destination"]
        if anonymous:
            after["anonymous_source"] = True
            damage_details["anonymous_source"] = True
            self.events[first_hit_event:] = [replace(event, public=False) for event in self.events[first_hit_event:]]
        if frame.get("uncanny_dodge"):
            damage_details["uncanny_eligible"] = True
        if frame.get("cutting_words_stage") == "damage" and self.can_cutting_words(responder):
            damage_frame = self.staged_attack_damage("cutting_words_damage", actor, critical, after, packets,
                                                     damage_details, first_hit_event)
            if responder != target:
                damage_frame["victim"] = target
            self.cutting_words_window(responder, "damage", damage_frame, victim=target)
            return None
        if damage_details.get("uncanny_eligible") and self.can_uncanny_dodge(target, packets):
            dodge = self.staged_attack_damage("uncanny_dodge", actor, critical, after, packets,
                                              damage_details, first_hit_event)
            self.uncanny_dodge_window(target, dodge)
            return None
        if (not (self.private_dice is not None and anonymous)
                and self.can_deflect(target)) and any(raw > 0 and kind in _PHYSICAL_DAMAGE for raw, kind, _ in packets):
            self.window("reaction", target, "你被击中了。是否拨挡攻击？", [
                PendingOption("deflect_attacks", "拨挡攻击", "deflect_attacks"),
                PendingOption("pass_deflect", "放弃", "pass_deflect"),
            ], self.staged_attack_damage("deflect_attacks", actor, critical, after, packets, damage_details,
                                         first_hit_event))
            return None
        return self.finish_attack_damage(actor, target, packets, critical, damage_details, after)

    def staged_attack_damage(self, kind, source, critical, after, packets, details, first_event):
        hit_events = self.events[first_event:]
        del self.events[first_event:]
        if self.settled_events is None:
            self.settled_events = []
        return {"kind": kind, "source": source, "critical": critical, "after": after, "details": details,
                "packets": [{"amount": max(0, raw), "damage_type": damage_type,
                             "rolls": [die.to_dict() for die in dice]}
                            for raw, damage_type, dice in packets],
                "hit_events": [event.to_dict() for event in hit_events]}

    def finish_attack_damage(self, actor, target, packets, critical, details, after):
        details.pop("uncanny_eligible", None)
        (amount, kind, rolls), *bonus_damage = packets
        did_damage = self.damage(actor, target, amount, kind, rolls=rolls, critical=critical,
                                 bonus_damage=bonus_damage, **details)
        if after and after.get("kind") == "attack_aftermath":
            self.apply_ghoul_claw(actor, target, after["profile"], anonymous=details.get("anonymous_source", False))
            if after["profile"].get("mastery"):
                after["dealt_weapon_damage"] = did_damage
        return self.offer_rebuke(actor, target, after) if did_damage and not details.get("anonymous_source") else after

    def apply_ghoul_claw(self, actor, target, profile, *, anonymous):
        if (m24_enabled(self.state) and profile.get("weapon_id") == "ghoul_claw"
                and self.actors[actor].get("ai") == "ghoul" and "dead" not in self.conditions(target)
                and self.actors[target].get("creature_type") != "undead"
                and self.actors[target].get("ancestry") != "elf"
                and "paralyzed" not in self.actors[target].get("condition_immunities", ())):
            with self.area_events():
                if not self.saving_throw(target, "con", 10, kind="ghoul_paralysis_save", source=actor,
                                         ghoul_paralysis=True, public=not anonymous):
                    self.add_effect("ghoul_claw", actor, [target], event_target=target, condition="paralyzed",
                                    public=not anonymous,
                                    turn_boundary=[target, "end"], applied_turn=self.state["turn_id"])
                    self.end_incapacitated_effects(target)

    def can_stunning_strike(self, actor, target, profile):
        pool = monk_focus(self.actors[actor])
        return (actor == self.state.get("player_id") and tier_two(self.state, actor, "monk")
                and pool and pool["uses"] > 0 and self.visible(target) and not self.conditions(actor) & _NO_ACTION
                and not profile.get("spell_id") and profile.get("weapon_id") in MONK_WEAPONS | {"unarmed"}
                and self.actors[actor].get("stunning_strike_turn") != self.state["turn_id"])

    def respond_stunning_strike(self, actor, attack, choice):
        target = attack["target"]
        attack["stunning_decided"] = True
        if choice == "stunning_strike":
            require(self.can_stunning_strike(actor, target, attack["profile"]), "stunning_strike_unavailable")
            row = self.actors[actor]
            pool = monk_focus(row)
            pool["uses"] -= 1
            row["stunning_strike_turn"] = self.state["turn_id"]
            dc = monk_focus_dc(row)
            saved = self.saving_throw(target, "con", dc, kind="stunning_strike_save", source=actor,
                                     stunning_strike=True)
            kinds = ("stunning_strike_slow", "stunning_strike_advantage") if saved else ("stunning_strike",)
            applied = saved or "stunned" not in self.actors[target].get("condition_immunities", ())
            if applied:
                before = movement_allowance(self.state, target)
                for kind in kinds:
                    self.add_effect(kind, actor, [target], event_target=target,
                                    turn_boundary=[actor, "start"],
                                    **({"condition": "stunned"} if not saved else {}))
                self.actors[target]["resources"]["movement_ft"] += movement_allowance(self.state, target) - before
                self.end_incapacitated_effects(target)
            self.event("stunning_strike", actor, target, dc=dc, success=saved, remaining=pool["uses"],
                       applied=applied, stunning_strike=True, summary=f"{self.name(actor)}发动了震慑击。")
        self.resume(self.finish_attack(attack))

    def can_uncanny_dodge(self, victim, packets):
        return self.actors[victim]["resources"]["reaction"] and not self.conditions(victim) & _NO_ACTION and any(
            raw > 0 for raw, _, _ in packets
        )

    def uncanny_dodge_window(self, victim, frame):
        self.window("reaction", victim, "是否以直觉闪避减半本次攻击伤害？", [
            PendingOption("uncanny_dodge", "直觉闪避", "uncanny_dodge"),
            PendingOption("pass_uncanny_dodge", "放弃", "uncanny_dodge"),
        ], frame)

    def respond_uncanny_dodge(self, actor, frame, choice):
        self.events.extend(_event_record(event) for event in frame["hit_events"])
        packets = frame["packets"]
        if choice == "uncanny_dodge":
            self.spend(actor, "reaction")
            original = sum(packet["amount"] for packet in packets)
            remainder = original // 2 - sum(packet["amount"] // 2 for packet in packets)
            for packet in packets:
                amount = packet["amount"]
                carry = int(amount % 2 == 1 and remainder > 0)
                packet["amount"] = amount // 2 + carry
                remainder -= carry
            frame["details"]["uncanny_dodge"] = True
            self.event("uncanny_dodge", actor, frame["source"], reduced=original - original // 2, uncanny_dodge=True,
                       summary=f"{self.name(actor)}以直觉闪避减半本次攻击伤害。")
        return self.finish_attack_damage(frame["source"], actor, self.decode_attack_packets(packets),
                                         frame["critical"], frame["details"], frame["after"])

    def can_cutting_words(self, actor):
        row = self.actors[actor]
        return ("cutting_words" in row.get("traits", ()) and bardic_inspiration(row).get("uses", 0) > 0
                and row["resources"]["reaction"] and not self.conditions(actor) & _NO_ACTION)

    def cutting_words_window(self, actor, phase, frame, *, victim):
        option = f"cutting_words_{phase}"
        use = "以尖刻嘲弄降低攻击检定" if phase == "attack" else "以尖刻嘲弄减少伤害"
        prompt = ("是否用尖刻嘲弄降低攻击检定？天然 20 仍会命中。" if phase == "attack"
                  else "是否用尖刻嘲弄减少这次攻击的伤害？")
        if victim != actor:
            prompt = f"{self.name(victim)}遭到攻击。{prompt}"
        self.window("reaction", actor, prompt, [
            PendingOption(option, use, option),
            PendingOption(f"pass_{option}", "放弃", f"pass_{option}"),
        ], frame)

    def spend_cutting_words(self, actor):
        require(self.can_cutting_words(actor), "cutting_words_unavailable")
        self.spend(actor, "reaction")
        pool = bardic_inspiration(self.actors[actor])
        pool["uses"] -= 1
        return self.dice.dice(f"1d{bardic_die(self.actors[actor])}"), pool["uses"]

    def respond_cutting_words_attack(self, actor, attack, choice):
        if choice == "pass_cutting_words_attack":
            attack["cutting_words_stage"] = "damage"
            return self.finish_attack(attack)
        roll, remaining = self.spend_cutting_words(actor)
        original = attack["total"]
        attack["total"] -= roll.total
        attack["cutting_words_stage"] = "applied"
        victim = attack["target"]
        hit = attack["natural"] == 20 or attack["total"] >= self.ac(victim, attack["cover"])
        outcome = "仍然命中" if hit else "改判未命中"
        facts = {"victim_id": victim, "victim_name": self.name(victim)} if victim != actor else {}
        self.event("cutting_words_attack", actor, attack["actor"], rolls=[roll], remaining=remaining,
                   reduced=roll.total, original_total=original, total=attack["total"], hit=hit, **facts,
                   summary=f"{self.name(actor)}以尖刻嘲弄降低 {roll.total} 点攻击检定，{outcome}。")
        return self.finish_attack(attack)

    def respond_cutting_words_damage(self, actor, frame, choice):
        self.events.extend(_event_record(event) for event in frame["hit_events"])
        packets = frame["packets"]
        victim = frame.get("victim", actor)
        if choice == "cutting_words_damage":
            roll, remaining = self.spend_cutting_words(actor)
            reduced = reduce_damage_packets(packets, roll.total)
            facts = {"victim_id": victim, "victim_name": self.name(victim)} if victim != actor else {}
            self.event("cutting_words_damage", actor, frame["source"], rolls=[roll], reduced=reduced,
                       remaining=remaining, **facts, summary=f"{self.name(actor)}以尖刻嘲弄减少 {reduced} 点伤害。")
        if frame["details"].get("uncanny_eligible") and self.can_uncanny_dodge(victim, self.decode_attack_packets(packets)):
            self.uncanny_dodge_window(victim, {**frame, "kind": "uncanny_dodge", "hit_events": []})
            return None
        return self.finish_attack_damage(frame["source"], victim, self.decode_attack_packets(packets),
                                         frame["critical"], frame["details"], frame["after"])

    @staticmethod
    def decode_attack_packets(packets):
        return [(packet["amount"], packet["damage_type"], [_roll_record(roll) for roll in packet["rolls"]])
                for packet in packets]

    def can_deflect(self, actor):
        row = self.actors[actor]
        return (row.get("class_id") == "monk" and "deflect_attacks" in row.get("traits", ())
                and row["hp"] > 0 and row["resources"]["reaction"] and not self.conditions(actor) & _NO_ACTION)

    def respond_deflect(self, actor, frame, choice):
        after = frame["after"]
        packets = frame["packets"]
        types = list(dict.fromkeys(packet["damage_type"] for packet in packets if packet["amount"] > 0))
        self.events.extend(_event_record(event) for event in frame["hit_events"])
        fully_deflected = False
        reduction_event = None
        if choice == "deflect_attacks":
            require(self.can_deflect(actor), "deflect_unavailable")
            self.spend(actor, "reaction")
            modifier = self.modifier(actor, "dex") + self.actors[actor].get("level", 1)
            roll = self.dice.dice(f"1d10{modifier:+d}")
            budget = max(0, roll.total)
            # Start with the physical packet when a nonphysical primary has a physical rider.
            first = next(i for i, packet in enumerate(packets)
                         if packet["amount"] > 0 and packet["damage_type"] in _PHYSICAL_DAMAGE)
            order = [packets[first], *packets[:first], *packets[first + 1:]]
            reduced = reduce_damage_packets(order, budget)
            reduction_event = len(self.events)
            self.event("deflect_attacks", actor, rolls=[roll], reduced=reduced,
                       **{key: frame["details"][key] for key in ("strike_index", "technique") if key in frame["details"]})
            fully_deflected = not any(packet["amount"] for packet in packets)
        decoded = self.decode_attack_packets(packets)
        damage_start = len(self.events)
        after = self.finish_attack_damage(frame["source"], actor, decoded, frame["critical"], frame["details"], after)
        if reduction_event is not None:
            remaining = sum(event.payload["amount"] for event in self.events[damage_start:]
                            if event.kind == "damage" and event.target_id == actor)
            event = self.events[reduction_event]
            summary = f"{self.name(actor)}拨挡攻击，实际减免 {reduced} 点伤害，剩余 {remaining} 点。"
            self.events[reduction_event] = replace(event, summary=summary, payload={**event.payload, "remaining": remaining})
        if fully_deflected:
            reach = 5 if "reach_ft" in frame["after"]["profile"] else 60
            return self.offer_redirect(actor, reach, types, after)
        return after

    def redirect_cover(self, actor, target, reach):
        origin, dest = self.actors[actor]["pos"], self.actors[target]["pos"]
        if (actor != target and self.actors[target]["hp"] > 0 and "dead" not in self.conditions(target)
                and origin is not None and dest is not None and distance_ft(origin, dest) <= reach
                and actor_visible(self.state, self.grid, actor, target)):
            return self.grid.cover_bonus(origin, dest)
        return None

    def offer_redirect(self, actor, reach, damage_types, after):
        focus = monk_focus(self.actors[actor])
        if focus is None or focus["uses"] < 1 or self.conditions(actor) & _NO_ACTION:
            return after
        options = []
        for target in self.actors:
            if self.redirect_cover(actor, target, reach) is None:
                continue
            for kind in damage_types:
                name = _DAMAGE_NAMES.get(kind, kind)
                options.append(PendingOption(f"deflect_redirect:{len(options)}",
                                             f"反制偏转 → {self.name(target)}（{name}，1 点专注）",
                                             "deflect_redirect", {"target": target, "damage_type": kind}))
        if not options:
            return after
        self.window("decision", actor, "伤害已完全拨挡。是否消耗 1 点专注反制偏转？",
                    [*options, PendingOption("pass_redirect", "放弃", "pass_redirect")],
                    {"kind": "deflect_redirect", "reach": reach, "after": after})
        return None

    def respond_redirect(self, actor, frame, option):
        after = frame["after"]
        if option["option_id"] == "pass_redirect":
            return after
        target, kind = option["args"]["target"], option["args"]["damage_type"]
        cover = self.redirect_cover(actor, target, frame["reach"])
        row = self.actors[actor]
        focus = monk_focus(row)
        require(focus is not None and focus["uses"] >= 1 and not self.conditions(actor) & _NO_ACTION,
                "redirect_unavailable")
        require(cover is not None, "invalid_redirect_target")
        focus["uses"] -= 1
        name = _DAMAGE_NAMES.get(kind, kind)
        self.event("redirect_attack", actor, target, spend_focus=True, damage_type=kind,
                   summary=f"{self.name(actor)}消耗 1 点专注，对{self.name(target)}发动反制偏转（{name}）。")
        if self.saving_throw(target, "dex", monk_focus_dc(row), kind="redirect_save", source=actor,
                             extra=cover, cover_bonus=cover, damage_type=kind, deflect_redirect=True):
            return after
        modifier = self.modifier(actor, "dex")
        roll = self.dice.dice(f"2d{monk_martial_die(row)}{modifier:+d}")
        did_damage = self.damage(actor, target, roll.total, kind, rolls=[roll], deflect_redirect=True)
        return self.offer_rebuke(actor, target, after) if did_damage else after

    def cleave_targets(self, actor, first, origin, profile, candidates):
        viewer = self.state["player_id"]
        source = self.actors[actor].get("pos")
        reach = profile.get("reach_ft")
        if source is None or reach is None:
            return []
        return [
            person for person in sorted(candidates)
            if person not in (actor, first) and encounter.in_play(self.actors[person])
            and self.is_enemy(actor, person) and not charmed_by(self.state, actor, person)
            and (cell := self.actors[person].get("pos")) is not None
            and distance_ft(origin, cell) <= 5 and distance_ft(source, cell) <= reach
            and _m26_target_visible(self.state, self.grid, viewer, person)
            and "invisible" not in self.conditions(person)
            and actor_visible(self.state, self.grid, actor, person)
            and self.grid.has_clear_path(source, cell)
        ]

    def freeze_cleave(self, frame):
        actor, target, profile = frame["actor"], frame["target"], frame["profile"]
        origin = self.actors[target]["pos"]
        frame["cleave_candidates"] = []
        if (actor != self.state.get("player_id") or profile.get("action_source") in ("haste", "cleave")
                or "reach_ft" not in profile or frame.get("anonymous_source") or not self.visible(target)
                or not _m26_target_visible(self.state, self.grid, actor, target)
                or self.actors[actor].get("cleave_turn") == self.state["turn_id"]):
            return
        frame["cleave_origin"] = list(origin)
        frame["cleave_candidates"] = self.cleave_targets(actor, target, origin, profile, self.actors)

    def offer_cleave(self, frame):
        if not frame.get("cleave_candidates"):
            return False
        actor, target, profile = frame["actor"], frame["target"], frame["profile"]
        if self.conditions(actor) & _NO_ACTION:
            return False
        candidates = self.cleave_targets(actor, target, frame["cleave_origin"], profile, frame["cleave_candidates"])
        if not candidates:
            return False
        self.settled_events = self.settled_events or []
        options = [PendingOption(f"cleave:{i}", f"顺劈{self.name(person)}", "cleave", {"target": person})
                   for i, person in enumerate(candidates)]
        options.append(PendingOption("pass_cleave", "放弃顺劈", "cleave"))
        self.window("decision", actor, "可用同一把武器顺劈另一目标。", options,
                    {"kind": "cleave", "actor": actor, "target": target, "origin": frame["cleave_origin"],
                     "candidates": candidates, "profile": profile, "after": frame["after"],
                     "turn_id": self.state["turn_id"]})
        return True

    def respond_cleave(self, actor, frame, option):
        require(m27_enabled(self.state) and actor == self.state.get("player_id") == frame["actor"]
                and frame["turn_id"] == self.state["turn_id"], "invalid_pending_choice")
        if option["option_id"] == "pass_cleave":
            self.resume(frame["after"])
            return
        profile = frame["profile"]
        target = option["args"].get("target")
        weapon = self.weapon_attack_profile(actor, profile["weapon_id"],
                                            weapon_instance_id=profile.get("weapon_instance_id"))
        require(weapon and mastery_for_weapon(self.state, actor, profile["weapon_id"]) == "cleave"
                and target in self.cleave_targets(actor, frame["target"], frame["origin"], profile, frame["candidates"])
                and self.actors[actor].get("cleave_turn") != self.state["turn_id"], "cleave_unavailable")
        self.able(actor)
        self.actors[actor]["cleave_turn"] = self.state["turn_id"]
        child = self.supplemental_attack(profile, actor, "cleave", profile["attack_id"])
        for key in ("attack_id", "ready_attack"):
            child.pop(key, None)
        self.start_attack(actor, target, child, after=frame["after"])

    def weapon_mastery_aftermath(self, frame):
        actor, target, profile = frame["actor"], frame["target"], frame["profile"]
        mastery = profile["mastery"]
        if mastery not in ("sap", "vex", "slow", "topple") or "dead" in self.conditions(target):
            return
        if mastery in ("vex", "slow") and not frame.get("dealt_weapon_damage"):
            return
        public = not frame.get("anonymous_source") and self.visible(actor) and self.visible(target)
        details = {key: profile[key] for key in _M27_ATTACK_FACTS if key in profile}
        target_row = self.actors[target]
        if mastery == "topple":
            if self.conditions(target) & {"prone", "unconscious"} or "prone" in target_row.get("condition_immunities", ()):
                return
            dc = 8 + self.proficiency(actor) + self.modifier(actor, profile["attack_ability"])
            if not self.saving_throw(target, "con", dc, source=actor, public=public, kind="mastery_topple_save", **details):
                target_row["conditions"].append("prone")
                self.event("mastery_topple", actor, target, public=public, **details,
                           summary=f"{self.name(actor)}用短棍绊倒了{self.name(target)}。")
            return
        kind = f"weapon_{mastery}"
        already = mastery_marks(self.state, kind, target, source=actor)
        before_speed = movement_allowance(self.state, target) if mastery == "slow" else None
        turn = self.state["turn_id"]
        boundary = {"turn_boundary": [actor, "end" if mastery == "vex" else "start"], "cast_turn": turn,
                    "exploration_expiry_turn": turn + (2 if mastery == "vex" else 1)}
        if already:
            self.effects[already[0]].update(**boundary, publicly_applied=public)
        else:
            self.add_effect(kind, actor, [target], event_target=target, public=public,
                            publicly_applied=public, **boundary)
        if mastery == "slow":
            target_row["resources"]["movement_ft"] += movement_allowance(self.state, target) - before_speed
        text = {"sap": "下一次攻击受到削弱", "vex": "受到扰乱", "slow": "被武器减速 10 尺"}[mastery]
        self.event(f"mastery_{mastery}", actor, target, public=public, **details,
                   summary=f"{self.name(target)}{text}。")

    def attack_aftermath(self, frame):
        actor, target, profile = frame["actor"], frame["target"], frame["profile"]
        if profile.get("thrown"):
            self.land_weapon(actor, target, profile["weapon_id"], sacred=frame.get("sacred_weapon"),
                             public=not frame.get("anonymous_source"),
                             light_primary=profile.get("light_primary_throw", False))
        if profile.get("mastery"):
            self.weapon_mastery_aftermath(frame)
            if self.offer_cleave(frame):
                return None
        if profile.get("spell_id") in ("fire_bolt", "scorching_ray"):
            self.ignite_web(self.actors[target]["pos"])
        if profile.get("spell_id") == "scorching_ray":
            patch = self.oil_at(self.actors[target]["pos"])
            if patch is not None:
                self.ignite_oil(actor, patch)
        if profile.get("spell_id") == "guiding_bolt" and encounter.in_play(self.actors[target]):
            self.add_effect("guiding_bolt", actor, [target], event_target=target, turn_boundary=[actor, "start"],
                            exploration_expiry_turn=self.state["turn_id"] + 2,
                            **({"cast_level": profile["cast_level"]} if "cast_level" in profile else {}))
            self.event("guiding_bolt_marked", actor, target,
                       summary=f"{self.name(target)}身上亮起曳光，下一次针对其的攻击检定获得优势。")
        if encounter.in_play(self.actors[target]) and "dead" not in self.conditions(target):
            if profile.get("wolf_topple") and size_rank(self.actors[target]) <= _SIZE_RANK["medium"]:
                row = self.actors[target]
                if "prone" not in (self.conditions(target) | set(row.get("condition_immunities", ()))):
                    row["conditions"].append("prone")
                    self.event("wolf_bite_topple", actor, target, summary=f"{self.name(target)}被狼咬扑倒。")
            if profile.get("spell_id") in _DRUID_ATTACK_SPELLS:
                self.druid_attack_rider(actor, target, profile)
        if (profile.get("repel_ft") and not self.conditions(actor) & _NO_ACTION
                and encounter.in_play(self.actors[target]) and "dead" not in self.conditions(target)
                and size_rank(self.actors[target]) <= _SIZE_RANK["large"]):
            origin, start = self.actors[actor]["pos"], self.actors[target]["pos"]
            return {"kind": "repelling_blast", "actor": actor, "target": target, "from_pos": start,
                    "path": self.grid.repelling_path(origin, start, profile["repel_ft"]), "after": frame["after"]}
        if (profile.get("technique") and not self.conditions(actor) & _NO_ACTION
                and self.actors[target]["hp"] > 0 and "dead" not in self.conditions(target)):
            return self.open_hand_technique(frame)
        if frame.get("cunning_choice") == "cunning_strike_trip":
            if (encounter.in_play(self.actors[target]) and size_rank(self.actors[target]) <= _SIZE_RANK["large"]
                    and "prone" not in self.actors[target].get("condition_immunities", ())):
                dc = 8 + self.proficiency(actor) + self.modifier(actor, "dex")
                if not self.saving_throw(target, "dex", dc, kind="cunning_strike_save", source=actor,
                                         cunning_strike=True):
                    if "prone" not in self.conditions(target):
                        self.actors[target]["conditions"].append("prone")
                    self.event("cunning_strike_trip", actor, target, cunning_strike=True,
                               summary=f"{self.name(actor)}绊倒了{self.name(target)}。")
        elif frame.get("cunning_choice") == "cunning_strike_withdraw" and not self.conditions(actor) & _NO_ACTION:
            return self.half_speed_move(actor, position(frame["cunning_destination"]), "cunning_strike",
                                        then=frame["after"])
        return frame["after"]

    def open_hand_technique(self, frame):
        actor, target, profile = frame["actor"], frame["target"], frame["profile"]
        technique = profile["technique"]
        context = {"technique": technique, "strike_index": profile["strike_index"], "open_hand": True}
        if technique == "addle":
            if not self.effect_on(target, "open_hand_addle"):
                self.add_effect("open_hand_addle", actor, [target], event_target=target, turn_boundary=[target, "start"])
            self.event("open_hand_addle", actor, target, applied=True, **context,
                       summary=f"{self.name(target)}受到扰乱，到下回合开始前无法发动借机攻击。")
        else:
            ability = "str" if technique == "push" else "dex"
            saved = self.saving_throw(target, ability, monk_focus_dc(self.actors[actor]), kind="open_hand_save",
                                      source=actor, **context)
            if not saved and technique == "push":
                origin, start = self.actors[actor]["pos"], self.actors[target]["pos"]
                return {"kind": "repelling_blast", "actor": actor, "target": target, "from_pos": start,
                        "path": self.grid.repelling_path(origin, start, profile["push_ft"]), "after": frame["after"],
                        "open_hand": context}
            if not saved:
                row = self.actors[target]
                applied = "prone" not in (self.conditions(target) | set(row.get("condition_immunities", ())))
                if applied:
                    row["conditions"].append("prone")
                self.event("open_hand_topple", actor, target, applied=applied, **context,
                           summary=f"{self.name(target)}被散打技法击倒。" if applied else "")
        return frame["after"]

    def repelling_step(self, frame):
        if frame.get("thunderwave"):
            with self.area_events():
                return self.push_step(frame)
        return self.push_step(frame)

    def push_step(self, frame):
        actor, target = frame["actor"], frame["target"]
        before = self.actors[target]["pos"]
        if (not frame["path"] or before != frame["from_pos"]
                or not frame.get("thunderwave") and self.conditions(actor) & _NO_ACTION
                or not encounter.in_play(self.actors[target])
                or "dead" in self.conditions(target)):
            return frame["after"]
        dest, *remaining = frame["path"]
        if position(dest) in self.occupied(target) or self.grid.step_cost_ft(before, dest) is None:
            return frame["after"]
        candidates = self.ready_before_movement(target)
        before_known = self.cell_known_to_player(before)
        self.place_actor(target, dest)
        self.refresh_grapples()
        self.refresh_web_targets()
        self.refresh_hidden()
        open_hand = frame.get("open_hand")
        wave = frame.get("thunderwave")
        kind = "open_hand_push" if open_hand else "thunderwave_push" if wave else "repelling_blast"
        technique_name = "散打技法" if open_hand else "雷鸣波" if wave else "斥力魔爆"
        self.event(kind, actor, target, distance_ft=5, to_pos=dest,
                   public=self.cell_known_to_player(dest), **({"from_pos": before} if before_known else {}),
                   **({"applied": True, **open_hand} if open_hand else {}),
                   **(wave or {}),
                   summary=f"{self.name(target)}被{technique_name}推退 5 英尺。")
        self.expire_hand()
        before_conditions = self.conditions(target) if m26_enabled(self.state) else set()
        self.enter_ground(target, position(before))
        if m26_enabled(self.state) and ((self.conditions(target) - before_conditions) & _NO_ACTION):
            remaining = []
        self.illusion_on_move(target)
        follow = {"kind": "ready_reactions", "candidates": candidates,
                  "after": {**frame, "path": remaining, "from_pos": dest}}
        if wave:
            if not self.visible(target):
                follow["candidates"] = []
            follow["area_ready"] = True
        return self.moving_area_entries({target: position(before)}, follow)

    def land_weapon(self, actor, target, weapon_id, *, sacred=None, public=True, light_primary=False):
        spec = self.rules.weapons[weapon_id]
        sequence = self.state.setdefault("thrown_weapon_seq", {})
        objects = self.state["objects"]
        number = sequence.get(weapon_id, 0) + 1
        key = f"thrown:{weapon_id}:{number}"
        while key in objects:
            number += 1
            key = f"thrown:{weapon_id}:{number}"
        sequence[weapon_id] = number
        row = self.actors[target]
        pos, zone = list(row["pos"]), row.get("zone")
        name = f"{spec['name']}{number}号"
        objects[key] = {"kind": "item", "weapon_id": weapon_id, "name": name,
                        "aliases": [spec["name"], f"地上的{spec['name']}"], "pos": pos,
                        "zone": zone, "holder": zone, "weight_lb": spec["weight_lb"]}
        if light_primary:
            objects[key]["light_primary"] = [actor, self.state["turn_id"]]
        self.event("weapon_landed", actor, public=public and self.cell_known_to_player(pos), weapon_id=weapon_id,
                   object_id=key, pos=pos, summary=f"{name}落在 {tuple(pos)}。")
        if sacred is not None:
            self.remove_effect(sacred, "weapon_left_hand")

    def colossus_slayer(self, actor, target, profile, critical, *, anonymous=False):
        row, defender = self.actors[actor], self.actors[target]
        turn_id = self.state["turn_id"]
        if ("colossus_slayer" not in row.get("traits", ()) or not self.rules.weapons.get(profile.get("weapon_id"))
                or profile["weapon_id"] == "unarmed" or "spell_id" in profile
                or defender["hp"] >= defender["max_hp"] or row.get("colossus_slayer_turn") == turn_id):
            return None
        roll = self.roller(actor, target, private=anonymous).dice("1d8", critical=critical)
        row["colossus_slayer_turn"] = turn_id
        self.event("colossus_slayer", actor, target, rolls=[roll], public=not (anonymous and self.private_dice), raw_amount=roll.total,
                   damage_type=profile["damage_type"], critical=critical,
                   summary=f"{self.name(actor)}的巨像杀手追加 {roll.total} 点武器伤害。")
        return roll

    def cunning_strike_window(self, actor, target, frame):
        options = [PendingOption("cunning_strike_none", "正常偷袭", "cunning_strike")]
        if size_rank(self.actors[target]) <= _SIZE_RANK["large"]:
            options.append(PendingOption("cunning_strike_trip", "绊倒（少掷 1d6）", "cunning_strike"))
        for x, y in half_speed_paths(self.state, self.grid, actor):
            options.append(PendingOption(f"cunning_strike_withdraw:{x}_{y}", f"撤退至（{x}，{y}）（少掷 1d6）",
                                         "cunning_strike", {"destination": [x, y]}))
        options.append(PendingOption("cunning_strike_skip_sneak", "本击不使用偷袭", "cunning_strike"))
        self.settled_events = self.settled_events or []
        self.window("decision", actor, "攻击已命中。如何结算偷袭？", options,
                    {"kind": "cunning_strike", "attack": frame})

    def sneak_attack_available(self, actor, target, profile, mode):
        row = self.actors[actor]
        return (("sneak_attack" in row.get("traits", ()) or row.get("class_id") == "rogue")
                and not profile.get("spell_id")
                and (profile.get("finesse") or "range_ft" in profile and not profile.get("thrown"))
                and row.get("sneak_attack_turn") != self.state["turn_id"] and mode != "disadvantage"
                and (mode == "advantage" or self.adjacent_ally(actor, target)))

    def sneak_attack(self, actor, target, profile, mode, critical, *, anonymous=False, cunning=None):
        if cunning == "cunning_strike_skip_sneak" or not self.sneak_attack_available(actor, target, profile, mode):
            return None
        row = self.actors[actor]
        dice = ceil(row.get("level", 1) / 2) - (cunning in ("cunning_strike_trip", "cunning_strike_withdraw"))
        roll = self.roller(actor, target, private=anonymous).dice(f"{dice}d6", critical=critical)
        row["sneak_attack_turn"] = self.state["turn_id"]
        self.event("sneak_attack", actor, target, rolls=[roll], public=not (anonymous and self.private_dice),
                   **({"cunning_strike": True} if cunning is not None else {}),
                   **{key: profile[key] for key in _M27_ATTACK_FACTS if key in profile and profile.get("attack_id")},
                   raw_amount=roll.total,
                   damage_type=profile["damage_type"], critical=critical,
                   summary=f"{self.name(actor)}发动偷袭，额外掷出 {roll.total} 点伤害。")
        return roll

    def adjacent_ally(self, actor, target):
        team = self.actors[actor].get("team")
        dest = self.actors[target]["pos"]
        order = None
        if private_visibility(self.state):
            order = (self.state.get("encounter") or {}).get("order", ())
            if actor not in order or target not in order:
                return False
        return team is not None and any(
            other not in (actor, target) and row.get("pos") is not None
            and row.get("team") == team
            and not self.conditions(other) & _NO_ACTION and distance_ft(row["pos"], dest) <= 5
            and (order is None or other in order and self.visible(other) and self.grid.has_clear_path(row["pos"], dest))
            for other, row in self.actors.items()
        )

    def damage_after_defenses(self, target, amount, damage_type, conditions):
        row = self.actors[target]
        if (damage_type in row.get("immunities", ()) or "petrified" in conditions and damage_type == "poison"
                or damage_type == "thunder" and actor_silenced(self.state, target)):
            return 0, ["免疫"]
        adjustments = []
        resistant = (damage_type in row.get("resistances", ()) or "petrified" in conditions
                     or damage_type in ("bludgeoning", "piercing", "slashing") and rage_state(self.state, target) is not None)
        if damage_type == "fire" and amount > int(resistant):
            coating = effect_key(self.state, target, "oil_coating")
            if coating is not None:
                self.remove_effect(coating, "ignited")
                amount += 5
                adjustments.append("灯油追加5点")
        if resistant:
            amount //= 2
            adjustments.append("抗性减半")
        if damage_type in row.get("vulnerabilities", ()):
            amount *= 2
            adjustments.append("易伤翻倍")
        return amount, adjustments

    def damage(self, source, target, amount, damage_type, *, rolls=(), critical=False, kind="damage", bonus_damage=(),
               environmental=False, visible_hostility_only=False, anonymous_source=False, **details):
        row = self.actors[target]
        conditions = self.conditions(target)
        packets = [(amount, damage_type, rolls), *bonus_damage]
        applied = [(*self.damage_after_defenses(target, max(0, raw), dtype, conditions), dtype, dice)
                   for raw, dtype, dice in packets]
        amount = sum(raw for raw, _, _, _ in applied)
        if amount > 0 and self.rest_interruptions is not None:
            self.rest_interruptions.add(target)
        before_hp = row["hp"]
        before_max = row["max_hp"]
        absorbed = min(amount, row["temp_hp"])
        row["temp_hp"] -= absorbed
        hp_after = max(0, before_hp - (amount - absorbed))
        fortitude = None
        if (before_hp > 0 and hp_after == 0 and "dead" not in conditions and damage_type != "radiant"
                and not any(raw and dtype == "radiant" for raw, _, dtype, _ in applied)
                and not critical and "undead_fortitude" in row.get("traits", ())):
            dc = 5 + amount
            total, save_rolls = self._saving_throw_roll(target, "con")
            survived = total >= dc
            fortitude = (dc, total, save_rolls, survived)
            if survived:
                hp_after = 1
        life_drain = m24_enabled(self.state) and details.get("life_drain") and amount > 0
        if life_drain:
            row.setdefault("normal_max_hp", before_max + row.get("max_hp_reduction", 0))
            row["max_hp_reduction"] = row.get("max_hp_reduction", 0) + amount
            row["max_hp"] = (effective_max_hp(row) if m26_enabled(self.state)
                             else max(0, row["normal_max_hp"] - row["max_hp_reduction"]))
            hp_after = min(hp_after, row["max_hp"])
        row["hp"] = hp_after
        hp_so_far = before_hp
        temp_left = absorbed
        for i, (raw, adjustments, dtype, dice) in enumerate(applied):
            blocked = min(temp_left, raw)
            temp_left -= blocked
            hp_so_far = max(hp_after, hp_so_far - (raw - blocked))
            roll_total = sum(roll.total for roll in dice)
            if dice and not adjustments and roll_total != raw:
                adjustments = ["最低为零" if roll_total < 0 and raw == 0 else "伤害结算"]
            self.event(kind, source, target, rolls=dice, amount=raw, damage_type=dtype,
                       **({"damage_adjustments": adjustments} if adjustments else {}),
                       public=not anonymous_source, absorbed=blocked,
                       hp_after=hp_after if i == len(applied) - 1 else hp_so_far,
                       summary=f"{self.name(target)}受到 {raw} 点伤害。", **details)
        if self.private_dice is not None and source in self.actors:
            anonymous_source = anonymous_source or not self.visible(source)
        # Hidden attackers keep their identities, attack rolls and damage dice
        # private. The player can still observe their own resolved HP changes.
        if ((target == self.state.get("player_id")
             or encounter.companion(self.state) is not None and target == "ally" and self.visible(target))
                and (source in self.actors and (anonymous_source or not self.visible(source))
                     or self.grid.lighting_enabled and anonymous_source)):
            losses = []
            if absorbed:
                losses.append(f"{absorbed} 点临时生命值")
            if before_hp > hp_after:
                losses.append(f"{before_hp - hp_after} 点生命值")
            if losses:
                self.event("health_loss", target, summary=f"{self.name(target)}损失 {'、'.join(losses)}。")
        if life_drain:
            if anonymous_source:
                if self.visible(target) and target in (self.state.get("player_id"), "ally"):
                    self.event("max_hp_reduced", target, amount=before_max - row["max_hp"], max_hp=row["max_hp"],
                               life_drain=True, summary=f"{self.name(target)}的生命上限降至 {row['max_hp']}。")
            else:
                self.event("max_hp_reduced", source, target, amount=before_max - row["max_hp"],
                           max_hp=row["max_hp"], life_drain=True,
                           summary=f"{self.name(target)}的生命上限降至 {row['max_hp']}。")
        if fortitude is not None:
            dc, total, save_rolls, survived = fortitude
            name = self.name(target)
            summary = (f"{name}凭不死韧性挺住了致命一击，勉强留存 1 点生命值。"
                       if survived else f"{name}的不死韧性豁免失败。")
            self.event("undead_fortitude_save", target, source, summary=summary, rolls=save_rolls,
                       public=not anonymous_source, ability="con", dc=dc, total=total, success=survived, survived=survived,
                       damage_type=damage_type, damage_taken=amount)
        if amount == 0:
            return False
        if not visible_hostility_only or self.visible(target):
            self.mark_hostility(source, [target])
        if m25_enabled(self.state):
            self.end_hypnotic_pattern(target, "damage", public=not anonymous_source)
        if row["hp"] == 0:
            if row["max_hp"] == 0 or not row.get("death_saves", False) or amount - absorbed - before_hp >= before_max:
                self.record_death(target)
                if life_drain:
                    row.pop("stable", None)
            elif before_hp == 0:
                if row.get("stable"):
                    self.clear_solo_withdrawal(target)
                row["stable"] = False
                row["death_failures"] = row.get("death_failures", 0) + (2 if critical else 1)
                if row["death_failures"] >= 3:
                    self.record_death(target)
            row.pop("stable_recover_at_sec", None)
            died = row.get("dead")
            outcome = "已经阵亡" if died and m26_enabled(self.state) else "倒下了"
            self.event("died" if died else "downed", target, summary=f"{self.name(target)}{outcome}。")
            if before_hp > 0:
                for effect in self.effects.values():
                    if effect["kind"] == "hex" and target in effect["targets"]:
                        effect["dropped_turn"] = self.state["turn_id"]
                if not environmental:
                    self.dark_ones_blessing(source, target)
        for effect_id, effect in list(self.effects.items()):
            if (effect["kind"] in ("narrative_suggestion", "narrative_charm_person")
                    and target in effect["targets"] and source in self.actors
                    and not self.is_enemy(source, effect["owner"])):
                self.remove_effect(effect_id, "damage")
            if effect["kind"] == "turn_undead" and target in effect["targets"] and kind != "sear_undead":
                self.remove_effect(effect_id, "damage")
        self.refresh_grapples()
        if self.conditions(target) & _NO_ACTION:
            self.end_incapacitated_effects(target)
        elif row.get("concentration"):
            dc = min(30, max(10, amount // 2))
            privacy = {"public": False} if anonymous_source and self.private_dice is not None else {}
            if self.grid.lighting_enabled:
                effect = self.effects[row["concentration"]]
                spell_id = effect["kind"]
                spell = self.rules.spells.get(spell_id)
                privacy.update(spell_name=spell.zh if spell else spell_id, spell_id=spell_id)
                if source in self.actors and not self.visible(source):
                    privacy["public"] = False
            if not self.saving_throw(target, "con", dc, kind="concentration_save", **privacy):
                self.end_concentration(target, "damage")
        return True

    def dark_ones_blessing(self, source, target):
        if source not in self.actors or source == target:
            return
        dest = self.actors[target].get("pos")
        for actor, row in self.actors.items():
            if ("dark_ones_blessing" not in row.get("traits", ()) or "dead" in self.conditions(actor)
                    or not self.is_enemy(actor, target)):
                continue
            origin = row.get("pos")
            if actor != source and (origin is None or dest is None or distance_ft(origin, dest) > 10):
                continue
            amount = max(1, row.get("level", 1) + self.modifier(actor, "cha"))
            gained = amount - row["temp_hp"]
            if gained > 0:
                row["temp_hp"] = amount
                self.event("dark_ones_blessing", actor, amount=gained, temp_hp=amount,
                           summary=f"{self.name(actor)}获得了 {gained} 点临时生命值。")

    def heal(self, actor, target, amount, rolls=(), *, kind="healed", **details):
        row = self.actors[target]
        before = row["hp"]
        row["hp"] = min(row["max_hp"], before + max(0, amount))
        if row["hp"] > 0:
            for flag in ("death_successes", "death_failures", "stable", "stable_recover_at_sec"):
                row.pop(flag, None)
            if before == 0:
                self.clear_solo_withdrawal(target)
        actual = row["hp"] - before
        self.event(kind, actor, target, rolls=rolls, amount=actual, hp_after=row["hp"],
                   summary=f"{self.name(target)}恢复了 {actual} 点生命值。", **details)

    def clear_solo_withdrawal(self, actor):
        for row in self.actors.values():
            if row.get("ai_stood_down_for") == actor:
                row.pop("ai_stood_down_for")

    def record_death(self, actor):
        row = self.actors[actor]
        if (m25_enabled(self.state) or m26_enabled(self.state)) and not row.get("dead"):
            row["died_at_sec"] = self.state["clock_sec"]
        row["dead"] = True

    def death_save(self, actor):
        row = self.actors[actor]
        if (row["hp"] > 0 or not row.get("death_saves") or row.get("stable")
                or "dead" in self.conditions(actor)):
            return
        # Capture the bonuses before a fatal save ends attunement or a natural 20 becomes a heal.
        items = save_item_details(self.state, actor)
        natural, total, rolls = self.test_roll(actor, len(items), bless=True)
        if natural == 20:
            self.heal(actor, actor, 1, rolls=rolls, **items)
            return
        inspiration = {}
        if natural != 1:
            total, inspired = self.inspire_roll(actor, total, 10, kind="death_save")
            if inspired is not None:
                inspiration.update(bardic_inspiration=True, bardic_inspiration_total=total)
        result = "death_successes" if natural != 1 and total >= 10 else "death_failures"
        row[result] = row.get(result, 0) + (2 if natural == 1 else 1)
        if row.get("death_failures", 0) >= 3:
            self.record_death(actor)
        elif row.get("death_successes", 0) >= 3:
            row["stable"] = True
            row.pop("death_successes", None)
            row.pop("death_failures", None)
            if encounter.solo_player(self.state, actor) or encounter.companion(self.state) is not None:
                self.schedule_stable_recovery(actor)
        self.event("death_save", actor, rolls=rolls, success=result == "death_successes",
                   stable=row.get("stable", False), dead=row.get("dead", False), **items, **inspiration,
                   summary=f"{self.name(actor)}进行了死亡豁免。")

    def can_cast(self, actor, spell_id, spell, slot):
        return spell_available(self.state, actor, spell_id, spell, slot)

    def metamagic_options(self, actor, spell_id, spell, args):
        if "metamagic" not in args:
            require("heightened_target" not in args, "invalid_heightened_target")
            return {}
        kind = args["metamagic"]
        require(kind in ("quickened", "heightened"), "invalid_metamagic")
        reason = metamagic_refusal(self.state, actor, kind)
        require(reason is None, reason)
        if kind == "quickened":
            require(spell.cost == "action" and "heightened_target" not in args, "invalid_metamagic")
            return {"metamagic": kind}
        require(spell_id in _HEIGHTENABLE_SPELLS, "invalid_metamagic")
        if "heightened_target" in args:
            require(isinstance(args["heightened_target"], str) and args["heightened_target"], "invalid_heightened_target")
        return {"metamagic": kind, "heightened_target": args.get("heightened_target")}

    def bind_heightened(self, actor, options, targets, *, area=False):
        if options.get("metamagic") != "heightened":
            return options
        target = options.get("heightened_target")
        if target is None and not area and len(targets) == 1:
            target = targets[0]
        require(target in targets and actor_visible(self.state, self.grid, actor, target), "invalid_heightened_target")
        return {**options, "heightened_target": target}

    def spend_spell(self, actor, spell_id, spell, slot, *, free=False, metamagic=None, heightened_target=None, **details):
        if spell_id == "minor_illusion" and self.illusion_metamagic:
            metamagic = self.illusion_metamagic
        require(spell_available(self.state, actor, spell_id, spell, slot, free=free, metamagic=metamagic),
                "spell_unavailable")
        if spell.level and self.rest_interruptions is not None:
            self.rest_interruptions.add(actor)
        self.spend(actor, "bonus" if metamagic == "quickened" else spell.cost, magic=True)
        if "V" in spell.components:
            self.reveal(actor, "verbal_spell")
        row = self.actors[actor]
        if spell.level and row.get("class_id") == "sorcerer":
            row["leveled_cast_turn"] = self.state["turn_id"]
        daily = row.get("daily_spells", {}).get(spell_id)
        if daily is not None:
            daily["uses"] -= 1
            details["uses"] = daily["uses"]
            details["daily"] = True
        elif spell.level and not free:
            left = expend_spell_slot(row, slot)
            row["slot_turn"] = self.state["turn_id"]
            self.event("spell_slot_spent", actor, slot_level=slot, left=left)
        if spell.concentration:
            self.end_concentration(actor, "new_concentration")
        if free:
            details["free"] = True
        return self.record_spell_cast(actor, spell_id, spell, slot, metamagic, heightened_target, **details)

    def declare_counterable_spell(self, actor, spell_id, spell, slot, parameters, options):
        player = self.state.get("player_id")
        guard = self.rules.spells.get("counterspell")
        if (not m24_enabled(self.state) or self.actors[actor].get("team") != "hostile"
                or not spell.components or player not in self.actors or guard is None
                or not self.visible(actor)):
            return False
        origin, source = self.actors[player]["pos"], self.actors[actor]["pos"]
        if (origin is None or source is None or distance_ft(origin, source) > guard.range_ft
                or not self.grid.has_clear_path(origin, source) or "blinded" in self.conditions(player)):
            return False
        choices = [PendingOption("counterspell" if rank == 3 else f"counterspell_{rank}",
                                 f"施放反制法术（{rank} 环）", "counterspell", {"slot_level": rank})
                   for rank in range(3, 10) if spell_available(self.state, player, "counterspell", guard, rank)]
        if not choices:
            return False
        visible_cast = sorted(person for person in self.actors if self.visible(person))
        if spell.level and self.rest_interruptions is not None:
            self.rest_interruptions.add(actor)
        self.spend(actor, "bonus" if options.get("metamagic") == "quickened" else spell.cost, magic=True)
        if "V" in spell.components:
            self.reveal(actor, "verbal_spell")
        if spell.concentration:
            self.end_concentration(actor, "new_concentration")
        row = self.actors[actor]
        daily = row.get("daily_spells", {}).get(spell_id)
        cost = {}
        if daily is not None:
            daily["uses"] -= 1
            cost.update(uses=daily["uses"], daily=True)
        elif slot:
            row["spell_slot_reserved_turn"] = self.state["turn_id"]
        with self.area_events(visible_actors=visible_cast):
            self.event("spell_declared", actor, spell_id=spell_id, summary=f"{self.name(actor)}正在施放{spell.zh}。")
        choices.append(PendingOption("pass_counterspell", "放弃反制", "counterspell"))
        self.window("reaction", player, f"{self.name(actor)}正在施法。是否反制？", choices, {
            "kind": "counterspell", "actor": actor, "spell_id": spell_id, "slot_level": slot,
            "turn_id": self.state["turn_id"], "parameters": parameters, "options": options, "cost": cost,
            "visible_actors": visible_cast,
        })
        return True

    def respond_counterspell(self, actor, frame, option):
        source, spell_id, slot = (frame[key] for key in ("actor", "spell_id", "slot_level"))
        spell = self.rules.spells[spell_id]
        require(frame["turn_id"] == self.state["turn_id"], "invalid_pending_choice")
        blocked = False
        if option["option_id"] != "pass_counterspell":
            rank = option["args"]["slot_level"]
            reaction = self.rules.spells["counterspell"]
            cast = self.spend_spell(actor, "counterspell", reaction, rank)
            context = self.spell_save_context(actor, "counterspell", 8 + self.spellcasting(actor)[1], cast)
            with self.area_events(visible_actors=frame["visible_actors"]):
                blocked = not self.spell_save(source, "con", context, kind="counterspell_save", source=actor,
                                              spell_id="counterspell", counterspell=True)
                self.event("counterspell_resolved", actor, source, blocked=blocked, spell_id=spell_id, **cast,
                           summary=f"{self.name(actor)}{'打断了' if blocked else '未能打断'}{self.name(source)}的施法。")
        row = self.actors[source]
        row.pop("spell_slot_reserved_turn", None)
        if blocked:
            return
        if slot and not frame["cost"]:
            left = expend_spell_slot(row, slot)
            row["slot_turn"] = self.state["turn_id"]
            self.event("spell_slot_spent", source, slot_level=slot, left=left)
        if slot and row.get("class_id") == "sorcerer":
            row["leveled_cast_turn"] = self.state["turn_id"]
        cast = self.record_spell_cast(source, spell_id, spell, slot, **{
            "metamagic": None, **frame["options"], **frame["cost"],
        })
        args = frame["parameters"]
        if spell_id == "hold_person":
            self.mark_hostility(source, args["targets"])
            self.apply_hold_person(source, spell, args["targets"], args["dc"], cast)
        elif spell_id == "spiritual_weapon":
            self.apply_spiritual_weapon(source, spell, slot, args["target"], position(args["pos"]), cast)

    def record_spell_cast(self, actor, spell_id, spell, slot, metamagic, heightened_target=None, **details):
        cast = {}
        if m23_enabled(self.state):
            self.cast_levels[actor, spell_id] = slot
        bard_spell = (spell_id in ("vicious_mockery", "faerie_fire", "shatter")
                      or spell_id == "healing_word" and self.actors[actor].get("class_id") == "bard")
        grouped = bool(metamagic or spell_id == "burning_hands" or bard_spell
                       or encounter.companion(self.state) is not None and spell_id in _SUPPORT_SPELLS
                       or spell_id in _DRUID_AREA_SPELLS or spell_id in _DRUID_ATTACK_SPELLS
                       or self.grid.lighting_enabled and spell_id in ("hold_person", "spiritual_weapon")
                       or spell_id in ("shillelagh", "counterspell", "spirit_guardians")
                       or m25_enabled(self.state) and spell_id in _M25_SPELLS
                       or m26_enabled(self.state) and (spell_id in _M26_SPELLS or details.get("wand_of_magic_missiles"))
                       or tier_two(self.state, actor) and spell_id in ("fireball", "dispel_magic", "eldritch_blast"))
        if self.settled_events is None and (grouped or sorcerer_spell(self.actors[actor], spell_id)):
            # An exploration opener can reach a Shield window during automatic initiative.
            self.settled_events = []
        if grouped:
            number = (self.state.get("private_area_seq", 0) - 1
                      if self.private_dice is not None and not self.visible(actor)
                      else self.state["event_seq"] + 1)
            cast["cast_id"] = f"cast:{number}"
        if metamagic:
            cast["metamagic"] = metamagic
            row = self.actors[actor]
            points = sorcery_points(row)
            points["uses"] -= METAMAGIC_COST
            if metamagic == "quickened":
                row["quickened_turn"] = self.state["turn_id"]
            label = "瞬发" if metamagic == "quickened" else "极效"
            self.event("metamagic_used", actor, heightened_target, spell_id=spell_id, **cast,
                       cost=METAMAGIC_COST, current=points["uses"],
                       summary=f"{self.name(actor)}消耗 {METAMAGIC_COST} 点术法点施展{label}。")
        self.event("spell_cast", actor, spell_id=spell_id, slot_level=slot, **cast, **details,
                   summary=(f"{self.name(actor)}使用魔杖施放了{spell.zh}。" if details.get("wand_of_magic_missiles")
                            else f"{self.name(actor)}施放了{spell.zh}。"))
        if heightened_target is not None:
            cast["heightened_target"] = heightened_target
        return cast

    def spell_save_context(self, actor, spell_id, base_dc, cast):
        return {"owner": actor, "save_dc": base_dc, **cast,
                **({"sorcerer_spell": True} if sorcerer_spell(self.actors[actor], spell_id) else {})}

    def effect_save_dc(self, effect):
        return effect["save_dc"] + bool(effect.get("sorcerer_spell")
                                       and innate_sorcery_remaining(self.state, effect["owner"]))

    def spell_save(self, target, ability, effect, **details):
        dc = self.effect_save_dc(effect)
        for key in ("metamagic", "cast_id"):
            if key in effect:
                details[key] = effect[key]
        if dc > effect["save_dc"]:
            details["innate_sorcery"] = True
        if effect.get("sorcerer_spell") or effect.get("metamagic") or self.grid.lighting_enabled:
            details.setdefault("source", effect["owner"])
        return self.saving_throw(target, ability, dc,
                                 heightened=target == effect.get("heightened_target"), **details)

    def shield_slots(self, actor):
        spell = self.rules.spells.get("shield")
        if spell is None or not spell.executable:
            return []
        return [slot for slot in range(1, 10) if self.can_cast(actor, "shield", spell, slot)]

    def shield_window(self, target, frame, rolls=None):
        options = [
            PendingOption("shield" if slot == 1 else f"shield:{slot}", f"护盾术（{slot} 环）", "cast_spell",
                          {"spell_id": "shield", "slot_level": slot})
            for slot in self.shield_slots(target)
        ]
        self.window("reaction", target, "是否施放护盾术？", [*options, PendingOption("pass", "放弃", "pass")],
                    frame, rolls)

    def rebuke_cover(self, actor, source, spell):
        if (source == actor or source not in self.actors or not encounter.in_play(self.actors[source])
                or "dead" in self.conditions(source)):
            return None
        origin, dest = self.actors[actor].get("pos"), self.actors[source].get("pos")
        if (origin is None or dest is None or distance_ft(origin, dest) > spell.range_ft
                or not actor_visible(self.state, self.grid, actor, source)):
            return None
        return self.grid.cover_bonus(origin, dest)

    def offer_rebuke(self, source, actor, after):
        spell = self.rules.spells.get("hellish_rebuke")
        if (not spell or not spell.executable or "hellish_rebuke" not in self.actors[actor].get("spells", ())
                or self.rebuke_cover(actor, source, spell) is None):
            return after
        options = [
            PendingOption(f"hellish_rebuke:{slot}", f"炼狱叱喝（{slot} 环）", "hellish_rebuke", {"slot_level": slot})
            for slot in range(spell.level, 10) if self.can_cast(actor, "hellish_rebuke", spell, slot)
        ]
        if not options:
            return after
        if self.settled_events is None:
            self.settled_events = []
        self.window("reaction", actor, "是否施放炼狱叱喝？",
                    [*options, PendingOption("pass_rebuke", "放弃", "pass")],
                    {"kind": "hellish_rebuke", "source": source, "after": after})
        return None

    def rebuke_queue(self, frame):
        hits = frame["targets"]
        if not hits:
            return frame.get("after")
        target, *remaining = hits
        following = {**frame, "targets": remaining}
        if frame.get("area_rebuke"):
            if not self.visible(target):
                return following
            with self.area_events(visible_actors=frame.get("visible_actors")):
                return self.offer_rebuke(frame["source"], target, following)
        return self.offer_rebuke(frame["source"], target, following)

    def respond_rebuke(self, actor, frame, option):
        after = frame["after"]
        if option["option_id"] == "pass_rebuke":
            return after
        source = frame["source"]
        spell = self.rules.spells["hellish_rebuke"]
        cover = self.rebuke_cover(actor, source, spell)
        require(cover is not None, "invalid_rebuke_target")
        slot = option["args"]["slot_level"]
        self.spend_spell(actor, "hellish_rebuke", spell, slot)
        _, attack_bonus = self.spellcasting(actor)
        saved = self.saving_throw(source, "dex", 8 + attack_bonus, kind="hellish_rebuke_save", source=actor,
                                  extra=cover, cover_bonus=cover, spell_id="hellish_rebuke")
        roll = self.dice.dice(f"{1 + slot}d10")
        amount = roll.total // 2 if saved else roll.total
        did_damage = self.damage(actor, source, amount, "fire", rolls=[roll], spell_id="hellish_rebuke")
        return self.offer_rebuke(actor, source, after) if did_damage else after

    def cast_shield(self, actor, slot):
        self.spend_spell(actor, "shield", self.rules.spells["shield"], slot)
        self.add_effect("shield", actor, [actor], turn_boundary=[actor, "start"],
                        duration_sec=None if self.combat() else 6)

    def spellcasting(self, actor):
        row = self.actors[actor]
        modifier = self.modifier(actor, row.get("spell_ability", "int"))
        return modifier, modifier + self.proficiency(actor)

    def check_target(self, actor, target, spell, *, visible=True):
        require(isinstance(target, str) and target in self.actors and "dead" not in self.conditions(target),
                "invalid_target")
        origin, dest = self.actors[actor]["pos"], self.actors[target]["pos"]
        if self.grid.lighting_enabled and visible:
            require(actor_visible(self.state, self.grid, actor, target), "unseen_target")
        cover = self.grid.cover_bonus(origin, dest)
        require(cover is not None, "total_cover")
        require(distance_ft(origin, dest) <= (spell.range_ft or 5), "out_of_range")
        require(not visible or actor_visible(self.state, self.grid, actor, target), "unseen_target")

    def cast_hunters_mark(self, actor, spell, slot, target, free):
        reason = hunters_mark_target_refusal(self.state, self.grid, actor, target, spell)
        require(reason is None, reason)
        self.spend_spell(actor, "hunters_mark", spell, slot, free=free)
        if free:
            self.actors[actor]["features"]["favored_enemy"]["uses"] -= 1
        duration = spell.duration_sec if slot <= 2 else 28800 if slot <= 4 else 86400
        self.add_effect("hunters_mark", actor, [target], concentration=True, duration_sec=duration, event_target=target)
        self.event("hunters_mark_applied", actor, target, free=free, slot_level=slot, duration_sec=duration,
                   summary=f"{self.name(actor)}以猎人印记标记了{self.name(target)}。")

    def cast_hex(self, actor, spell, slot, target, ability):
        require(isinstance(ability, str) and ability in ABILITIES, "invalid_hex_ability")
        reason = hunters_mark_target_refusal(self.state, self.grid, actor, target, spell)
        require(reason is None, reason)
        self.spend_spell(actor, "hex", spell, slot)
        duration = (3600, 14400, 28800, 28800, 86400)[min(slot, 5) - 1]
        self.add_effect("hex", actor, [target], concentration=True, duration_sec=duration,
                        event_target=target, ability=ability)
        self.event("hex_applied", actor, target, ability=ability, slot_level=slot, duration_sec=duration,
                   summary=f"{self.name(actor)}对{self.name(target)}施放了脆弱诅咒。")

    def move_hunters_mark(self, actor, args):
        self.move_quarry(actor, args, "hunters_mark", "猎人印记", hunters_mark_move_refusal)

    def move_hex(self, actor, args):
        self.move_quarry(actor, args, "hex", "脆弱诅咒", hex_move_refusal)

    def move_quarry(self, actor, args, kind, label, refusal):
        self.keys(args, "target")
        mark = quarry_effect(self.state, actor, kind)
        reason = refusal(self.state, actor, mark)
        require(reason is None, reason)
        target = args.get("target")
        spell = self.rules.spells.get(kind)
        require(spell is not None and spell.executable, "spell_not_executable")
        reason = hunters_mark_target_refusal(self.state, self.grid, actor, target, spell)
        require(reason is None, reason)
        self.spend(actor, "bonus")
        mark["targets"] = [target]
        details = {}
        if kind == "hex":
            mark.pop("dropped_turn", None)
            details["ability"] = mark["ability"]
        self.event(f"{kind}_moved", actor, target, remaining_sec=mark["expires_at_sec"] - self.state["clock_sec"],
                   summary=f"{self.name(actor)}将{label}转移至{self.name(target)}。", **details)

    def cast_burning_hands(self, actor, spell, slot, direction, options):
        require(isinstance(direction, str) and direction in COMPASS_DIRECTIONS, "invalid_direction")
        origin = self.actors[actor].get("pos")
        require(origin is not None and position(origin) in self.grid.cells, "invalid_position")
        footprint = self.grid.cone_cover(origin, direction, 15)
        targets = self.spell_area_targets(footprint)
        options = self.bind_heightened(actor, options, targets, area=True)
        spell_id = "burning_hands"
        cast = self.spend_spell(actor, spell_id, spell, slot, **options, direction=direction)
        context = self.spell_save_context(actor, spell_id, 8 + self.spellcasting(actor)[1], cast)
        self.mark_hostility(actor, [target for target in targets if self.visible(target)])
        roll = (self.roller(actor, private=not any(self.visible(person) for person in targets))
                if self.grid.lighting_enabled else self.dice).dice(f"{slot + 2}d6")
        public_cast = {key: value for key, value in cast.items() if key != "heightened_target"}
        self.event("burning_hands_damage", actor, public=any(self.visible(person) for person in targets),
                   rolls=[roll], spell_id=spell_id, **public_cast)
        # All saves are against the same casting, before any target drops or loses concentration.
        saves = {}
        for target in targets:
            cover = footprint[position(self.actors[target]["pos"])]
            saves[target] = self.spell_save(target, "dex", context, kind="burning_hands_save", source=actor,
                                            extra=cover, cover_bonus=cover, spell_id=spell_id)
        damaged = []
        for target, saved in saves.items():
            if self.damage(actor, target, roll.total // 2 if saved else roll.total, "fire", half=saved,
                           spell_id=spell_id, visible_hostility_only=True, **public_cast):
                damaged.append(target)
        for cell in footprint:
            patch = self.oil_at(cell)
            if patch is not None and "ignited_by" not in patch:
                self.ignite_oil(actor, patch, visible_hostility_only=True)
            else:
                self.ignite_web(cell)
        if self.grid.lighting_enabled:
            for target, obj in sorted(self.state["objects"].items()):
                if (obj.get("kind") == "brazier" and obj.get("flammable") and not obj.get("lit")
                        and position(obj["pos"]) in footprint and not obj.get("worn_by")
                        and obj.get("holder") in (None, obj.get("zone"))):
                    self.set_brazier(actor, target, True)
        self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged})

    def spell_area_targets(self, cells):
        return [target for target, row in sorted(self.actors.items())
                if row.get("pos") is not None and position(row["pos"]) in cells and "dead" not in self.conditions(target)]

    def lands_aid(self, actor, args):
        self.keys(args, "feature_id", "pos", "damage_targets", "heal_target")
        center = position(args.get("pos"))
        origin = self.actors[actor].get("pos")
        cells = druid_area(self.grid, origin, center, 60, 10)
        targets = args.get("damage_targets")
        heal = args.get("heal_target")
        companion_mode = encounter.companion(self.state) is not None
        require(isinstance(targets, list) and all(isinstance(target, str) for target in targets)
                and len(set(targets)) == len(targets) and "heal_target" in args
                and (targets or (heal is not None if companion_mode else heal == actor)),
                "invalid_targets")
        if companion_mode and heal is not None:
            require(party_target_refusal(self.state, self.grid, actor, heal) is None
                    and position(self.actors[heal]["pos"]) in cells, "invalid_heal_target")
        else:
            require(heal is None or heal == actor and position(origin) in cells, "invalid_heal_target")
        legal = {target for target in self.spell_area_targets(cells)
                 if actor_visible(self.state, self.grid, actor, target)
                 and (not companion_mode or self.actors[target].get("team") == "hostile")}
        require(set(targets) <= legal, "invalid_targets")
        self.spend(actor, "action", magic=True)
        pool = wild_shape_uses(self.actors[actor])
        pool["uses"] -= 1
        if self.settled_events is None:
            self.settled_events = []
        cast = {"cast_id": f"cast:{self.state['event_seq'] + 1}", "feature_id": "lands_aid"}
        self.event("feature_used", actor, pos=list(center), current=pool["uses"], **cast,
                   summary=f"{self.name(actor)}施展了大地之助。")
        self.mark_hostility(actor, [target for target in targets if self.visible(target)])
        context = self.spell_save_context(actor, "lands_aid", 8 + self.spellcasting(actor)[1], cast)
        with self.area_events():
            damaged, _ = self.druid_area_damage(actor, targets, "lands_aid", "2d6", "necrotic", context, cast)
            if heal is not None:
                roll = self.dice.dice("2d6")
                self.heal(actor, heal, roll.total, [roll], kind="lands_aid_heal", **cast)
        self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged, "area_rebuke": True})

    def druid_area_damage(self, actor, targets, name, formula, damage_type, context, details, *, pulse_id=None):
        if not targets:
            return [], []
        known = {target for target in targets if self.visible(target)}
        if pulse_id is not None:
            details = {**details, "pulse_id": pulse_id}
        roll = self.roller(actor, private=not known).dice(formula)
        self.event(f"{name}_damage", actor, rolls=[roll], public=bool(known), **details)
        saves = [(target, self.spell_save(target, "con", context, kind=f"{name}_save", source=actor,
                                          **details)) for target in targets]
        damaged, failed = [], []
        for target, saved in saves:
            before_visible = target in known
            if self.damage(actor, target, roll.total // 2 if saved else roll.total, damage_type,
                           half=saved, visible_hostility_only=True, **details) and before_visible:
                damaged.append(target)
            if not saved:
                failed.append(target)
        return damaged, failed

    def druid_attack_rider(self, actor, target, profile):
        kind = profile["spell_id"]
        cast = {key: profile[key] for key in ("cast_id", "metamagic") if key in profile}
        if existing := effect_key(self.state, target, kind):
            self.remove_effect(existing, "replaced")
        if kind == "starry_wisp":
            self.add_effect(kind, actor, [target], event_target=target, light_radius_ft=10,
                            cast_turn=self.state["turn_id"], exploration_expiry_turn=self.state["turn_id"] + 2)
            self.refresh_hidden()
            self.event("starry_wisp_lit", actor, target, spell_id=kind, light_radius_ft=10, **cast,
                       summary=f"{self.name(target)}身上泛起星辰微光。")
        else:
            before = movement_allowance(self.state, target)
            self.add_effect(kind, actor, [target], event_target=target, turn_boundary=[actor, "start"],
                            cast_turn=self.state["turn_id"], exploration_expiry_turn=self.state["turn_id"] + 1)
            self.actors[target]["resources"]["movement_ft"] += movement_allowance(self.state, target) - before
            self.event("ray_of_frost_slowed", actor, target, spell_id=kind, speed_penalty_ft=10, **cast,
                       summary=f"{self.name(target)}的移速降低了 10 英尺。")

    def druid_spell_attack_profile(self, actor, spell_id, spell):
        _, attack_bonus = self.spellcasting(actor)
        return {"range_ft": spell.range_ft, "attack_bonus": attack_bonus, "damage": "1d8",
                "damage_type": _DRUID_ATTACK_SPELLS[spell_id], "spell_id": spell_id,
                "extra_dice": self.cantrip_extra(actor)}

    def cast_thunderwave(self, actor, spell, slot, direction, options):
        require(direction in ("n", "e", "s", "w"), "invalid_direction")
        origin = self.actors[actor].get("pos")
        require(origin is not None and position(origin) in self.grid.cells, "invalid_position")
        spell_id = "thunderwave"
        targets = self.spell_area_targets(self.grid.forward_cube_cells(origin, direction))
        cast = self.spend_spell(actor, spell_id, spell, slot, direction=direction,
                               **self.bind_heightened(actor, options, targets, area=True))
        context = self.spell_save_context(actor, spell_id, 8 + self.spellcasting(actor)[1], cast)
        details = {key: cast[key] for key in ("cast_id", "metamagic") if key in cast}
        details["spell_id"] = spell_id
        self.mark_hostility(actor, [target for target in targets if self.visible(target)])
        with self.area_events():
            damaged, failed = self.druid_area_damage(actor, targets, spell_id, f"{slot + 1}d8",
                                                    "thunder", context, details)
        push = {"kind": "thunderwave_pushes", "actor": actor, "origin": list(origin), "targets": failed,
                "details": details}
        self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged, "after": push, "area_rebuke": True})

    def thunderwave_pushes(self, frame):
        if not frame["targets"]:
            return None
        target, *remaining = frame["targets"]
        follow = {**frame, "targets": remaining}
        start = self.actors[target].get("pos")
        if start is None or not encounter.in_play(self.actors[target]) or "dead" in self.conditions(target):
            return follow
        return {"kind": "repelling_blast", "actor": frame["actor"], "target": target, "from_pos": list(start),
                "path": self.grid.repelling_path(frame["origin"], start, 10), "after": follow,
                "thunderwave": frame["details"]}

    def cast_moonbeam(self, actor, spell, center, slot, options):
        spell_id = "moonbeam"
        cells = druid_area(self.grid, self.actors[actor].get("pos"), center, spell.range_ft, 5)
        targets = self.spell_area_targets(cells)
        cast = self.spend_spell(actor, spell_id, spell, slot, pos=list(center),
                               **self.bind_heightened(actor, options, targets, area=True))
        context = self.spell_save_context(actor, spell_id, 8 + self.spellcasting(actor)[1], cast)
        context.pop("owner")
        effect_id = self.add_effect(spell_id, actor, [], concentration=True, duration_sec=spell.duration_sec,
                                    pos=list(center), cast_turn=self.state["turn_id"],
                                    hit_turns={}, shape_locked=[], **context)
        self.mark_hostility(actor, [target for target in targets if self.visible(target)])
        self.resume(self.moonbeam_pulse(effect_id, targets))

    def move_moonbeam(self, actor, args):
        self.keys(args, "pos")
        beam_id = effect_key(self.state, actor, "moonbeam", owner=True)
        beam = self.effects.get(beam_id)
        require(moonbeam_move_available(self.state, actor, beam), "moonbeam_move_unavailable")
        center = position(args.get("pos"))
        start = position(beam["pos"])
        finish = druid_area(self.grid, start, center, 60, 5)
        require(center != start, "invalid_spell_point")
        path = self.grid.center_path(start, center)
        require(path is not None, "total_cover")
        self.spend(actor, "action", magic=True)
        visible_from = self.cell_known_to_player(start)
        visible_to = self.cell_known_to_player(center)
        previous = set(self.grid.circle_cells(start, 5))
        swept = set()
        for cell in path[1:]:
            current = set(self.grid.circle_cells(cell, 5))
            swept.update(current - previous)
            previous = current
        beam["shape_locked"] = [target for target in beam["shape_locked"]
                                if self.actors[target].get("pos") is not None
                                and position(self.actors[target]["pos"]) in finish]
        beam["pos"] = list(center)
        with self.area_events():
            self.event("moonbeam_moved", actor, cast_id=beam["cast_id"], spell_id="moonbeam",
                       **({"from_pos": list(start)} if visible_from else {}),
                       **({"pos": list(center)} if visible_to else {}),
                       summary=f"{self.name(actor)}移动了月华之光。")
        self.resume(self.moonbeam_pulse(beam_id, self.spell_area_targets(swept)))

    def moonbeam_pulse(self, beam_id, targets, *, after=None):
        beam = self.effects.get(beam_id)
        if beam is None:
            return after
        turn_id = self.state["turn_id"]
        targets = [target for target in targets if beam["hit_turns"].get(target) != turn_id
                   and "dead" not in self.conditions(target)]
        if not targets:
            return after
        owner = beam["owner"]
        beam["hit_turns"].update(dict.fromkeys(targets, turn_id))
        transformed = {target for target in targets if self.actors[target].get("wild_shape_form")}
        number = (self.state.get("private_area_seq", 0) - 1 if self.private_dice is not None
                  and (not self.visible(owner) or not any(self.visible(target) for target in targets))
                  else self.state["event_seq"] + 1)
        pulse = f"pulse:{number}"
        details = {"cast_id": beam["cast_id"], "spell_id": "moonbeam"}
        if self.settled_events is None:
            self.settled_events = []
        with self.area_events():
            damage_dice = f"{beam.get('cast_level', 2)}d10"
            damaged, failed = self.druid_area_damage(owner, targets, "moonbeam", damage_dice, "radiant",
                                                    beam, details, pulse_id=pulse)
            for target in failed:
                if target not in transformed:
                    continue
                if form_id := effect_key(self.state, target, "wild_shape", owner=True):
                    self.remove_effect(form_id, "moonbeam")
                row = self.actors[target]
                if (beam_id in self.effects and row.get("pos") is not None
                        and position(row["pos"]) in self.grid.circle_cells(beam["pos"], 5)
                        and target not in beam["shape_locked"]):
                    beam["shape_locked"].append(target)
                self.event("moonbeam_reverted", owner, target, **details, pulse_id=pulse,
                           summary=f"{self.name(target)}在月华中恢复了真身。")
        return {"kind": "rebuke_queue", "source": owner, "targets": damaged, "after": after, "area_rebuke": True}

    def guardian_speeds(self):
        return {actor: movement_allowance(self.state, actor) for actor in self.actors}

    def adjust_movement_budget(self, previous):
        for actor, before in previous.items():
            row = self.actors[actor]
            difference = movement_allowance(self.state, actor) - before
            row["resources"]["movement_ft"] += difference * (1 + row.get("m24_dashes", 0))

    def refresh_guardians(self, *, initial=False):
        auras = [(key, effect) for key, effect in self.effects.items() if effect["kind"] == "spirit_guardians"]
        if not auras:
            return []
        speeds = self.guardian_speeds()
        entered = []
        for key, effect in auras:
            cells = set(spirit_guardians_cells(self.state, self.grid, effect))
            covered = {actor for actor in self.spell_area_targets(cells) if actor not in effect["excluded_actor_ids"]}
            entered.append((key, sorted(covered - set(effect["covered"]))))
            effect["covered"] = sorted(covered)
        self.adjust_movement_budget(speeds)
        return [] if initial else entered

    def cast_spirit_guardians(self, actor, spell, slot, args):
        self.keys(args, "spell_id", "slot_level", "excluded_actor_ids")
        default = [actor]
        if actor == self.state.get("player_id") and encounter.companion(self.state) is not None:
            default.append("ally")
        excluded = args.get("excluded_actor_ids", default)
        require(isinstance(excluded, list) and all(isinstance(target, str) and target in default for target in excluded)
                and len(excluded) == len(set(excluded)), "invalid_spirit_guardians_exclusions")
        cast = self.spend_spell(actor, "spirit_guardians", spell, slot)
        _, bonus = self.spellcasting(actor)
        alignment = self.actors[actor].get("alignment", "neutral")
        damage_type = "necrotic" if alignment == "evil" or alignment.endswith("_evil") else "radiant"
        self.add_effect("spirit_guardians", actor, [actor], concentration=True, duration_sec=spell.duration_sec,
                        excluded_actor_ids=sorted({actor, *excluded}), covered=[], hit_turns={},
                        dc=8 + bonus, damage_type=damage_type, **cast)
        self.refresh_guardians(initial=True)
        self.event("spirit_guardians_started", actor, spell_id="spirit_guardians", damage_type=damage_type,
                   duration_sec=spell.duration_sec, **cast, summary=f"{self.name(actor)}召出了灵体守卫。")

    def moving_area_entries(self, entries, after, *, end=False):
        after = self.moonbeam_entries(entries, after, end=end)
        if not m24_enabled(self.state):
            return after
        arrivals = self.refresh_guardians()
        if end:
            arrivals = [(key, [actor for actor in entries if actor in effect["covered"]])
                        for key, effect in self.effects.items() if effect["kind"] == "spirit_guardians"]
        turn = self.state["turn_id"]
        arrivals = [(key, [target for target in targets if self.effects[key]["hit_turns"].get(target) != turn])
                    for key, targets in arrivals]
        if not any(targets for _, targets in arrivals):
            return after
        viewer = self.state.get("player_id")
        known = sorted(actor for actor in self.actors if actor_visible(self.state, self.grid, viewer, actor))
        for key, targets in reversed(arrivals):
            if targets:
                after = {"kind": "spirit_guardians_pulse", "effect_id": key, "targets": targets,
                         "visible_actors": known, "turn_id": turn, "after": after}
        return after

    def spirit_guardians_pulse(self, frame):
        key, turn = frame["effect_id"], frame["turn_id"]
        effect = self.effects.get(key)
        if effect is None or turn != self.state["turn_id"]:
            return frame["after"]
        targets = [target for target in frame["targets"]
                   if effect["hit_turns"].get(target) != turn and "dead" not in self.conditions(target)]
        if not targets:
            return frame["after"]
        effect["hit_turns"].update(dict.fromkeys(targets, turn))
        actor = effect["owner"]
        known = set(frame["visible_actors"])
        public_targets = set(targets) & known if actor in known else set()
        dice = f"{effect.get('cast_level', 3)}d8"
        details = {"spell_id": "spirit_guardians", "spirit_guardians": True, "cast_id": effect["cast_id"]}
        damaged = []
        self.settled_events = self.settled_events or []
        with self.area_events(visible_actors=known):
            roll = self.roller(actor, private=not public_targets).dice(dice)
            pulse_seq = self.state["event_seq"] + 1 if public_targets else self.state.get("private_area_seq", 0) - 1
            details["pulse_id"] = f"pulse:{pulse_seq}"
            self.event("spirit_guardians_damage", actor, public=bool(public_targets), rolls=[roll],
                       **details)
            saves = [(target, self.saving_throw(target, "wis", effect["dc"], kind="spirit_guardians_save",
                                               source=actor, public=target in public_targets, **details))
                     for target in targets]
            for target, saved in saves:
                if self.damage(actor, target, roll.total // 2 if saved else roll.total, effect["damage_type"],
                               anonymous_source=target not in public_targets, visible_hostility_only=True,
                               half=saved, **details) and target in public_targets:
                    damaged.append(target)
        return {"kind": "rebuke_queue", "source": actor, "targets": damaged, "area_rebuke": True,
                "visible_actors": sorted(known), "after": frame["after"]}

    def moonbeam_entries(self, entries, after, *, end=False):
        pulses = []
        for key, beam in self.effects.items():
            if beam["kind"] != "moonbeam":
                continue
            cells = self.grid.circle_cells(beam["pos"], 5)
            for target, before in entries.items():
                dest = self.actors[target].get("pos")
                if dest is not None and position(dest) in cells and (end or before not in cells):
                    pulses.append([key, target])
        return {"kind": "moonbeam_entries", "pulses": pulses, "after": after} if pulses else after

    def next_moonbeam_entry(self, frame):
        if not frame["pulses"]:
            return frame["after"]
        (key, target), *remaining = frame["pulses"]
        return self.moonbeam_pulse(key, [target], after={**frame, "pulses": remaining})

    def end_turn_moonbeam(self, actor, *, dying):
        after = {"kind": "moonbeam_turn_end", "actor": actor, "dying": dying}
        current = self.moving_area_entries({actor: None}, after, end=True)
        if current is after:
            return False
        self.resume(current)
        return True

    def cast_bard_area(self, actor, spell_id, spell, slot, point, options):
        footprint = bard_area(self.grid, self.actors[actor].get("pos"), point, spell_id, spell.range_ft)
        targets = self.spell_area_targets(footprint)
        cast = self.spend_spell(actor, spell_id, spell, slot,
                               **self.bind_heightened(actor, options, targets, area=True), pos=list(point))
        context = self.spell_save_context(actor, spell_id, 8 + self.spellcasting(actor)[1], cast)
        known = {target for target in targets if self.visible(target)}
        with self.area_events():
            if spell_id == "faerie_fire":
                self.cast_faerie_fire(actor, spell, footprint, targets, known, context)
            else:
                self.cast_shatter(actor, slot, footprint, targets, known, context)

    def cast_faerie_fire(self, actor, spell, footprint, targets, known, context):
        # The caster sustains the spell even if nobody is outlined. Their
        # concentration HUD must not disclose the result of an unseen save.
        effect_id = self.add_effect("faerie_fire", actor, [], concentration=True,
                                    duration_sec=spell.duration_sec, light_radius_ft=10,
                                    cast_id=context["cast_id"])
        failed = []
        for target in targets:
            cover = footprint[position(self.actors[target]["pos"])]
            if not self.spell_save(target, "dex", context, kind="faerie_fire_save", source=actor,
                                   spell_id="faerie_fire", extra=cover, cover_bonus=cover):
                failed.append(target)
        self.effects[effect_id]["targets"] = failed
        self.refresh_hidden()
        revealed = [target for target in failed if target not in known and self.visible(target)]
        self.mark_hostility(actor, sorted(known.union(revealed)))
        for target in revealed:
            self.event("faerie_fire_revealed", actor, target, spell_id="faerie_fire",
                       cast_id=context["cast_id"], light_radius_ft=10, summary=f"{self.name(target)}被妖火照亮现形。")

    def cast_shatter(self, actor, slot, footprint, targets, known, context):
        spell_id = "shatter"
        public_cast = {key: context[key] for key in ("cast_id", "metamagic") if key in context}
        objects = [
            (key, obj, not obj.get("hidden") and self.cell_known_to_player(obj["pos"]))
            for key, obj in sorted(self.state["objects"].items())
            if type(obj.get("hp")) is int and obj["hp"] > 0 and not obj.get("spent") and not obj.get("magical")
            and not obj.get("worn_by") and not obj.get("carried_by") and obj.get("holder") in (None, obj.get("zone"))
            and obj.get("pos") is not None and position(obj["pos"]) in footprint
            and not silenced_at(self.state, obj["pos"])
        ]
        self.mark_hostility(actor, sorted(known))
        roll = self.roller(actor, private=not known).dice("3d8", extra_dice=slot - 2)
        self.event("shatter_damage", actor, public=bool(known) or any(visible for _, _, visible in objects),
                   rolls=[roll], spell_id=spell_id, **public_cast)
        saves = {}
        for target in targets:
            construct = self.actors[target].get("creature_type") == "construct"
            saves[target] = self.spell_save(target, "con", context, kind="shatter_save", source=actor,
                                            spell_id=spell_id, disadvantage=construct, construct_disadvantage=construct)
        damaged = []
        for target, saved in saves.items():
            if self.damage(actor, target, roll.total // 2 if saved else roll.total, "thunder", half=saved,
                           spell_id=spell_id, visible_hostility_only=True, **public_cast):
                damaged.append(target)
        for key, obj, visible in objects:
            amount = min(obj["hp"], roll.total)
            obj["hp"] -= amount
            if obj["hp"] == 0:
                obj.update(spent=True, destroyed=True)
            if visible:
                self.event("shatter_object_damaged", actor, key, amount=amount, spell_id=spell_id,
                           destroyed=obj["hp"] == 0, **public_cast,
                           summary=f"{obj.get('name', key)}受到 {amount} 点雷鸣伤害。")
        self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged})

    def vicious_mockery(self, actor, target, cast, *, after=None):
        spell_id = "vicious_mockery"
        context = self.spell_save_context(actor, spell_id, 8 + self.spellcasting(actor)[1], cast)
        if self.spell_save(target, "wis", context, kind="vicious_mockery_save", source=actor, spell_id=spell_id):
            return after
        roll = self.dice.dice("1d6", extra_dice=self.cantrip_extra(actor))
        hit = self.damage(actor, target, roll.total, "psychic", rolls=[roll], spell_id=spell_id, **cast)
        if encounter.in_play(self.actors[target]):
            if old := effect_key(self.state, target, spell_id):
                self.remove_effect(old, "replaced")
            self.add_effect(spell_id, actor, [target], event_target=target, turn_boundary=[target, "start"],
                            exploration_expiry_turn=self.state["turn_id"] + 2, **cast)
            self.event("vicious_mockery_applied", actor, target, spell_id=spell_id, **cast,
                       summary=f"{self.name(target)}的下一次攻击检定具有劣势。")
        return self.offer_rebuke(actor, target, after) if hit else after

    def cast_longstrider(self, actor, spell, slot, targets, options):
        for target in targets:
            if encounter.companion(self.state) is not None:
                reason = support_target_refusal(self.state, self.grid, actor, target, "longstrider", spell)
                require(reason is None, reason)
            else:
                self.touch_target(actor, target, visible=False)
        cast = self.spend_spell(actor, "longstrider", spell, slot, **options)
        for target in targets:
            before_speed = movement_allowance(self.state, target)
            effect = longstrider_effect(self.state, target)
            if effect is None:
                self.add_effect("longstrider", actor, [target], duration_sec=spell.duration_sec,
                                event_target=target, speed_bonus_ft=10)
            else:
                effect.update(owner=actor, expires_at_sec=self.state["clock_sec"] + spell.duration_sec)
                if m23_enabled(self.state):
                    effect["cast_level"] = slot
            self.actors[target]["resources"]["movement_ft"] += movement_allowance(self.state, target) - before_speed
            self.event("longstrider_applied", actor, target, speed_bonus_ft=10, duration_sec=spell.duration_sec,
                       **(cast if encounter.companion(self.state) is not None else {}),
                       summary=f"{self.name(target)}受到大步奔行加持，移速提高 10 英尺。")

    def cast_spell(self, actor, args):
        self.keys(args, "spell_id", "slot_level", "target", "targets", "pos", "surface", "condition", "free",
                  "ability", "repel", "repel_ft", "direction", "metamagic", "heightened_target", "weapon_id",
                  "effect_id", "beams", "excluded_actor_ids")
        if self.combat():
            self.active(actor)
        spell_id = args.get("spell_id")
        require("effect_id" not in args or spell_id == "dispel_magic", "unexpected_arguments")
        require("excluded_actor_ids" not in args or spell_id == "spirit_guardians", "unexpected_arguments")
        require("beams" not in args or spell_id == "eldritch_blast", "unexpected_arguments")
        require("surface" not in args or spell_id == "fire_bolt" and "pos" in args, "unexpected_arguments")
        require("condition" not in args or spell_id == "lesser_restoration", "unexpected_arguments")
        require("ability" not in args or spell_id == "hex", "unexpected_arguments")
        require("direction" not in args or spell_id in ("burning_hands", "thunderwave", "lightning_bolt"), "unexpected_arguments")
        require("weapon_id" not in args or spell_id == "shillelagh", "unexpected_arguments")
        require(not args.keys() & {"repel", "repel_ft"} or spell_id == "eldritch_blast", "unexpected_arguments")
        free = args.get("free", False)
        require("free" not in args or spell_id == "hunters_mark" and type(free) is bool and "slot_level" not in args,
                "invalid_free_spell")
        spell = self.rules.spells.get(spell_id)
        require(spell is not None and spell.executable, "spell_not_executable")
        require(spell.cost != "reaction", "reaction_trigger_required")
        require(spell_id != "divine_smite", "divine_smite_trigger_required")
        require(not (m25_enabled(self.state) and spell.concentration and self_haste(self.state, actor)),
                "haste_concentration_conflict")
        pact_level = pact_slot_level(self.actors[actor]) if spell.level else None
        slot = args.get("slot_level", pact_level or spell.level)
        require(type(slot) is int and (spell.level <= slot <= 9 if spell.level else slot == 0)
                and (pact_level is None or pact_level == slot)
                and (spell_id not in ("burning_hands", "fog_cloud", "thunderwave") or slot in (1, 2)
                     or tier_two(self.state, actor) and slot == 3)
                and (spell_id != "moonbeam" or slot == 2 or tier_two(self.state, actor) and slot == 3), "invalid_slot_level")
        options = self.metamagic_options(actor, spell_id, spell, args)
        require(not spell.level or self.actors[actor].get("quickened_turn") != self.state["turn_id"],
                "quickened_turn_conflict")
        require(spell_available(self.state, actor, spell_id, spell, slot, free=free, metamagic=options.get("metamagic")),
                "spell_unavailable")
        if spell_id == "lightning_bolt":
            self.keys(args, "spell_id", "slot_level", "direction", "metamagic", "heightened_target")
            self.cast_lightning_bolt(actor, spell, slot, args.get("direction"), options)
            return
        if spell_id in _M26_AREAS:
            self.keys(args, "spell_id", "slot_level", "pos")
            self.cast_m26_area(actor, spell_id, spell, slot, position(args.get("pos")))
            return
        if spell_id == "aid":
            self.keys(args, "spell_id", "slot_level", "targets")
            self.cast_aid(actor, spell, slot, args.get("targets"))
            return
        if spell_id == "hypnotic_pattern":
            self.keys(args, "spell_id", "slot_level", "pos", "metamagic")
            self.cast_hypnotic_pattern(actor, spell, slot, position(args.get("pos")), options)
            return
        if spell_id == "haste":
            self.keys(args, "spell_id", "slot_level", "target", "metamagic")
            self.cast_haste(actor, spell, slot, args.get("target"), options)
            return
        if spell_id == "revivify":
            self.keys(args, "spell_id", "slot_level", "target")
            self.cast_revivify(actor, spell, slot, args.get("target"))
            return
        if spell_id == "spirit_guardians":
            self.cast_spirit_guardians(actor, spell, slot, args)
            return
        if spell_id == "shillelagh":
            require(not args.keys() & {"target", "targets", "pos"} and args.get("weapon_id") == "quarterstaff",
                    "invalid_shillelagh_weapon")
            require(shillelagh_available(self.state, actor, spell), "invalid_shillelagh_weapon")
            cast = self.spend_spell(actor, spell_id, spell, 0, **options)
            if old := effect_key(self.state, actor, spell_id, owner=True):
                self.remove_effect(old, "replaced")
            self.add_effect(spell_id, actor, [actor], duration_sec=spell.duration_sec, weapon_id="quarterstaff")
            self.event("shillelagh_applied", actor, spell_id=spell_id, weapon_id="quarterstaff",
                       duration_sec=spell.duration_sec, **cast, summary=f"{self.name(actor)}强化了手中的木棍。")
            return
        if spell_id in _DRUID_ATTACK_SPELLS:
            require(not args.keys() & {"pos", "targets"}, "invalid_targets")
            target = args.get("target")
            require(target != actor, "invalid_target")
            self.check_target(actor, target, spell)
            profile = self.druid_spell_attack_profile(actor, spell_id, spell)
            self.attack_geometry(actor, target, profile)
            cast = self.spend_spell(actor, spell_id, spell, 0, **options)
            self.mark_hostility(actor, [target])
            self.start_attack(actor, target, {**profile, **cast})
            return
        if spell_id == "thunderwave":
            require(not args.keys() & {"target", "targets", "pos"}, "invalid_targets")
            self.cast_thunderwave(actor, spell, slot, args.get("direction"), options)
            return
        if spell_id == "moonbeam":
            require(not args.keys() & {"target", "targets"}, "invalid_targets")
            self.cast_moonbeam(actor, spell, position(args.get("pos")), slot, options)
            return
        if spell_id == "burning_hands":
            require(not args.keys() & {"target", "targets", "pos"}, "invalid_targets")
            self.cast_burning_hands(actor, spell, slot, args.get("direction"), options)
            return
        if spell_id in ("faerie_fire", "shatter"):
            require("pos" in args and not args.keys() & {"target", "targets"}, "invalid_targets")
            self.cast_bard_area(actor, spell_id, spell, slot, position(args["pos"]), options)
            return
        if spell_id == "vicious_mockery":
            require(not args.keys() & {"pos", "targets"}, "invalid_targets")
            target = args.get("target")
            reason = vicious_mockery_target_refusal(self.state, self.grid, actor, target, spell)
            require(reason is None, reason)
            require(not charmed_by(self.state, actor, target), "charmed_by_target")
            cast = self.spend_spell(actor, spell_id, spell, slot, **options)
            self.mark_hostility(actor, [target])
            self.resume(self.vicious_mockery(actor, target, cast))
            return
        if spell_id == "hunters_mark":
            require("targets" not in args and "pos" not in args, "invalid_targets")
            self.cast_hunters_mark(actor, spell, slot, args.get("target"), free)
            return
        if spell_id == "hex":
            require("targets" not in args and "pos" not in args, "invalid_targets")
            self.cast_hex(actor, spell, slot, args.get("target"), args.get("ability", "str"))
            return
        if spell_id == "eldritch_blast":
            require("targets" not in args and "pos" not in args, "invalid_targets")
            self.cast_eldritch_blast(actor, spell, args, options)
            return
        if spell_id == "shield_of_faith":
            require("targets" not in args and "pos" not in args, "invalid_targets")
            target = args.get("target")
            if encounter.companion(self.state) is not None:
                reason = support_target_refusal(self.state, self.grid, actor, target, spell_id, spell)
                require(reason is None, reason)
            else:
                self.check_target(actor, target, spell)
            cast = self.spend_spell(actor, spell_id, spell, slot)
            self.add_effect(spell_id, actor, [target], concentration=True, duration_sec=spell.duration_sec,
                            event_target=target)
            self.event(spell_id, actor, target, ac_bonus=2, duration_sec=spell.duration_sec, **cast,
                       summary=f"{self.name(target)}受到虔诚护盾保护，护甲等级提高 2。")
            return
        if spell_id == "lesser_restoration":
            require("targets" not in args and "pos" not in args, "invalid_targets")
            target = args.get("target")
            if encounter.companion(self.state) is not None:
                reason = support_target_refusal(self.state, self.grid, actor, target, spell_id, spell)
                require(reason is None, reason)
            else:
                self.touch_target(actor, target)
            conditions = restorable_conditions(self.state, target)
            condition = args.get("condition")
            if "condition" not in args and len(conditions) == 1:
                condition = next(iter(conditions))
            require(isinstance(condition, str) and condition in conditions, "invalid_restoration_condition")
            cast = self.spend_spell(actor, spell_id, spell, slot)
            self.event(spell_id, actor, target, condition=condition, **cast,
                       summary=f"{self.name(actor)}以次级复原术净化了{self.name(target)}。")
            self.remove_condition(actor, target, condition, spell_id, **cast)
            return
        modifier, spell_attack = self.spellcasting(actor)
        dc = 8 + spell_attack
        if spell_id == "dispel_magic":
            self.cast_dispel_magic(actor, spell, slot, args, options)
            return
        if spell_id == "spiritual_weapon":
            self.cast_spiritual_weapon(actor, spell, slot, args)
            return
        if spell_id == "grease":
            require("target" not in args and "targets" not in args, "invalid_targets")
            self.cast_grease(actor, spell, slot, position(args.get("pos")), dc, options)
            return
        if spell_id == "web":
            require("target" not in args and "targets" not in args, "invalid_targets")
            self.cast_web(actor, spell, slot, position(args.get("pos")), dc, options)
            return
        if spell_id == "entangle":
            require("target" not in args and "targets" not in args, "invalid_targets")
            self.cast_entangle(actor, spell, slot, position(args.get("pos")), dc, options)
            return
        if spell_id == "fog_cloud":
            require("target" not in args and "targets" not in args, "invalid_targets")
            self.cast_fog_cloud(actor, spell, slot, position(args.get("pos")), options)
            return
        if spell_id == "fire_bolt" and "pos" in args:
            self.fire_bolt_surface(actor, spell, slot, spell_attack, args, options)
            return
        if spell_id == "misty_step":
            require("target" not in args and "targets" not in args, "invalid_targets")
            origin = self.actors[actor]["pos"]
            dest = position(args.get("pos"))
            require(dest not in self.occupied(actor) and dest not in self.grid.movement_blocked
                    and distance_ft(origin, dest) <= spell.range_ft
                    and visible_cell(self.state, self.grid, actor, dest), "invalid_destination")
            self.spend_spell(actor, spell_id, spell, slot)
            candidates = self.ready_before_movement(actor)
            self.place_actor(actor, dest)
            self.actors[actor]["moved_turn"] = self.state["turn_id"]
            self.refresh_grapples()
            self.event("teleported", actor, from_pos=origin, to_pos=list(dest),
                       summary=f"{self.name(actor)}传送到 {dest}。")
            self.expire_hand()
            self.refresh_web_targets()
            self.enter_ground(actor, position(origin), trigger_trap=False, teleport=True)
            self.illusion_on_move(actor)
            arrival = {"kind": "move_arrival", "actor": actor, "halt": False, "after": None}
            follow = {"kind": "ready_reactions", "candidates": candidates, "after": arrival}
            self.resume(self.arrival_entries(actor, {actor: position(origin)}, follow))
            return
        if spell_id == "fireball":
            require("target" not in args and "targets" not in args, "invalid_targets")
            point = position(args.get("pos"))
            if tier_two(self.state, actor):
                self.cast_tier_two_fireball(actor, spell, slot, point, dc, options)
                return
            origin = self.actors[actor]["pos"]
            require(distance_ft(origin, point) <= spell.range_ft, "out_of_range")
            require(self.grid.has_clear_path(origin, point), "total_cover")
            targets = [target for target, row in self.actors.items()
                       if (row.get("pos") is not None and "dead" not in self.conditions(target)
                           and distance_ft(point, row["pos"]) <= 20 and self.grid.has_clear_path(point, row["pos"]))]
            cast = self.spend_spell(actor, spell_id, spell, slot, **self.bind_heightened(actor, options, targets, area=True))
            context = self.spell_save_context(actor, spell_id, dc, cast)
            roll = (self.roller(actor, private=not any(self.visible(target) for target in targets))
                    if self.grid.lighting_enabled else self.dice).dice("8d6", extra_dice=slot - 3)
            damaged = []
            for target in targets:
                self.mark_hostility(actor, [target])
                cover = self.grid.cover_bonus(point, self.actors[target]["pos"])
                saved = self.spell_save(target, "dex", context, extra=cover, cover_bonus=cover)
                if self.damage(actor, target, roll.total // 2 if saved else roll.total, "fire", rolls=[roll]):
                    damaged.append(target)
            for patch in self.effects.values():
                if (patch["kind"] == "oil" and distance_ft(point, patch["pos"]) <= 20
                        and self.grid.has_clear_path(point, patch["pos"])):
                    self.ignite_oil(actor, patch)
            self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged})
            return

        require("pos" not in args and not {"target", "targets"} <= args.keys(), "invalid_targets")
        if encounter.companion(self.state) is not None and spell_id in _SUPPORT_SPELLS:
            require("target" in args or spell_id == "longstrider" and slot >= 2
                    and isinstance(args.get("targets"), list) and len(args["targets"]) == 2, "invalid_targets")
        targets = args.get("targets", [args.get("target")])
        if spell_id == "scorching_ray":
            self.cast_scorching_ray(actor, spell, slot, spell_attack, targets, options)
            return
        count = {"bless": slot + 2, "hold_person": slot - 1, "magic_missile": slot + 2, "longstrider": slot}.get(spell_id, 1)
        require(isinstance(targets, list) and 1 <= len(targets) <= count
                and all(isinstance(target, str) for target in targets), "invalid_targets")
        require(spell_id == "magic_missile" or len(set(targets)) == len(targets), "duplicate_target")
        if spell_id == "longstrider":
            self.cast_longstrider(actor, spell, slot, targets, options)
            return
        if spell_id == "magic_missile":
            require(len(targets) in (1, count), "assign_all_darts")
        for target in targets:
            if spell_id in _SUPPORT_SPELLS and encounter.companion(self.state) is not None:
                reason = support_target_refusal(self.state, self.grid, actor, target, spell_id, spell)
                require(reason is None, reason)
            else:
                self.check_target(actor, target, spell, visible=spell_id != "fire_bolt" or bool(self.grid.fog_cloud_cells) or self.grid.lighting_enabled)
            if spell_id == "hold_person":
                require(self.actors[target].get("creature_type") == "humanoid", "nonhumanoid_target")
        if spell_id in ("fire_bolt", "guiding_bolt"):
            profile = self.fire_bolt_profile(actor, spell) if spell_id == "fire_bolt" else {
                "range_ft": spell.range_ft, "attack_bonus": spell_attack, "damage": "4d6", "damage_type": "radiant",
                "extra_dice": slot - 1, "spell_id": spell_id,
                **({"cast_level": slot} if m23_enabled(self.state) else {}),
            }
            self.attack_geometry(actor, targets[0], profile)
        options = self.bind_heightened(actor, options, targets)
        if spell_id == "hold_person" and self.declare_counterable_spell(
            actor, spell_id, spell, slot, {"targets": targets, "dc": dc}, options,
        ):
            return
        cast = self.spend_spell(actor, spell_id, spell, slot, **options)
        if spell_id in ("fire_bolt", "guiding_bolt", "sacred_flame", "hold_person", "magic_missile"):
            self.mark_hostility(actor, targets)
        target = targets[0]

        if spell_id in ("fire_bolt", "guiding_bolt"):
            self.start_attack(actor, target, {**profile, **cast})
        elif spell_id == "sacred_flame":
            self.resume(self.sacred_flame(actor, target, cast=cast))
        elif spell_id in ("healing_word", "cure_wounds"):
            roll = self.roller(actor, target).dice("2d4" if spell_id == "healing_word" else "2d8", extra_dice=2 * (slot - 1))
            details = ({"spell_id": spell_id, **cast}
                       if cast and (spell_id == "healing_word" or encounter.companion(self.state) is not None)
                       else {})
            self.heal(actor, target, roll.total + modifier, [roll], **details)
        elif spell_id == "bless":
            self.add_effect(spell_id, actor, targets, concentration=True, duration_sec=spell.duration_sec)
            for person in targets:
                self.event("bless_applied", actor, person, summary=f"{self.name(person)}获得了祝福。")
        elif spell_id == "hold_person":
            self.apply_hold_person(actor, spell, targets, dc, cast)
        elif spell_id == "magic_missile":
            if len(targets) == 1:
                targets *= count
            self.resume({"kind": "missiles", "actor": actor, "targets": targets, "offered": [], **cast})

    def apply_hold_person(self, actor, spell, targets, dc, cast):
        context = self.spell_save_context(actor, "hold_person", dc, cast)
        details = {"spell_id": "hold_person"} if self.grid.lighting_enabled else {}
        failed = [target for target in targets if not self.spell_save(target, "wis", context, **details)]
        if failed:
            context.pop("owner")
            self.add_effect("hold_person", actor, failed, concentration=True, duration_sec=spell.duration_sec,
                            condition="paralyzed", **context)
            for person in failed:
                self.end_incapacitated_effects(person)

    def sacred_flame(self, actor, target, *, ready_attack=False, after=None, cast=None):
        _, attack_bonus = self.spellcasting(actor)
        context = {"ready_attack": True} if ready_attack else {}
        effect = self.spell_save_context(actor, "sacred_flame", 8 + attack_bonus, cast or {})
        if not self.spell_save(target, "dex", effect, **context):
            roller = self.roller(actor, target) if self.grid.lighting_enabled else self.dice
            roll = roller.dice("1d8", extra_dice=self.cantrip_extra(actor))
            if self.damage(actor, target, roll.total, "radiant", rolls=[roll]):
                return self.offer_rebuke(actor, target, after)
        return after

    def fire_bolt_profile(self, actor, spell):
        _, bonus = self.spellcasting(actor)
        return {"range_ft": spell.range_ft, "attack_bonus": bonus, "damage": "1d10",
                "damage_type": "fire", "extra_dice": self.cantrip_extra(actor), "spell_id": "fire_bolt"}

    def eldritch_blast_profile(self, actor, spell):
        _, bonus = self.spellcasting(actor)
        modifier = self.modifier(actor, "cha") if "agonizing_blast" in self.actors[actor].get("traits", ()) else 0
        return {"range_ft": spell.range_ft, "attack_bonus": bonus, "damage": "1d10", "damage_modifier": modifier,
                "damage_type": "force", "spell_id": "eldritch_blast"}

    def cast_eldritch_blast(self, actor, spell, args, options):
        if tier_two(self.state, actor) or "beams" in args:
            self.cast_eldritch_beams(actor, spell, args, options)
            return
        target, repel = args.get("target"), args.get("repel", False)
        feet = args.get("repel_ft", 10)
        require(type(repel) is bool and (repel or "repel_ft" not in args) and type(feet) is int and feet in (5, 10),
                "invalid_repel")
        require(not repel or "repelling_blast" in self.actors[actor].get("traits", ()), "repelling_blast_unavailable")
        require(isinstance(target, str) and target != actor and target in self.actors
                and encounter.in_play(self.actors[target]), "invalid_target")
        self.check_target(actor, target, spell)
        profile = self.eldritch_blast_profile(actor, spell)
        self.attack_geometry(actor, target, profile)
        if repel:
            profile["repel_ft"] = feet
        cast = self.spend_spell(actor, "eldritch_blast", spell, 0, **options)
        self.mark_hostility(actor, [target])
        self.start_attack(actor, target, {**profile, **cast})

    def cast_eldritch_beams(self, actor, spell, args, options):
        count = 2 if tier_two(self.state, actor) else 1
        if "beams" in args:
            require(not args.keys() & {"target", "targets", "repel", "repel_ft"}, "invalid_targets")
            raw = args["beams"]
        else:
            require("targets" not in args, "invalid_targets")
            feet = args.get("repel_ft", 10 if args.get("repel") else 0)
            require(type(args.get("repel", True)) is bool and (args.get("repel", True) or feet == 0), "invalid_repel")
            raw = [{"target": args.get("target"), "repel_ft": feet}] * count
        require(isinstance(raw, list) and len(raw) == count, "assign_all_beams")
        beams = []
        profile = self.eldritch_blast_profile(actor, spell)
        for beam in raw:
            require(isinstance(beam, dict) and beam.keys() <= {"target", "repel_ft"}, "invalid_targets")
            target, feet = beam.get("target"), beam.get("repel_ft", 0)
            require(isinstance(target, str) and target != actor and target in self.actors
                    and encounter.in_play(self.actors[target]), "invalid_target")
            require(type(feet) is int and feet in (0, 5, 10), "invalid_repel")
            require(not feet or "repelling_blast" in self.actors[actor].get("traits", ())
                    and size_rank(self.actors[target]) <= _SIZE_RANK["large"], "repelling_blast_unavailable")
            self.check_target(actor, target, spell)
            self.attack_geometry(actor, target, profile)
            beams.append((target, feet))
        cast = self.spend_spell(actor, "eldritch_blast", spell, 0, **options)
        self.mark_hostility(actor, [target for target, _ in beams])
        self.resume(self.eldritch_beam_frame(actor, {**profile, **cast}, beams))

    def eldritch_beam_frame(self, actor, profile, beams, after=None):
        self.settled_events = self.settled_events or []
        return {"kind": "eldritch_beams", "actor": actor, "profile": profile, "beams": beams,
                "index": 0, "after": after, "carry_hit_facts": True}

    def next_eldritch_beam(self, frame):
        actor, profile = frame["actor"], frame["profile"]
        if self.conditions(actor) & _NO_ACTION:
            return frame["after"]
        for index in range(frame["index"], len(frame["beams"])):
            target, feet = frame["beams"][index]
            if not encounter.in_play(self.actors[target]):
                continue
            try:
                self.check_target(actor, target, self.rules.spells["eldritch_blast"])
                self.attack_geometry(actor, target, profile)
            except IllegalCommand:
                continue
            ray = {**profile, "beam_index": index + 1, "beam_count": len(frame["beams"])}
            if feet:
                ray["repel_ft"] = feet
            return self.attack_frame(actor, target, ray, after={**frame, "index": index + 1})
        return frame["after"]

    def cast_hypnotic_pattern(self, actor, spell, slot, point, options):
        require(hypnotic_pattern_anchor_ok(self.state, self.grid, actor, point), "invalid_hypnotic_pattern_anchor")
        declared_view = {person for person in self.actors if self.visible(person)}
        cast = self.spend_spell(actor, "hypnotic_pattern", spell, slot, pos=list(point), **options)
        cast_view = {person for person in declared_view if self.visible(person)}
        cells = self.grid.square_cover(point, 30)
        targets = []
        for target in self.spell_area_targets(cells):
            row = self.actors[target]
            if "charmed" in row.get("condition_immunities", ()):
                continue
            true_sight = row.get("truesight_ft", 0)
            if "blinded" not in self.conditions(target) and true_sight and any(
                distance_ft(row["pos"], cell) <= true_sight and
                self.grid.can_see(row["pos"], cell, darkvision_ft=true_sight) for cell in cells
            ):
                continue
            if any(visible_cell(self.state, self.grid, target, cell) or
                   blindsight_reaches(self.state, self.grid, target, row["pos"], cell) for cell in cells):
                targets.append(target)
        context = self.spell_save_context(actor, "hypnotic_pattern", 8 + self.spellcasting(actor)[1], cast)
        self.mark_hostility(actor, sorted(cast_view.intersection(targets)))
        with self.area_events(visible_actors=cast_view):
            # Keep the concentration handle independent of affected creature count.
            parent = self.add_effect("hypnotic_pattern", actor, [], concentration=True,
                                     duration_sec=spell.duration_sec)
            failed = [person for person in targets if not self.spell_save(
                person, "wis", context, source=actor, kind="hypnotic_pattern_save",
                public=person in cast_view, hypnotic_pattern=True, spell_id="hypnotic_pattern",
            )]
            for person in failed:
                self.add_effect("hypnotic_pattern", actor, [person], pattern_parent=parent,
                                conditions=["charmed", "incapacitated"], event_target=person,
                                public=person in cast_view, cast_level=slot)
            # Everyone failed simultaneously. Resolve the caster last, since
            # dropping this concentration removes every target's incapacity.
            for person in sorted(failed, key=lambda target: target == actor):
                self.end_incapacitated_effects(person)

    def end_hypnotic_pattern(self, target, reason, *, public=True):
        for key, effect in list(self.effects.items()):
            if effect["kind"] == "hypnotic_pattern" and target in effect["targets"]:
                self.remove_effect(key, reason, public=public and self.visible(target))

    def shake_awake(self, actor, args):
        self.keys(args, "target")
        target = args.get("target")
        reason = shake_awake_refusal(self.state, self.grid, actor, target)
        require(reason is None, reason)
        shown = self.visible(actor) and self.visible(target)
        with self.area_events():
            self.spend(actor, "action", magic=True, public=shown)
            self.end_hypnotic_pattern(target, "shaken_awake", public=shown)
            self.event("shake_awake", actor, target, public=shown, hypnotic_pattern=True,
                       summary=f"{self.name(actor)}摇醒了{self.name(target)}。")

    def cast_haste(self, actor, spell, slot, target, options):
        reason = haste_target_refusal(self.state, self.grid, actor, target)
        require(reason is None, reason)
        cast = self.spend_spell(actor, "haste", spell, slot, **options)
        before = movement_allowance(self.state, target)
        self.add_effect("haste", actor, [target], concentration=True, duration_sec=spell.duration_sec,
                        event_target=target)
        self.adjust_movement_budget({target: before})
        self.event("haste", actor, target, haste=True, **cast, summary=f"{self.name(target)}受到加速术强化。")

    def apply_haste_lethargy(self, target, effect, reason):
        if self.effect_on(target, "haste_lethargy"):
            return
        elapsed_from = min(self.state["clock_sec"], effect["expires_at_sec"]) if reason == "expired" else self.state["clock_sec"]
        self.add_effect("haste_lethargy", target, [target], event_target=target, condition="incapacitated",
                        applied_turn=self.state["turn_id"], applied_at_sec=elapsed_from, turn_boundary=[target, "end"])
        self.end_incapacitated_effects(target)
        self.event("haste_lethargy", target, haste=True, reason=reason, summary=f"{self.name(target)}陷入加速术反噬。")

    def cast_revivify(self, actor, spell, slot, target):
        reason = revivify_target_refusal(self.state, self.grid, actor, target)
        require(reason is None, reason)
        cast = self.spend_spell(actor, "revivify", spell, slot)
        row = self.actors[target]
        row["hp"] = 1
        for key in ("dead", "died_at_sec", "stable", "stable_recover_at_sec", "death_successes", "death_failures"):
            row.pop(key, None)
        if exhaustion_level(row):
            row["exhaustion"] = exhaustion_level(row) - 1
        self.state["objects"]["revivify_diamond"]["spent"] = True
        self.clear_solo_withdrawal(target)
        current = self.state.get("encounter")
        if current and target not in current["order"]:
            bonus = row.get("initiative_bonus", self.modifier(target, "dex"))
            _, total, rolls = self.test_roll(target, bonus)
            encounter.add_participant(self.state, target, total)
            self.event("initiative", target, rolls=rolls, total=total, actor_name=self.name(target),
                       summary=f"{self.name(target)}重新加入战斗。")
        self.event("revivified", actor, target, hp_after=1, equipment_id="revivify_diamond", **cast,
                   summary=f"{self.name(actor)}消耗一颗钻石，使{self.name(target)}复活并恢复 1 点生命值。")

    def cast_lightning_bolt(self, actor, spell, slot, direction, options):
        require(isinstance(direction, str) and direction in COMPASS_DIRECTIONS, "invalid_direction")
        require(self.actors[actor].get("pos") is not None, "invalid_spell_point")
        origin = self.actors[actor]["pos"]
        declared_view = {person for person in self.actors if self.visible(person)}
        declared_cells = self.grid.line_cover(origin, direction)
        visible_targets = [person for person in self.spell_area_targets(declared_cells) if person in declared_view]
        cast = self.spend_spell(actor, "lightning_bolt", spell, slot, direction=direction,
                               **self.bind_heightened(actor, options, visible_targets, area=True))
        cast_view = {person for person in declared_view if self.visible(person)}
        cells = self.grid.line_cover(origin, direction)
        targets = self.spell_area_targets(cells)
        known = cast_view.intersection(targets)
        if not targets:
            return
        context = self.spell_save_context(actor, "lightning_bolt", 8 + self.spellcasting(actor)[1], cast)
        details = {"spell_id": "lightning_bolt", "lightning_bolt": True, **cast}
        self.mark_hostility(actor, sorted(known))
        damaged = []
        with self.area_events(visible_actors=cast_view):
            roll = self.roller(actor, private=not known).dice("8d6", extra_dice=slot - 3)
            self.event("lightning_bolt_damage", actor, public=bool(known), rolls=[roll], **details)
            saves = []
            for target in targets:
                cover = cells[position(self.actors[target]["pos"])]
                saves.append((target, self.spell_save(
                    target, "dex", context, source=actor, kind="lightning_bolt_save", extra=cover,
                    cover_bonus=cover, public=target in known, lightning_bolt=True, spell_id="lightning_bolt",
                )))
            for target, saved in saves:
                if self.damage(actor, target, roll.total // 2 if saved else roll.total, "lightning",
                               anonymous_source=target not in known, visible_hostility_only=True,
                               half=saved, **details) and target in known:
                    damaged.append(target)
        self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged,
                     "area_rebuke": True, "visible_actors": sorted(cast_view)})

    def cast_m26_area(self, actor, spell_id, spell, slot, center):
        require(m26_area_anchor_ok(self.state, self.grid, actor, center, spell), "invalid_spell_point")
        player = self.state["player_id"]
        cast_position = {"pos": list(center)} if visible_cell(self.state, self.grid, player, center) else {}
        cast = self.spend_spell(actor, spell_id, spell, slot, **cast_position)
        cells = self.grid.circle_cells(center, 20)
        details = {}
        if spell_id == "spike_growth":
            details = {
                "recognized_by": sorted(person for person in self.actors if person == actor or (
                    encounter.in_play(self.actors[person]) and any(
                        visible_cell(self.state, self.grid, person, cell) for cell in cells
                    )
                )),
                "save_dc": 8 + self.spellcasting(actor)[1],
            }
        known = (player in details["recognized_by"] if spell_id == "spike_growth"
                 else any(visible_cell(self.state, self.grid, player, cell) for cell in cells))
        self.add_effect(spell_id, actor, [], concentration=True, duration_sec=spell.duration_sec, public=known,
                        pos=list(center), cells=[list(cell) for cell in cells], **cast, **details)
        self.grid = tactical_grid(self.state)
        self.event(f"{spell_id}_created", actor, public=known, spell_id=spell_id, **cast, **cast_position,
                   duration_sec=spell.duration_sec, summary=f"{self.name(actor)}布下了{spell.zh}。")

    def cast_aid(self, actor, spell, slot, targets):
        reason = aid_targets_refusal(self.state, self.grid, actor, targets)
        require(reason is None, reason)
        cast = self.spend_spell(actor, "aid", spell, slot)
        for target in targets:
            self.add_effect("aid", actor, [target], event_target=target, duration_sec=spell.duration_sec,
                            bonus=5 * (slot - 1), **cast)
            self.sync_aid(target, "applied", source=actor, **cast)

    def sync_aid(self, target, reason, *, source=None, cast_id=None):
        row = self.actors[target]
        applied = aid_effect(self.state, target)
        bonus = applied["bonus"] if applied is not None else 0
        previous = row.get("aid_bonus", 0)
        if bonus:
            row["aid_bonus"] = bonus
        else:
            row.pop("aid_bonus", None)
        row["max_hp"] = effective_max_hp(row)
        before = row["hp"]
        delta = bonus - previous
        if row.get("dead"):
            return
        if delta > 0:
            self.heal(source, target, delta, kind="aid_healed", spell_id="aid", cast_id=cast_id)
        elif delta < 0:
            row["hp"] = max(0, min(row["max_hp"], before + delta))
        if delta < 0 and (row["max_hp"] == 0 or before > 0 and row["hp"] == 0):
            if self.rest_interruptions is not None:
                self.rest_interruptions.add(target)
            row.pop("stable", None)
            row.pop("stable_recover_at_sec", None)
            if row["max_hp"] == 0 or not row.get("death_saves"):
                self.record_death(target)
                self.event("died", target, summary=f"{self.name(target)}已经阵亡。")
            else:
                self.event("downed", target, summary=f"{self.name(target)}倒下了。")
            self.end_incapacitated_effects(target)
        if delta or reason == "applied":
            self.event("aid_applied" if reason == "applied" else "aid_ended", source, target,
                       spell_id="aid", cast_id=cast_id, bonus=bonus, delta=delta, max_hp=row["max_hp"],
                       hp_after=row["hp"], reason=reason,
                       remaining_sec=applied["expires_at_sec"] - self.state["clock_sec"] if applied else 0,
                       summary=f"{self.name(target)}的援助术生命上限加成为 {bonus} 点。")

    def use_wand(self, actor, args):
        self.keys(args, "item_id", "charges", "targets")
        item_id, charges, targets = args.get("item_id"), args.get("charges"), args.get("targets")
        reason = wand_refusal(self.state, actor, item_id, charges)
        require(reason is None, reason)
        reason = wand_targets_refusal(self.state, self.grid, actor, charges, targets)
        require(reason is None, reason)
        self.spend(actor, "action", magic=True)
        if self.rest_interruptions is not None:
            self.rest_interruptions.add(actor)
        if self.actors[actor].get("class_id") == "sorcerer":
            self.actors[actor]["leveled_cast_turn"] = self.state["turn_id"]
        obj = self.state["objects"][item_id]
        obj["charges"] -= charges
        facts = {"wand_of_magic_missiles": True, "source": "wand", "item_id": item_id,
                 "charges": charges, "charges_left": obj["charges"]}
        spell = self.rules.spells["magic_missile"]
        cast = self.record_spell_cast(actor, "magic_missile", spell, charges, None, **facts)
        details = {"spell_id": "magic_missile", **cast, **facts}
        self.event("wand_used", actor, **details,
                   summary=f"{self.name(actor)}消耗魔杖 {charges} 点充能，剩余 {obj['charges']} 点。")
        if obj["charges"] == 0:
            roll = self.roller(actor).dice("1d20")
            destroyed = roll.total == 1
            if destroyed:
                obj.update(spent=True, destroyed=True)
            details["destroyed"] = destroyed
            self.event("wand_exhaustion", actor, rolls=[roll], **details,
                       summary="最后一点充能耗尽，魔杖碎裂了。" if destroyed else "魔杖充能已耗尽。")
        self.mark_hostility(actor, targets)
        self.resume({"kind": "missiles", "actor": actor, "targets": targets, "offered": [], **details})

    def cast_tier_two_fireball(self, actor, spell, slot, point, dc, options):
        require(fireball_anchor_ok(self.state, self.grid, actor, point), "invalid_fireball_anchor")
        cells = set(self.grid.circle_cells(point, 20))
        targets = self.spell_area_targets(cells)
        # Earlier damage can end Fog Cloud or another light source. Keep
        # later victims and their secondary rolls on the same visibility snapshot.
        cast_view = {person for person in self.actors if self.visible(person)}
        known = cast_view.intersection(targets)
        cover = {target: self.grid.cover_bonus(point, self.actors[target]["pos"]) or 0 for target in targets}
        visible_cells = {cell for cell in cells if self.cell_known_to_player(cell)}
        cast = self.spend_spell(actor, "fireball", spell, slot, pos=list(point),
                               **self.bind_heightened(actor, options, sorted(known), area=True))
        context = self.spell_save_context(actor, "fireball", dc, cast)
        self.mark_hostility(actor, sorted(known))
        details = {"spell_id": "fireball", "fireball": True, **cast}
        damaged = []
        with self.area_events(visible_actors=cast_view):
            roll = self.dice.dice("8d6", extra_dice=slot - 3)
            self.event("fireball_damage", actor, public=bool(known), rolls=[roll], **details)
            saves = [(target, self.spell_save(target, "dex", context, kind="fireball_save", source=actor,
                                              public=target in known, fireball=True, spell_id="fireball",
                                              extra=cover[target], cover_bonus=cover[target])) for target in targets]
            for target, saved in saves:
                if self.damage(actor, target, roll.total // 2 if saved else roll.total, "fire",
                               anonymous_source=target not in known, visible_hostility_only=True,
                               half=saved, **details) and target in known:
                    damaged.append(target)
            for patch in list(self.effects.values()):
                if patch["kind"] == "oil" and (cell := position(patch["pos"])) in cells:
                    self.ignite_oil(actor, patch, visible_hostility_only=True, public=cell in visible_cells)
            for cell in sorted(cells):
                self.ignite_web(cell, public=cell in visible_cells)
            for oid, obj in self.state["objects"].items():
                if (obj.get("kind") == "brazier" and obj.get("flammable") and not obj.get("lit")
                        and obj.get("pos") is not None and position(obj["pos"]) in cells
                        and not obj.get("worn_by") and obj.get("holder") in (None, obj.get("zone"))):
                    self.set_brazier(actor, oid, True, public=position(obj["pos"]) in visible_cells)
        self.resume({"kind": "rebuke_queue", "source": actor, "targets": damaged, "area_rebuke": True})

    def cast_dispel_magic(self, actor, spell, slot, args, options):
        require(tier_two(self.state, actor), "spell_unavailable")
        self.keys(args, "spell_id", "slot_level", "target", "effect_id", "metamagic")
        require(("target" in args) != ("effect_id" in args), "invalid_targets")
        target, effect_id = args.get("target"), args.get("effect_id")
        if "target" in args:
            require(isinstance(target, str) and dispel_target_ok(self.state, self.grid, actor, target), "invalid_target")
            matches = [(key, effect) for key, effect in self.effects.items() if target in effect["targets"]]
        else:
            require(isinstance(effect_id, str), "invalid_dispel_effect")
            summon = self.state["summons"].get(effect_id)
            if summon is not None:
                require(summon["kind"] == "spiritual_weapon" and self.visible(summon["owner"]),
                        "invalid_dispel_effect")
                key = summon["concentration"]
                effect = self.effects.get(key)
                require(effect is not None and dispel_effect_handle(self.state, self.grid, actor, key, effect),
                        "invalid_dispel_effect")
                matches = [(key, effect)]
            else:
                matches = [(key, effect) for key, effect in self.effects.items()
                           if dispel_effect_handle(self.state, self.grid, actor, key, effect) == effect_id]
                require(len(matches) == 1, "invalid_dispel_effect")
        self.spend_spell(actor, "dispel_magic", spell, slot, **options)
        cleared = []
        checks = []
        for key, effect in matches:
            spell_id = effect.get("spell_id", effect["kind"])
            ongoing = self.rules.spells.get(spell_id)
            if ongoing is None:
                continue
            level = effect.get("cast_level", effect.get("slot_level", ongoing.level))
            shown = target is None or not key.rsplit(":", 1)[-1].startswith("-")
            if level > slot:
                ability = self.actors[actor]["spell_ability"]
                _, value, rolls = self.ability_check_roll(
                    actor, ability, self.modifier(actor, ability), private=not shown,
                )
                if shown:
                    checks.extend(rolls)
                if value < 10 + level:
                    continue
            # A web or vines remain terrain after the last restraint ends.
            # Only targeting the area ends the entire cast.
            if target is not None and (len(effect["targets"]) > 1 or spell_id in ("web", "entangle")):
                effect["targets"] = [person for person in effect["targets"] if person != target]
            else:
                self.remove_effect(key, "dispelled", public=shown)
            if shown:
                cleared.append(ongoing.zh)
        summary = f"{self.name(actor)}解除了{'、'.join(cleared)}。" if cleared else "没有可公开确认的法术被解除。"
        self.event("dispel_magic", actor, target, rolls=checks, dispel_magic=True, ended=len(cleared), summary=summary)

    def fire_bolt_surface(self, actor, spell, slot, bonus, args, options):
        require("target" not in args and "targets" not in args, "invalid_targets")
        surface = args.get("surface")
        require("surface" not in args or surface in ("oil", "web", "brazier"), "invalid_surface")
        dest = position(args["pos"])
        if surface == "brazier":
            target = next((key for key, row in self.state["objects"].items()
                           if row.get("kind") == "brazier" and row.get("pos") == list(dest)), None)
            reason = brazier_refusal(self.state, self.grid, actor, target, "fire_bolt", self.rules,
                                    metamagic=options.get("metamagic"))
            require(reason is None, reason)
            self.fire_bolt_brazier(actor, target, spell, bonus, options)
            return
        patch = self.oil_at(dest)
        if surface != "web" and patch is not None and "ignited_by" not in patch:
            origin = self.actors[actor]["pos"]
            require(distance_ft(origin, dest) <= spell.range_ft and self.grid.has_clear_path(origin, dest),
                    "unreachable_oil")
            require(surface is None and not self.grid.lighting_enabled
                    or visible_cell(self.state, self.grid, actor, dest), "unreachable_oil")
            self.spend_spell(actor, "fire_bolt", spell, slot, **options)
            self.ignite_oil(actor, patch)
            return
        require(surface != "oil", "no_unlit_oil")
        eligible = web_ignitable(self.state, self.grid, actor, dest, spell.range_ft)
        require(eligible, "no_unlit_web" if surface == "web" else "no_unlit_oil")
        cast = self.spend_spell(actor, "fire_bolt", spell, slot, **options)
        aim = effect_key(self.state, actor, "steady_aim")
        conditions = self.conditions(actor)
        innate = (sorcerer_spell(self.actors[actor], "fire_bolt") and innate_sorcery_remaining(self.state, actor))
        mockery = effect_key(self.state, actor, "vicious_mockery")
        sap = mastery_marks(self.state, "weapon_sap", actor)
        natural, total, rolls = self.test_roll(
            actor, bonus, advantage=aim is not None or "invisible" in conditions or innate, bless=True,
            disadvantage=bool(sap) or mockery is not None or bool(conditions & {"poisoned", "frightened", "prone", "restrained"}),
        )
        self.mark_attack_roll(actor)
        self.consume_mockery(actor, mockery)
        for key in sap:
            self.remove_effect(key, "attack_roll")
        if aim is not None:
            self.remove_effect(aim, "attack_roll")
        cover = self.grid.cover_bonus(self.actors[actor]["pos"], dest)
        target_ac = 10 + cover
        hit = natural == 20 or natural != 1 and total >= target_ac
        self.event("attack_hit" if hit else "attack_missed", actor, rolls=rolls, total=total, target_ac=target_ac,
                   pos=list(dest), surface="web", **({"cover_bonus": cover} if cover else {}),
                   **({"innate_sorcery": True} if innate else {}), **cast,
                   summary=f"{self.name(actor)}的火焰箭{'命中了蛛网' if hit else '没有击中蛛网'}。")
        if hit:
            self.ignite_web(dest)

    def fire_bolt_brazier(self, actor, target, spell, bonus, options):
        obj = self.state["objects"][target]
        cover = self.grid.cover_bonus(self.actors[actor]["pos"], obj["pos"])
        cast = self.spend_spell(actor, "fire_bolt", spell, 0, **options)
        aim = effect_key(self.state, actor, "steady_aim")
        mockery = effect_key(self.state, actor, "vicious_mockery")
        innate = (sorcerer_spell(self.actors[actor], "fire_bolt") and innate_sorcery_remaining(self.state, actor))
        conditions = self.conditions(actor)
        sap = mastery_marks(self.state, "weapon_sap", actor)
        natural, total, rolls = self.test_roll(
            actor, bonus, advantage=aim is not None or "invisible" in conditions or innate, bless=True,
            disadvantage=bool(sap) or mockery is not None or bool(conditions & {"poisoned", "frightened", "prone", "restrained"}),
        )
        self.mark_attack_roll(actor)
        self.consume_mockery(actor, mockery)
        for key in sap:
            self.remove_effect(key, "attack_roll")
        if aim is not None:
            self.remove_effect(aim, "attack_roll")
        ac = obj["ac"] + cover
        hit = natural == 20 or natural != 1 and total >= ac
        self.event("attack_hit" if hit else "attack_missed", actor, target, rolls=rolls,
                   total=total, target_ac=ac, brazier_ignite=True, surface="brazier", lit=hit, spell_id="fire_bolt", **cast,
                   summary=f"{self.name(actor)}的火焰箭{'命中' if hit else '未命中'}{obj['name']}。")
        if hit:
            self.set_brazier(actor, target, True)

    def spiritual_target(self, actor, args):
        if "target" not in args:
            require("pos" in args, "invalid_targets")
            return None
        target = args["target"]
        require(isinstance(target, str) and target != actor and target in self.actors
                and encounter.in_play(self.actors[target]) and "dead" not in self.conditions(target),
                "invalid_target")
        require(actor_visible(self.state, self.grid, actor, target), "unseen_target")
        require(not charmed_by(self.state, actor, target), "charmed_by_target")
        return target

    def spiritual_attack(self, actor, target, pos, slot, *, after=None):
        if target is None:
            self.resume(after)
            return
        modifier, bonus = self.spellcasting(actor)
        self.mark_hostility(actor, [target])
        if self.settled_events is None or not self.grid.lighting_enabled:
            self.settled_events = []
        summon = self.state["summons"].get(f"spiritual_weapon:{actor}", {})
        self.start_attack(actor, target, {
            **({"cast_id": summon["cast_id"]} if "cast_id" in summon else {}),
            "spell_id": "spiritual_weapon", "reach_ft": 5, "attack_bonus": bonus,
            "damage": "1d8", "damage_modifier": modifier, "damage_type": "force", "extra_dice": slot - 2,
        }, after=after, origin=pos)

    def cast_spiritual_weapon(self, actor, spell, slot, args):
        self.keys(args, "spell_id", "slot_level", "target", "pos")
        target = self.spiritual_target(actor, args)
        origin = position(self.actors[actor]["pos"])
        occupied = self.summon_occupants(actor)
        target_pos = self.actors[target]["pos"] if target else None
        sighted = "blinded" not in self.conditions(actor)

        def legal(cell):
            return (sighted and cell in self.grid.cells and cell not in self.grid.movement_blocked
                    and cell not in occupied and distance_ft(origin, cell) <= spell.range_ft
                    and visible_cell(self.state, self.grid, actor, cell) and self.grid.has_clear_path(origin, cell)
                    and spiritual_reaches(self.grid, cell, target_pos))

        if "pos" in args:
            dest = position(args["pos"])
            require(legal(dest), "invalid_destination")
        else:
            dest = min((cell for cell in self.grid.cells if legal(cell)),
                       key=lambda cell: (distance_ft(origin, cell), cell), default=None)
            require(dest is not None, "no_weapon_space")
        if self.declare_counterable_spell(actor, "spiritual_weapon", spell, slot,
                                          {"target": target, "pos": list(dest)}, {}):
            return
        cast = self.spend_spell(actor, "spiritual_weapon", spell, slot)
        self.apply_spiritual_weapon(actor, spell, slot, target, dest, cast)

    def apply_spiritual_weapon(self, actor, spell, slot, target, dest, cast):
        concentration = self.add_effect("spiritual_weapon", actor, [], concentration=True,
                                        duration_sec=spell.duration_sec, **cast)
        summon_id = f"spiritual_weapon:{actor}"
        summon = self.state["summons"][summon_id] = {
            "id": summon_id, "kind": "spiritual_weapon", "name": spell.zh, "owner": actor, "pos": list(dest),
            "slot_level": slot, "created_turn": self.state["turn_id"],
            "expires_at_sec": self.state["clock_sec"] + spell.duration_sec, "concentration": concentration, **cast,
        }
        self.event("summon_created", actor, summon_id, pos=list(dest), expires_at_sec=summon["expires_at_sec"],
                   public=not self.grid.lighting_enabled or self.cell_known_to_player(dest), **cast,
                   summary=f"{self.name(actor)}在 {dest} 召唤了灵体武器。")
        self.spiritual_attack(actor, target, dest, slot)

    def summon_occupants(self, actor):
        if not self.grid.lighting_enabled:
            return self.occupied(None)
        return {position(row["pos"]) for other, row in self.actors.items()
                if row.get("pos") is not None and not row.get("dead")
                and actor_visible(self.state, self.grid, actor, other)}

    def command_spiritual_weapon(self, actor, args):
        self.keys(args, "summon_id", "target", "pos")
        summon_id = args.get("summon_id")
        require(summon_id == f"spiritual_weapon:{actor}", "wrong_owner")
        summon = self.state["summons"].get(summon_id)
        reason = spiritual_weapon_refusal(self.state, actor, summon)
        require(reason is None, reason)
        target = self.spiritual_target(actor, args)
        target_pos = self.actors[target]["pos"] if target else None
        start = position(summon["pos"])
        caster = position(self.actors[actor]["pos"])
        occupied = self.summon_occupants(actor)
        costs, _ = self.grid.walk_costs(
            start, occupied=occupied, max_cost=SPIRITUAL_WEAPON_MOVE_FT, flying=True,
        )

        def legal(cell):
            return (cell in costs and cell not in occupied and cell not in self.grid.movement_blocked
                    and visible_cell(self.state, self.grid, actor, cell)
                    and spiritual_reaches(self.grid, cell, target_pos))

        if "pos" in args:
            dest = position(args["pos"])
            require(legal(dest), "invalid_destination")
        elif spiritual_reaches(self.grid, start, target_pos):
            dest = start
        else:
            dest = min((cell for cell in costs if legal(cell)),
                       key=lambda cell: (costs[cell], distance_ft(caster, cell), cell), default=None)
            require(dest is not None, "out_of_range")
        if self.combat():
            self.spend(actor, "bonus")
        summon.update(pos=list(dest), commanded_turn=self.state["turn_id"])
        self.event("summon_controlled", actor, summon_id, pos=list(dest),
                   public=not self.grid.lighting_enabled or self.cell_known_to_player(dest),
                   summary=f"{self.name(actor)}指挥灵体武器来到 {dest}。" if dest != start
                   else f"{self.name(actor)}指挥灵体武器。")
        after = None if self.combat() else {"kind": "exploration_tick", "seconds": 6}
        self.spiritual_attack(actor, target, dest, summon["slot_level"], after=after)

    def cantrip_extra(self, actor):
        level = self.actors[actor].get("level", 1)
        return sum(level >= limit for limit in (5, 11, 17))

    def cast_scorching_ray(self, actor, spell, slot, spell_attack, targets, options):
        count = slot + 1
        require(isinstance(targets, list) and len(targets) in (1, count), "assign_all_rays")
        profile = {"range_ft": spell.range_ft, "attack_bonus": spell_attack, "damage": "2d6",
                   "damage_type": "fire", "spell_id": "scorching_ray"}
        for target in targets:
            require(isinstance(target, str) and target in self.actors and target != actor
                    and encounter.in_play(self.actors[target]), "invalid_target")
            self.check_target(actor, target, spell)
            self.attack_geometry(actor, target, profile)
        cast = self.spend_spell(actor, "scorching_ray", spell, slot, **options)
        self.mark_hostility(actor, targets)
        self.settled_events = []
        self.resume({"kind": "scorching_rays", "actor": actor, "profile": {**profile, **cast},
                     "remaining": targets * count if len(targets) == 1 else targets,
                     "ray_index": 0, "total_rays": count,
                     "carry_hit_facts": bool(cast) or sorcerer_spell(self.actors[actor], "scorching_ray")
                     or quarry_effect(self.state, actor, "hex") is not None})

    def scorching_rays(self, frame):
        if self.conditions(frame["actor"]) & _NO_ACTION:
            return None
        while frame["remaining"]:
            target, *remaining = frame["remaining"]
            frame = {**frame, "remaining": remaining, "ray_index": frame["ray_index"] + 1}
            if encounter.in_play(self.actors[target]) and "dead" not in self.conditions(target):
                return self.attack_frame(frame["actor"], target, frame["profile"], after=frame)
        return None

    def finish_pending_events(self):
        if self.settled_events is None:
            return
        pending = self.state["pending"]
        if pending is None:
            self.events[:0] = [
                AuthoritativeEvent(
                    row["kind"], row["actor_id"], row["target_id"], True, row["summary"],
                    {"carried": True, **row.get("facts", {}),
                     **({"survived": row["survived"]} if "survived" in row else {})},
                )
                for row in self.settled_events
            ]
            return
        continuation = pending["continuation"]
        next_frame = continuation.get("after") or {}
        is_ray = next_frame.get("kind") in ("scorching_rays", "eldritch_beams")
        keep_facts = not is_ray or next_frame.get("carry_hit_facts")
        companion_mode = encounter.companion(self.state) is not None
        m25 = m25_enabled(self.state)
        m26 = m26_enabled(self.state)
        m27 = m27_enabled(self.state)
        completed = self.events[:self.pending_event_cutoff]
        # Preserve only the public shared result. The original dice have already been projected.
        shared_totals = {(e.payload["cast_id"], e.payload.get("pulse_id")): e.rolls[0].total for e in completed
                         if e.public and e.kind in ("burning_hands_damage", "shatter_damage", "thunderwave_damage",
                                                    "lands_aid_damage", "moonbeam_damage", "fireball_damage",
                                                    "spirit_guardians_damage", "lightning_bolt_damage") and e.rolls}
        for event in completed:
            if not event.public or event.kind == "attack_roll":
                continue
            # These M25 facts get their public text only when the turn settles.
            effect = event.payload.get("effect")
            m25_fact = m25 and (event.kind == "effect_ended" and effect in ("hypnotic_pattern", "haste_lethargy")
                                or event.kind == "resource_spent" and event.payload.get("resource") == "haste_action")
            m26_fact = m26 and (event.kind in ("effect_started", "effect_ended") and effect in _M26_SPELLS
                                or event.kind == "lightning_bolt_damage")
            m27_fact = m27 and (event.payload.get("attack_id") or effect in _MASTERY_EFFECTS)
            if not (event.summary or m25_fact or m26_fact or m27_fact
                    or event.kind in ("narrative_spell_cast", "social_attempt", "narrative_ruling")):
                continue
            summary = {"kind": event.kind, "actor_id": event.actor_id,
                       "target_id": event.target_id, "summary": event.summary}
            if event.kind == "undead_fortitude_save":
                summary["survived"] = event.payload["survived"]
            # A multi-ray window can omit its hit details while earlier party actions still need their facts.
            fields = _COMPANION_SETTLED_FIELDS.get(event.kind, ()) if companion_mode else ()
            if self.grid.lighting_enabled or event.kind.startswith("bardic_inspiration_"):
                fields += {
                    "concentration_save": ("dc", "success", "broken", "spell_name", "spell_id"),
                    "bardic_inspiration_used": ("before_total", "die_roll", "after_total", "outcome", "test_kind"),
                    "bardic_inspiration_granted": ("die", "remaining_sec", "uses"),
                    "attack_hit": ("bardic_inspiration", "bardic_inspiration_total", "brazier_ignite", "lit"),
                    "attack_missed": ("bardic_inspiration", "bardic_inspiration_total", "brazier_ignite", "lit"),
                    "brazier_changed": ("lit",),
                    "saving_throw": ("spell_id", "dc", "success", "bardic_inspiration", "bardic_inspiration_total"),
                    "summon_created": ("cast_id",),
                    "summon_ended": ("reason",),
                }.get(event.kind, ())
            if m22_enabled(self.state):
                fields += {
                    "item_attuned": ("object_id", "equipment_id"),
                    "item_unattuned": ("object_id", "equipment_id", "reason"),
                    "initiative_swapped": ("initiative", "ally_initiative"),
                    "cutting_words_attack": ("victim_id", "victim_name"),
                    "cutting_words_damage": ("victim_id", "victim_name"),
                    "healed": ("greater_healing",),
                    "damage": ("savage_attacker",),
                }.get(event.kind, ())
            if m23_enabled(self.state):
                attack_fields = ("magical_weapon", "weapon_instance_id", "beam_index", "beam_count")
                fields += {
                    "attack_hit": attack_fields,
                    "attack_missed": attack_fields,
                    "damage": attack_fields + ("fireball", "sear_undead", "uncanny_dodge", "amount"),
                    "stunning_strike_save": ("dc", "success", "stunning_strike"),
                    "stunning_strike": ("dc", "success", "applied", "remaining", "stunning_strike"),
                    "bardic_inspiration_restored": ("restored", "current", "max"),
                    "sorcerous_restoration": ("restored", "current", "max"),
                    "uncanny_dodge": ("reduced", "uncanny_dodge"),
                    "dispel_magic": ("ended", "dispel_magic"),
                    "fireball_save": ("fireball", "dc", "success", "half", "cover_bonus"),
                }.get(event.kind, ())
            if m24_enabled(self.state):
                fields += {
                    "life_drain_save": ("dc", "success", "life_drain"),
                    "max_hp_reduced": ("amount", "max_hp", "life_drain"),
                    "damage": ("life_drain", "spirit_guardians", "half", "amount", "damage_type", "absorbed"),
                    "ghoul_paralysis_save": ("dc", "success", "ghoul_paralysis"),
                    "counterspell_save": ("dc", "success", "counterspell", "cast_id"),
                    "counterspell_resolved": ("blocked", "spell_id", "cast_id"),
                    "spirit_guardians_save": ("dc", "success", "spirit_guardians", "cast_id", "pulse_id"),
                }.get(event.kind, ())
            if m25:
                fields += {
                    "effect_ended": ("effect", "reason"),
                    "resource_spent": ("resource", "haste"),
                    "spell_cast": ("spell_id", "slot_level", "cast_id"),
                    "hypnotic_pattern_save": ("hypnotic_pattern", "spell_id", "cast_id", "dc", "success"),
                    "haste": ("haste", "cast_id"),
                    "haste_lethargy": ("haste", "reason"),
                    "revivified": ("hp_after", "equipment_id", "cast_id"),
                    "attack_hit": ("haste", "cunning_strike"),
                    "attack_missed": ("haste",),
                    "sneak_attack": ("cunning_strike", "raw_amount"),
                    "damage": ("haste", "cunning_strike"),
                    "cunning_strike_save": ("cunning_strike", "dc", "success"),
                    "cunning_strike_trip": ("cunning_strike",),
                    "moved": ("movement_feature", "to_pos"),
                    "move_stopped": ("pos",),
                    "feature_used": ("feature_id",),
                    "healed": ("amount",),
                }.get(event.kind, ())
            if m26:
                fields += {
                    "effect_started": ("effect", "effect_id", "cast_id", "spell_id"),
                    "effect_ended": ("effect", "reason", "cast_id", "spell_id"),
                    "spell_cast": ("cast_id", "spell_id", "slot_level", "direction", "pos"),
                    "lightning_bolt_damage": ("cast_id", "spell_id", "lightning_bolt"),
                    "lightning_bolt_save": ("cast_id", "spell_id", "lightning_bolt", "dc", "success", "half", "cover_bonus"),
                    "silence_created": ("cast_id", "spell_id", "pos", "duration_sec"),
                    "spike_growth_created": ("cast_id", "spell_id", "pos", "duration_sec"),
                    "spike_growth_revealed": ("cast_id", "spell_id"),
                    "spike_growth_damage": ("cast_id", "spell_id", "amount", "absorbed", "hp_after", "spike_growth"),
                    "aid_applied": ("cast_id", "spell_id", "bonus", "delta", "hp_after", "max_hp", "remaining_sec"),
                    "aid_ended": ("cast_id", "spell_id", "bonus", "delta", "hp_after", "max_hp", "remaining_sec", "reason"),
                    "aid_healed": ("cast_id", "spell_id", "amount", "hp_after"),
                }.get(event.kind, ())
                if event.payload.get("wand_of_magic_missiles"):
                    fields += ("cast_id", "spell_id", "wand_of_magic_missiles", "source", "item_id",
                               "charges", "charges_left", "destroyed", "restored", "hp_after", "missile_count")
                if event.payload.get("lightning_bolt"):
                    fields += ("cast_id", "lightning_bolt", "spell_id", "amount", "half", "damage_type", "hp_after")
            if m27_fact:
                fields += (*_M27_ATTACK_FACTS, "amount", "absorbed", "hp_after", "damage_type",
                           "critical", "effect", "reason", "dc", "success")
            facts = {key: event.payload[key] for key in fields if key in event.payload}
            if facts.get("cunning_strike") and event.kind == "sneak_attack" and len(event.rolls) == 1:
                facts["formula"] = event.rolls[0].formula
            party_fact = companion_mode and event.kind in (
                "stabilize_check", "stabilized", "death_save", "healed", "condition_removed", "lay_on_hands",
                "shield_of_faith", "longstrider_applied", "lesser_restoration", "health_loss", "help_granted",
                "stable_recovered",
            )
            if keep_facts and (party_fact or event.payload.get("cast_id") or event.kind in (
                                            "attack_hit", "attack_missed", "weapon_landed", "damage", "divine_smite",
                                            "hunters_mark_damage", "colossus_slayer", "hex_damage", "repelling_blast",
                                            "dark_ones_blessing", "hellish_rebuke_save", "focus_points_restored",
                                            "martial_arts", "flurry_of_blows", "open_hand_save", "open_hand_addle",
                                            "open_hand_push", "open_hand_topple", "deflect_attacks", "redirect_attack",
                                            "redirect_save", "patient_defense", "step_of_the_wind",
                                            "innate_sorcery_started", "innate_sorcery_ended",
                                            "spell_slot_created", "spell_slot_converted", "sorcery_points_restored",
                                            "cutting_words_attack", "cutting_words_damage", "bardic_inspiration_restored",
                                            "wild_shape_started", "wild_shape_ended", "wild_shape_restored")):
                facts.update({key: event.payload[key] for key in (
                    "weapon_id", "thrown", "reckless", "ready_attack", "cover_bonus", "critical", "amount",
                    "sacred_weapon", "free", "slot_level", "raw_amount", "damage_type", "spell_id",
                    "distance_ft", "from_pos", "to_pos", "temp_hp", "strike_index", "technique", "applied",
                    "reduced", "remaining", "martial_arts", "flurry_of_blows", "open_hand", "deflect_redirect",
                    "success", "spend_focus", "restored", "current", "max",
                    "metamagic", "cost", "gained", "direction", "heightened", "half", "cast_id",
                    "slots_left", "sorcery_points", "duration_sec", "dc_bonus", "uses", "innate_sorcery",
                    "pulse_id", "feature_id", "wild_shape", "shillelagh", "form_id", "form_name", "light_radius_ft",
                    "speed_penalty_ft",
                ) if key in event.payload})
                if event.kind in ("burning_hands_save", "vicious_mockery_save", "faerie_fire_save", "shatter_save",
                                  "lands_aid_save", "thunderwave_save", "moonbeam_save"):
                    facts.update({key: event.payload[key] for key in ("dc", "danger_sense", "construct_disadvantage")
                                  if key in event.payload})
                if event.kind == "cutting_words_attack":
                    facts.update({key: event.payload[key] for key in ("hit", "original_total", "total")})
                if companion_mode:
                    facts.update({key: event.payload[key] for key in (
                        "help", "pack_tactics", "stable", "dead", "condition", "dc", "hp_after", "mode", "points_spent",
                        "source_feature",
                    ) if key in event.payload})
                group = (facts.get("cast_id"), facts.get("pulse_id"))
                if event.kind in ("spell_cast", "lands_aid_save", "moonbeam_save", "fireball_save",
                                  "spirit_guardians_save") and group in shared_totals:
                    facts["shared_total"] = shared_totals[group]
            if m26 and event.kind in ("spell_cast", "lightning_bolt_save", "lightning_bolt_damage"):
                group = (event.payload.get("cast_id"), event.payload.get("pulse_id"))
                if group in shared_totals:
                    facts["shared_total"] = shared_totals[group]
            if facts:
                summary.setdefault("facts", {}).update(facts)
            self.settled_events.append(summary)
        carrier = next_frame if is_ray else continuation
        carrier["settled_events"] = self.settled_events

    def missiles(self, frame):
        targets = list(dict.fromkeys(frame["targets"]))
        for target in targets:
            if (target not in frame["offered"] and not self.effect_on(target, "shield")
                    and self.shield_slots(target)):
                frame["offered"].append(target)
                self.shield_window(target, frame)
                return None
        damaged = []
        details = {key: frame[key] for key in ("metamagic", "cast_id") if key in frame}
        wand = frame.get("wand_of_magic_missiles")
        if wand:
            details.update({key: frame[key] for key in ("wand_of_magic_missiles", "item_id", "spell_id")
                            if key in frame})
        for target in targets:
            count = frame["targets"].count(target)
            hit = {**details, "missile_count": count} if wand else details
            if self.effect_on(target, "shield"):
                self.event("missiles_blocked", frame["actor"], target, **(hit if wand else {}),
                           summary=f"护盾挡住了飞向{self.name(target)}的魔法飞弹。")
            else:
                rolls = [self.dice.dice("1d4+1") for _ in range(count)]
                if self.damage(frame["actor"], target, sum(roll.total for roll in rolls), "force", rolls=rolls, **hit):
                    damaged.append(target)
        return {"kind": "rebuke_queue", "source": frame["actor"], "targets": damaged}


def _optional_rules(name):
    try:
        return import_module(f".{name}", __package__)
    except ModuleNotFoundError as error:
        if error.name != f"{__package__}.{name}":
            raise
        return None


def _mage_hand():
    module = _optional_rules("mage_hand")
    require(module is not None, "spell_not_executable")
    return module


class _HandServices:
    """HandRules adapter over the same tactical grid, action budget and RNG."""

    def __init__(self, rules, command=None, metamagic=None):
        self.rules = rules
        self.command = command
        self.metamagic = metamagic

    @staticmethod
    def distance_ft(a, b):
        return distance_ft(a, b)

    def _grid(self, state, destination):
        objects = state["objects"]
        if self.command is not None and self.command.args.get("action") == "open":
            door = self.command.args.get("target")
            for edge in state["grid"].get("edges", ()):
                if edge["id"] == door and edge["kind"] == "door" and edge["cells"] == [list(destination)]:
                    # Targeting the door's near face is legal. The draft still
                    # checks its actual lock, and no point beyond it is opened.
                    objects = {**objects, door: {"closed": False}}
                    break
        return TacticalGrid(state["grid"], objects=objects, tiny=True)

    def clear_path(self, state, origin, dest):
        return self._grid(state, dest).has_clear_path(origin, dest)

    def route_ft(self, state, start, dest, caster, radius):
        grid = self._grid(state, dest)
        path = grid.path(start, dest, radius_center=caster, radius_ft=radius)
        return None if path is None else sum(grid.step_cost_ft(a, b) for a, b in zip([start, *path], path))

    @staticmethod
    def magic_action_available(state, actor):
        return (is_active(state, actor) and not conditions_for(state, actor) & _NO_ACTION
                and state["actors"][actor]["resources"]["action"])

    def spend_magic_action(self, state, command):
        actor = command.actor_id
        if command.kind == "cast_spell":
            if not is_active(state, actor) or not spell_available(
                state, actor, "mage_hand", self.rules.spells["mage_hand"], 0, metamagic=self.metamagic,
            ):
                return False
        elif not self.magic_action_available(state, actor):
            return False
        state["actors"][actor]["resources"]["bonus" if self.metamagic == "quickened" else "action"] = False
        return True

    def check(self, state, actor_id, check_id, rng):
        check = state.get("checks", {}).get(check_id)
        require(check is not None and check["actor_id"] == actor_id and check["kind"] == "ability_check"
                and not check.get("cost"),
                "unknown_check")
        turn = _Turn(state, self.rules, rng)
        turn.check(actor_id, {"check_id": check_id}, "ability_check")
        event = turn.events[-1]
        require(len(event.rolls) == 1, "hand_check_has_no_roll")
        state["rng_cursor"] = turn.dice.cursor
        return event.payload["success"], event.rolls[0]


def _spell_components(row, spell, spell_id):
    staff_focus = spell_id == "shillelagh" and weapon_quantity(row, "quarterstaff") > 0
    return (("V" not in spell.components or row.get("can_speak", True))
            and ("S" not in spell.components or staff_focus or row.get("free_hand", True))
            and ("M" not in spell.components or staff_focus or row.get("has_materials", True)))



def spell_available(state, actor, spell_id, spell, slot, *, free=False, metamagic=None):
    row = state["actors"][actor]
    if "V" in spell.components and actor_silenced(state, actor):
        return False
    if spell_id in _M26_SPELLS and (
        not m26_enabled(state) or row.get("level", 1) < 5 or not spell.level <= slot <= 5
    ):
        return False
    if (row.get("wild_shape_form") or spell_id in ("counterspell", "spirit_guardians")
            and (not m24_enabled(state) or row.get("level", 1) < 5)):
        return False
    if spell_id in _M25_SPELLS and (not m25_enabled(state) or row.get("level", 1) < 5
                                    or spell_id not in M25_LEVEL_FIVE_SPELLS.get(advancement_class(row), ())):
        return False
    if m25_enabled(state) and spell.concentration and self_haste(state, actor):
        return False
    if free and spell_id == "hunters_mark" and row.get("features", {}).get("favored_enemy", {}).get("uses", 0) <= 0:
        return False
    if metamagic is not None:
        if metamagic_refusal(state, actor, metamagic):
            return False
        if metamagic == "quickened" and spell.cost != "action":
            return False
        if metamagic == "heightened" and spell_id not in _HEIGHTENABLE_SPELLS:
            return False
    if spell.level and row.get("quickened_turn") == state["turn_id"]:
        return False
    cost = "bonus" if metamagic == "quickened" else spell.cost
    daily = row.get("daily_spells", {}).get(spell_id)
    if daily is not None:
        return (row.get("team") == "hostile" and not free and metamagic is None
                and daily.get("uses", 0) > 0 and slot == spell.level == daily.get("level")
                and not conditions_for(state, actor) & _NO_ACTION and row["resources"][cost]
                and spell_id in row.get("spells", ()) and _spell_components(row, spell, spell_id))
    return (not conditions_for(state, actor) & _NO_ACTION and row["resources"][cost]
            and rage_state(state, actor) is None
            and spell_id in row.get("spells", ()) and _spell_components(row, spell, spell_id)
            and (free or spell.level == 0
                 or pact_slot_level(row) in (None, slot) and row["slots"].get(str(slot), 0) > 0
                 and row.get("slot_turn") != state["turn_id"]
                 and row.get("spell_slot_reserved_turn") != state["turn_id"]))
