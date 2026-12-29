"""Whitelisted player DTOs for the D&D HUD and transcript."""

from __future__ import annotations

import re

from . import encounter as encounters
from .compendium import (
    DEFAULT_RULES, LEVEL_FOUR_FEATS, LEVEL_FOUR_SPELL_CAPS, M22_MAGIC_ITEMS, MONK_WEAPONS, PRIMARY_ABILITIES,
    LIGHT_WEAPONS, M27_MAGIC_WEAPONS, MASTERY_NAMES, WEAPON_MASTERY, WEAPON_NAMES, WILD_SHAPE_FORMS,
)
from .grid import TacticalGrid, compass_direction, distance_ft, line_direction, position
from .kernel import (
    ABILITIES, NARRATIVE_TAG_KINDS, SPIRITUAL_WEAPON_MOVE_FT, IllegalCommand, _HandServices, _NO_ACTION, _optional_rules, ability_modifier,
    actor_visible, armor_class, bard_area, bardic_die, bardic_inspiration, blindsight_reaches, can_roll_death_save,
    conditions_for, crawl_cost, effect_key, effective_speed, entangle_escape_refusal,
    exhaustion_level, fog_cloud_anchor_ok, innate_sorcery_remaining,
    frenzy_available, grease_footprint, hex_move_refusal, hide_geometry, hit_dice_view, hunters_mark, hunters_mark_move_refusal,
    hunters_mark_target_refusal, is_active, jack_of_all_trades, lay_on_hands_points, longstrider_effect, mundane_action_refusal,
    martial_arts_die, metamagic_refusal, monk_bonus_refusal, monk_focus, monk_focus_dc, pact_slot_level,
    proficiency_bonus, quarry_effect, rage_maintained, rage_refusal, rage_state, ready_action_refusal,
    reckless_refusal, rest_refusal, restorable_conditions, sacred_weapon_available, spell_available, weapon_quantity,
    sorcerer_trait, sorcery_feature_refusal, sorcery_points, spiritual_reaches, spiritual_weapon_refusal,
    stable_recovery_refusal, steady_aim_refusal, tactical_grid,
    druid_area, druid_feature_refusal, moonbeam_move_available, owned_effect, shillelagh_available,
    trap_disarm_refusal, vicious_mockery_target_refusal, web_footprint, wild_shape_uses,
    brazier_refusal, companion_stance_refusal, help_refusal, inspiration_refusal, party_target_refusal,
    received_inspiration, rescue_refusal, stabilize_refusal, support_target_refusal, visible_cell, visible_surface,
    known_footing, web_ignitable,
    advancement_class, attunement_refusal, attuned_item_active, attuned_items, level_four_hp_delta, level_up_refusal,
    attack_action_remaining, dispel_effect_handle, dispel_target_ok, fireball_anchor_ok, m23_enabled, tier_two,
    tier_two_conversion_refusal, weapon_instance,
    m22_enabled, m24_enabled, potion_refusal, private_ally_initiative, shield_equip_refusal,
    spirit_guardians_cells, worn_shield, m25_enabled, haste_action_available, haste_target_refusal,
    hypnotic_pattern_anchor_ok, revivify_target_refusal, shake_awake_refusal, tactical_shift_refusal,
    half_speed_paths, shield_in_use, m27_enabled, mastery_for_weapon, mastery_marks, light_attack_refusal,
    two_handed_weapon, weapon_mastery_cap, _m26_target_visible,
    actor_silenced, aid_effect, aid_targets_refusal, m26_area_anchor_ok, m26_enabled, wand_instance, wand_refusal,
)

_CONDITIONS_ZH = {
    "blinded": "目盲", "charmed": "魅惑", "deafened": "耳聋", "exhaustion": "力竭",
    "frightened": "恐慌", "grappled": "受擒", "incapacitated": "失能", "invisible": "隐形",
    "paralyzed": "麻痹", "petrified": "石化", "poisoned": "中毒", "prone": "倒地",
    "restrained": "束缚", "stunned": "震慑", "unconscious": "昏迷", "dead": "死亡",
}

_ROLL_LABELS = {
    "counterspell_save": "反制法术豁免", "spirit_guardians_save": "灵体守卫豁免",
    "spirit_guardians_damage": "灵体守卫伤害", "life_drain_save": "生命汲取豁免",
    "ghoul_paralysis_save": "食尸鬼麻痹豁免",
    "mastery_topple_save": "武器绊倒豁免",
    "hypnotic_pattern_save": "催眠图纹豁免", "cunning_strike_save": "诡诈打击豁免",
    "lightning_bolt_damage": "闪电束伤害", "lightning_bolt_save": "闪电束豁免",
    "spike_growth_damage": "荆棘丛生伤害", "wand_exhaustion": "魔杖耗尽检定", "wand_recharged": "魔杖破晓回充",
    "fireball_damage": "火球术伤害", "fireball_save": "火球术豁免", "dispel_magic": "解除魔法检定",
    "stunning_strike_save": "震慑击豁免", "sear_undead": "灼烧不死",
    "initiative": "先攻", "attack_hit": "攻击", "attack_missed": "攻击",
    "saving_throw": "豁免", "concentration_save": "专注豁免", "ability_check": "属性检定",
    "damage": "伤害", "healed": "治疗", "death_save": "死亡豁免", "short_rest_healing": "生命骰",
    "grease_save": "油腻术豁免", "turn_undead_save": "驱散不死豁免",
    "undead_fortitude_save": "不死韧性豁免",
    "hide_check": "隐匿检定", "sneak_attack": "偷袭伤害", "lockpick_check": "撬锁检定",
    "search_check": "察觉搜查", "disarm_trap": "解除陷阱", "trap_save": "陷阱豁免",
    "web_save": "蛛网豁免", "web_escape": "挣脱蛛网", "ember_damage": "炉渣灼伤",
    "entangle_save": "纠缠豁免", "escape_entangle": "挣脱纠缠",
    "hunters_mark_damage": "猎人印记伤害", "colossus_slayer": "巨像杀手伤害",
    "hex_damage": "脆弱诅咒", "hellish_rebuke_save": "炼狱叱喝豁免",
    "open_hand_save": "散打技法", "deflect_attacks": "拨挡攻击", "redirect_save": "反制偏转",
    "burning_hands_save": "燃烧之手豁免", "burning_hands_damage": "燃烧之手伤害",
    "cutting_words_attack": "尖刻嘲弄", "cutting_words_damage": "尖刻嘲弄",
    "vicious_mockery_save": "恶言相加豁免", "faerie_fire_save": "妖火豁免",
    "shatter_save": "粉碎音波豁免", "shatter_damage": "粉碎音波伤害",
    "lands_aid_damage": "大地之助伤害", "lands_aid_save": "大地之助豁免", "lands_aid_heal": "大地之助治疗",
    "thunderwave_damage": "雷鸣波伤害", "thunderwave_save": "雷鸣波豁免",
    "moonbeam_damage": "月华之光伤害", "moonbeam_save": "月华之光豁免",
    "frenzy": "狂乱伤害", "divine_smite": "至圣斩伤害",
    "shove_save": "推撞豁免", "grapple_save": "擒抱豁免", "escape_grapple": "挣脱擒抱",
    "hand_check_failed": "法师之手检定", "hand_open": "法师之手检定", "hand_lift": "法师之手检定",
    "hand_pull": "法师之手检定", "stabilize_check": "稳定伤势",
}


def _distance(origin, target):
    if origin is None or target is None:
        return {"distance_ft": None}
    distance = distance_ft(origin, target)
    return {"distance_ft": distance, "distance_band": "melee" if distance <= 5 else "near" if distance <= 30 else "far"}


def project_pending(state, player_id):
    pending = state.get("pending")
    if pending is None or pending["kind"] == "awaiting_ruling" or pending["responder_id"] != player_id:
        return None
    return {
        "pending_id": pending["pending_id"], "kind": pending["kind"], "responder_id": player_id,
        "prompt": pending["prompt"],
        "options": [{key: opt[key] for key in ("option_id", "label", "command_kind")} for opt in pending["options"]],
    }


_CELLAR_OBJECTIVE = {
    "door_id": "vault_door",
    "sanctum_zone": "altar_vault",
    "first_encounter_id": "cellar_scouts",
    "second_encounter_id": "altar_guardian",
    "guardian_ids": ("vault_skeleton",),
    "victory_label": "已取得封印羊皮纸，遗迹地窖通关",
    "stages": {
        "defeat_guardian": {"id": "defeat_altar_guardian", "label": "击败祭坛骸骨守卫"},
        "claim_relic": {"id": "claim_sealed_scroll", "label": "进入祭坛密室取走封印羊皮纸"},
        "open_door": {"id": "open_vault_door", "label": "祭坛石门已解锁，推开石门进入密室"},
        "unlock_door": {"id": "unlock_vault_door", "label": "斥候已清场，拨动铁栏拉杆或用铜钥匙解锁祭坛石门"},
        "unlock_door_thieves": {"id": "unlock_vault_door",
                                "label": "斥候已清场，拨动铁栏拉杆、用铜钥匙开锁，或用盗贼工具撬开祭坛石门"},
        "initial": {"id": "clear_or_bypass_scouts", "label": "应对地窖斥候，寻找开启北侧祭坛石门的机关或钥匙"},
    },
}

_OBJECTIVE_LABELS = {
    "defeat_guardian": "击败守卫", "claim_relic": "取得圣物", "open_door": "推开已解锁的门",
    "unlock_door": "解锁密室的门", "initial": "探索当前区域，寻找进入密室的方法",
}


def project_objective(state, player_id):
    if (state.get("ending") or {}).get("outcome") == "defeat":
        return {"id": "defeat", "kind": "defeat", "status": "failed", "label": state["ending"]["title"]}
    victory = state.get("victory")
    if not victory:
        return None
    authored = (state.get("meta") or {}).get("objective_spec")
    spec = authored or _CELLAR_OBJECTIVE
    metadata = {"door_id": spec.get("door_id"), "sanctum_zone": spec.get("sanctum_zone"),
                "relic_id": spec.get("relic_id", victory["relic_object_id"])}
    if state.get("ending"):
        return {"id": "victory", "kind": "victory", "label": spec.get("victory_label", "冒险完成"),
                "status": "completed", **metadata}

    actors = state["actors"]
    zone = actors[player_id].get("zone")
    current = state.get("encounter") or {}
    door = next((edge for edge in state["grid"].get("edges", ()) if edge["id"] == metadata["door_id"]), {})
    first_id = spec.get("first_encounter_id")
    second_id = spec.get("second_encounter_id", victory["require_encounter_cleared"])
    default_roster = () if authored else ("goblin_1", "goblin_2")
    first_roster = set(state.get("encounters", {}).get(first_id, {}).get("roster", default_roster)) - {player_id}
    if encounters.companion(state) is not None:
        first_roster = encounters.hostile_roster(state, first_roster)
    guardian_present = any(
        guardian in actors and actors[guardian].get("zone") == zone and encounters.in_play(actors[guardian])
        for guardian in spec.get("guardian_ids", ())
    )
    if (second_id is not None and current.get("template_id") == second_id) or guardian_present:
        kind = "defeat_guardian"
    elif (zone is not None and zone == metadata["sanctum_zone"]) or (door and not door["locked"] and not door["closed"]):
        kind = "claim_relic"
    elif door and not door["locked"]:
        kind = "open_door"
    elif (first_id is not None and encounters.cleared(state, first_id)) or (first_roster and (
        not encounters.undefeated_hostiles(state, first_roster) if encounters.companion(state) is not None
        else all(actor in actors and not encounters.in_play(actors[actor]) for actor in first_roster)
    )):
        kind = "unlock_door"
    else:
        kind = "initial"

    stages = spec.get("stages", {})
    stage = stages.get(kind, {})
    tools = state["objects"].get("thieves_tools", {})
    if kind == "unlock_door" and tools.get("holder") == player_id and not tools.get("spent"):
        stage = stages.get("unlock_door_thieves", stage)
    return {"id": stage.get("id", kind), "kind": kind, "label": stage.get("label", _OBJECTIVE_LABELS[kind]),
            "status": "active", **metadata}


_SIDES = {(0, 1): "n", (0, -1): "s", (1, 0): "e", (-1, 0): "w"}


def _visible_barriers(state, grid, origin, visible):
    barriers = []
    for a, b in sorted(grid.walls):
        if a not in visible:
            a, b = b, a
        if a in visible:
            side = _SIDES.get((b[0] - a[0], b[1] - a[1]))
            if side:
                barriers.append({"pos": list(a), "side": side, "kind": "wall", "state": "solid"})

    for barrier in state["grid"].get("edges", ()):
        if barrier["kind"] not in ("door", "grate") or barrier.get("hidden"):
            continue
        override = state["objects"].get(barrier["id"], {})
        if override.get("hidden"):
            continue
        closed = override.get("closed", barrier.get("closed"))
        locked = override.get("locked", barrier.get("locked"))
        barrier_cells = [position(raw) for raw in barrier["cells"]]
        grate_side = None
        if barrier["kind"] == "grate" and len(barrier_cells) > 1:
            xs = {c[0] for c in barrier_cells}
            ys = {c[1] for c in barrier_cells}
            if len(ys) == 1:
                gy = next(iter(ys))
                grate_side = "n" if origin[1] <= gy else "s"
            elif len(xs) == 1:
                gx = next(iter(xs))
                grate_side = "e" if origin[0] <= gx else "w"
        for cell in barrier_cells:
            if not visible_surface(state, grid, state.get("player_id", "pc"), cell):
                continue
            if grate_side and cell in visible:
                # A visible grate cell is its own anchor, even if adjacent tiles are occluded.
                face, side = cell, grate_side
            else:
                neighbors = sorted(
                    (adjacent in grid.movement_blocked, distance_ft(origin, adjacent), adjacent, side)
                    for (dx, dy), side in _SIDES.items()
                    if (adjacent := (cell[0] - dx, cell[1] - dy)) in visible
                    and grid._open(adjacent, cell)
                )
                if not neighbors:
                    continue
                _, _, near, side = neighbors[0]
                face = cell if barrier["kind"] == "grate" and cell in visible else near
            barriers.append({
                "pos": list(face), "side": side, "kind": barrier["kind"], "id": barrier["id"],
                "name": barrier.get("name", barrier["id"]),
                "state": "locked" if locked else "closed" if closed else "open",
            })
    return barriers


def _public_walk_costs(state, player_id, grid, origin, visible, fog_front, *, spatial_only=False):
    if origin is None or not spatial_only and (state.get("pending") or state.get("ending")
                                               or not is_active(state, player_id)
                                               or effective_speed(state, player_id) <= 0):
        return {}
    companion = encounters.companion(state)
    occupied = {position(row["pos"]) for key, row in state["actors"].items()
                if key != player_id and row.get("pos") is not None and encounters.in_play(row)
                and actor_visible(state, grid, player_id, key)}
    friendly = ({position(companion["pos"])} if companion and companion.get("pos") is not None
                and not companion.get("dead") and actor_visible(state, grid, player_id, "ally") else set())
    # Fog tiles can be entered but cannot reveal a route or a hidden Grease area behind the fog face.
    public_grid = TacticalGrid(state["grid"], objects=state["objects"])
    public_grid.difficult.update(grid.difficult.intersection(visible))
    allowance = (max(0, state["actors"][player_id]["resources"]["movement_ft"])
                 if not spatial_only and state["mode"] == "turn_based" else None)
    costs, _ = public_grid.walk_costs(origin, occupied=occupied - friendly, allowed=visible | fog_front,
                                      terminal=fog_front, max_cost=allowance, extra_ft=crawl_cost(state, player_id))
    costs.pop(origin, None)
    for cell in friendly:
        costs.pop(cell, None)
    return costs


def public_connections(state, player_id=None, rules=DEFAULT_RULES):
    """Reachable, confirmed entrances without joining the companion's view."""
    player_id = player_id or state["player_id"]
    player = state["actors"][player_id]
    if player.get("pos") is None:
        return []
    grid = tactical_grid(state)
    origin = position(player["pos"])
    visible = {cell for cell in grid.cells if known_footing(state, grid, player_id, cell)}
    costs = _public_walk_costs(state, player_id, grid, origin, visible, set(), spatial_only=True)
    return [{"id": key, "name": zone.get("name", key)} for key, zone in state["zones"].items()
            if key != player.get("zone") and zone.get("bounds") and any(
                all(lo <= value <= hi for value, (lo, hi) in zip(cell, zip(*zone["bounds"]))) for cell in costs
            )]


def _area_anchor_ok(footprint, grid, origin, anchor, range_ft):
    try:
        return bool(footprint(grid, origin, anchor, range_ft))
    except IllegalCommand:
        return False


def _hand_liftable(state, player_id, target, rules):
    from .adjudicator import Refused

    module = _optional_rules("mage_hand")
    spell = rules.spells.get("mage_hand")
    actor = state["actors"][player_id]
    service = _HandServices(rules)
    if (module is None or spell is None or "mage_hand" not in actor.get("spells", ()) or not actor.get("zone")
            or not service.magic_action_available(state, player_id)):
        return False
    hand_id = f"mage_hand:{player_id}"
    hand = state["summons"].get(hand_id)
    try:
        held = module._held(state, hand_id)
        if held:
            return False
        dest, obj = module._destination(state, {"action": "lift", "target": target}, held)
        check = obj.get("hand_check")
        check_ids = check.values() if isinstance(check, dict) else (check,)
        if check is not None and not any(
            isinstance(check_id, str) and (row := state.get("checks", {}).get(check_id))
            and row.get("actor_id") == player_id and row.get("kind") == "ability_check" and not row.get("cost")
            for check_id in check_ids
        ):
            return False
        if distance_ft(actor["pos"], dest) > module.RANGE_FT:
            return False
        if hand is None:
            return (spell_available(state, player_id, "mage_hand", spell, 0)
                    and service.clear_path(state, actor["pos"], dest))
        if (hand["owner"] != player_id or hand["kind"] != "mage_hand" or hand["id"] != hand_id
                or state["turn_id"] <= hand["created_turn"] or state["clock_sec"] >= hand["expires_at_sec"]
                or distance_ft(actor["pos"], hand["pos"]) > module.RANGE_FT):
            return False
        cost = service.route_ft(state, hand["pos"], dest, actor["pos"], module.RANGE_FT)
        return cost is not None and cost <= module.RANGE_FT
    except (Refused, ValueError, TypeError, KeyError):
        return False


def _spirit_options(state, player_id, grid, visible):
    summon = state["summons"].get(f"spiritual_weapon:{player_id}")
    if spiritual_weapon_refusal(state, player_id, summon) is not None:
        return set(), set()
    start = position(summon["pos"])
    if start not in visible:
        return set(), set()
    actors = state["actors"]
    public_positions = {key: position(row["pos"]) for key, row in actors.items()
                        if row.get("pos") is not None and not row.get("dead")
                        and actor_visible(state, grid, player_id, key)}
    occupied = set(public_positions.values())
    costs, _ = grid.walk_costs(start, occupied=occupied, allowed=visible,
                               max_cost=SPIRITUAL_WEAPON_MOVE_FT, flying=True)
    moves = set(costs) - {start}
    charmed_by = actors[player_id].get("charmed_by", ())
    targets = {key for key, dest in public_positions.items()
               if key != player_id and key not in charmed_by and encounters.in_play(actors[key])
               and "dead" not in conditions_for(state, key)
               and any(spiritual_reaches(grid, cell, dest) for cell in costs)}
    return moves, targets


def _drained_hp_fields(state, actor):
    if m24_enabled(state) and (reduction := actor.get("max_hp_reduction", 0)) > 0:
        return {"max_hp_reduction": reduction, "normal_max_hp": actor["normal_max_hp"]}
    return {}


def _companion_vitals(state):
    row = state["actors"]["ally"]
    conditions = conditions_for(state, "ally")
    dying = row["hp"] == 0 and not row.get("stable") and "dead" not in conditions
    return {
        "hp": row["hp"], "max_hp": row["max_hp"], "temp_hp": row.get("temp_hp", 0),
        "ac": armor_class(state, "ally"), "stable": bool(row.get("stable")), "dead": "dead" in conditions,
        **_drained_hp_fields(state, row),
        "death_save_tally": ({"successes": row.get("death_successes", 0), "failures": row.get("death_failures", 0)}
                             if dying else None),
    }


def _inspiration_fields(state, player_id, grid):
    die = received_inspiration(state, "ally")
    if not grid.lighting_enabled and die is None and not tier_two(state, player_id, "bard"):
        return {}
    effect = state["effects"].get(die)
    held = ({"die": effect["die"], "remaining_sec": effect["expires_at_sec"] - state["clock_sec"]}
            if effect is not None else None)
    return {"bardic_inspiration": held,
            "can_grant_bardic_inspiration": inspiration_refusal(state, grid, player_id, "ally") is None}


def _m25_can_cast(state, player, rules, spell_id):
    spell = rules.spells.get(spell_id)
    return (m25_enabled(state) and not state.get("pending") and not state.get("ending")
            and is_active(state, player) and spell is not None and spell.executable
            and any(spell_available(state, player, spell_id, spell, slot) for slot in range(3, 10)))


def _m25_token_fields(state, player, grid, target, rules, *, ready):
    if not m25_enabled(state):
        return {}
    fields = {}
    if effect_key(state, target, "hypnotic_pattern"):
        fields["hypnotized"] = True
        if ready and shake_awake_refusal(state, grid, player, target) is None:
            fields["can_shake_awake"] = True
    if target in (player, "ally") and _m25_can_cast(state, player, rules, "haste"):
        if haste_target_refusal(state, grid, player, target) is None:
            fields["can_haste"] = True
    if (target == "ally" and _m25_can_cast(state, player, rules, "revivify")
            and revivify_target_refusal(state, grid, player, target) is None):
        fields["can_revivify"] = True
    return fields


def _m26_can_cast(state, player, rules, spell_id):
    spell = rules.spells.get(spell_id)
    return (m26_enabled(state) and not state.get("pending") and not state.get("ending") and is_active(state, player)
            and spell is not None and any(spell_available(state, player, spell_id, spell, rank)
                                          for rank in range(spell.level, 6)))


def _m26_actor_fields(state, actor, *, include_silence=False, include_duration=True):
    fields = {}
    if include_silence and actor_silenced(state, actor):
        fields["silenced"] = True
    if effect := aid_effect(state, actor):
        fields["aid_bonus"] = effect["bonus"]
        if include_duration:
            fields["aid_remaining_sec"] = effect["expires_at_sec"] - state["clock_sec"]
    return fields


def _m27_token_fields(state, actor, viewer):
    if not m27_enabled(state):
        return {}
    statuses = {
        "weapon_sap": "sapped", "weapon_slow": "weapon_slowed", "weapon_vex": "vexed",
    }
    return {field: True for kind, field in statuses.items() if any(
        state["effects"][key].get("publicly_applied") for key in mastery_marks(
            state, kind, actor, source=viewer if kind == "weapon_vex" else None
        )
    )}


def _companion_fields(state, player_id, grid, rules):
    if (ally := encounters.companion(state)) is None:
        return {}
    visible = bool(actor_visible(state, grid, player_id, "ally"))
    companion_id = state["companion_id"]
    companion = {
        "id": "ally", "companion_id": companion_id, "name": ally.get("name", "ally"),
        "class_id": ally.get("class_id", companion_id), "class_name": ally.get("class_name", companion_id),
        "visible": visible,
    }
    if ally.get("role_label"):
        companion["role_label"] = ally["role_label"]
    if grid.lighting_enabled or "companion_stance" in state:
        companion.update(stance=state.get("companion_stance", "balanced"),
                         can_change_stance=companion_stance_refusal(state, player_id) is None)
    if visible:
        companion.update(_inspiration_fields(state, player_id, grid))
        companion.update(_m26_actor_fields(state, "ally", include_silence=True))
        if m25_enabled(state):
            for key in ("haste", "haste_lethargy"):
                if effect_key(state, "ally", key):
                    companion["hasted" if key == "haste" else key] = True
            ready = not (state.get("pending") or state.get("ending")) and is_active(state, player_id)
            flags = _m25_token_fields(state, player_id, grid, "ally", rules, ready=ready)
            if flags.pop("hypnotized", False):
                companion["charmed_hypnotic"] = True
            flags.pop("can_haste", None)
            companion.update(flags)
        if m24_enabled(state) and ally.get("level", 1) >= 4:
            companion["level"] = ally["level"]
        zone = state["zones"].get(ally.get("zone"), {})
        if "name" in zone:
            companion["zone_name"] = zone["name"]
        limits = ally.get("max_slots", ally["slots"])
        companion.update(
            **_companion_vitals(state), speed_ft=effective_speed(state, "ally"),
            conditions=sorted(conditions_for(state, "ally")),
            spell_slots={rank: {"current": ally["slots"].get(rank, 0), "max": limits.get(rank, 0)}
                         for rank in sorted(limits.keys() | ally["slots"].keys(), key=int)},
            features=[{"id": key, "name": pool["name"], "uses": pool["uses"], "max_uses": pool["max_uses"]}
                      for key, pool in ally.get("features", {}).items()
                      if isinstance(pool, dict) and {"name", "uses", "max_uses"} <= pool.keys()],
        )
    view = {"companion": companion, "can_advance_rescue": rescue_refusal(state, player_id) is None}
    if "can_change_stance" in companion:
        view["can_change_companion_stance"] = companion["can_change_stance"]
    if grid.lighting_enabled or "can_grant_bardic_inspiration" in companion:
        view["can_grant_bardic_inspiration"] = companion.get("can_grant_bardic_inspiration", False)
    return view


def _companion_token_fields(state, player_id, grid, target, ready, rules):
    actor = state["actors"][player_id]
    row = state["actors"][target]
    if row.get("team") == "hostile":
        return {"can_help": ready and help_refusal(state, grid, player_id, target) is None,
                "helped": effect_key(state, target, "helped") is not None}
    if target != "ally":
        return {}
    restorable = sorted(restorable_conditions(state, target))
    fields = {
        "can_stabilize": ready and stabilize_refusal(state, grid, player_id, target) is None,
        "restorable_conditions": restorable,
        "shield_of_faith": effect_key(state, target, "shield_of_faith") is not None,
        "longstrider": longstrider_effect(state, target) is not None,
        **_inspiration_fields(state, player_id, grid),
    }
    if not ready or conditions_for(state, player_id) & _NO_ACTION:
        return fields
    for spell_id in ("healing_word", "cure_wounds", "lesser_restoration", "shield_of_faith", "longstrider"):
        spell = rules.spells.get(spell_id)
        if (not spell or not spell.executable
                or spell_id in ("healing_word", "cure_wounds") and row["hp"] >= row["max_hp"]
                or spell_id == "lesser_restoration" and not restorable
                or support_target_refusal(state, grid, player_id, target, spell_id, spell)):
            continue
        slots = [slot for slot in range(spell.level, 10) if spell_available(state, player_id, spell_id, spell, slot)]
        if slots:
            fields[f"{spell_id}_slots"] = slots
            if spell_id == "longstrider" and not support_target_refusal(
                state, grid, player_id, player_id, spell_id, spell
            ):
                fields["longstrider_both_slots"] = [slot for slot in slots if slot >= 2]
    if actor["resources"]["bonus"] and not party_target_refusal(state, grid, player_id, target, reach=5):
        fields["lay_on_hands_max"] = lay_on_hands_points(state, player_id, target, "heal")
        fields["can_lay_on_hands_cure"] = bool(lay_on_hands_points(state, player_id, target, "cure_poison"))
    return fields


def project_tactical_map(state, player_id, grid, rules=DEFAULT_RULES):
    """Project visible tiles and public command eligibility without changing the state."""
    if m26_enabled(state):
        grid = tactical_grid(state, observer=player_id)
    player = state["actors"][player_id]
    origin = position(player["pos"]) if player.get("pos") is not None else None
    sighted = origin is not None and "blinded" not in conditions_for(state, player_id)
    visible = {cell for cell in grid.cells if visible_cell(state, grid, player_id, cell)} if sighted else set()
    fog_front = grid.visible_fog_front(origin) if sighted else set()
    if grid.lighting_enabled and sighted:
        fog_front = {cell for cell in fog_front
                     if grid.effective_light(origin, cell, player.get("darkvision_ft", 0)) != "dark"}
    ice = set(map(position, state["grid"].get("ice_cells", ()))) if grid.lighting_enabled else set()
    if origin in grid.obscured:
        fog_front.add(origin)
    # Keep sensed creature cells clickable without disclosing the terrain,
    # objects or undiscovered traps behind heavy obscurement.
    sensed = {position(row["pos"]) for key, row in state["actors"].items()
              if key != player_id and (player.get("wild_shape_form") or grid.lighting_enabled)
              and blindsight_reaches(state, grid, player_id, origin, row.get("pos"))}
    footing = visible
    if grid.lighting_enabled and player.get("blindsight_ft"):
        footing = {cell for cell in grid.cells if known_footing(state, grid, player_id, cell)}
        sensed.update(footing - visible)
    actor_cells = visible | sensed
    rendered = actor_cells | fog_front
    static_difficult = set(map(position, state["grid"].get("difficult", ())))
    walking = _public_walk_costs(state, player_id, grid, origin, footing, set() if grid.lighting_enabled else fog_front)
    ready = not (state.get("pending") or state.get("ending")) and is_active(state, player_id)
    tier = tier_two(state, player_id)
    fireball = rules.spells.get("fireball")
    dispel = rules.spells.get("dispel_magic")
    fireball_available = tier and ready and fireball and any(
        spell_available(state, player_id, "fireball", fireball, slot) for slot in range(3, 10)
    )
    dispel_available = tier and ready and dispel and any(
        spell_available(state, player_id, "dispel_magic", dispel, slot) for slot in range(3, 10)
    )

    def dispel_fields(key, effect):
        if tier and (handle := dispel_effect_handle(state, grid, player_id, key, effect)):
            return {"effect_id": handle, "dispel_ok": bool(dispel_available)}
        return {}

    spirit_moves, spirit_targets = _spirit_options(state, player_id, grid, visible) if ready else (set(), set())
    area_spells = ((spell_id, footprint) for spell_id, footprint in
                   (("grease", grease_footprint), ("web", web_footprint), ("entangle", web_footprint)))
    prepared_areas = [(spell_id, footprint, spell.range_ft) for spell_id, footprint in area_spells
                      if (spell := rules.spells.get(spell_id)) and spell.executable and ready and origin is not None
                      and any(spell_available(state, player_id, spell_id, spell, slot)
                              for slot in range(spell.level, 10))]
    fire_bolt = rules.spells.get("fire_bolt")
    can_fire_bolt = ready and fire_bolt and fire_bolt.executable and spell_available(
        state, player_id, "fire_bolt", fire_bolt, 0,
    )
    fog_cloud = rules.spells.get("fog_cloud")
    can_cast_fog = (ready and fog_cloud is not None and fog_cloud.executable
                    and any(spell_available(state, player_id, "fog_cloud", fog_cloud, slot) for slot in (1, 2)))
    bard_areas = [(spell_id, spell.range_ft) for spell_id in ("faerie_fire", "shatter")
                  if ready and (spell := rules.spells.get(spell_id)) and spell.executable
                  and (spell_id != "faerie_fire" or player.get("concentration") not in state["effects"])
                  and any(spell_available(state, player_id, spell_id, spell, slot)
                          for slot in range(spell.level, 3))]
    mockery = rules.spells.get("vicious_mockery")
    knows_mockery = mockery and mockery.executable and "vicious_mockery" in player.get("spells", ())
    can_cast_mockery = ready and knows_mockery and spell_available(state, player_id, "vicious_mockery", mockery, 0)
    can_aid = ready and druid_feature_refusal(state, grid, player_id, "lands_aid") is None
    ally = encounters.companion(state)
    aid_ally = (position(ally["pos"]) if ally and can_aid
                and party_target_refusal(state, grid, player_id, "ally") is None else None)
    beam = owned_effect(state, player_id, "moonbeam")
    can_move_beam = ready and moonbeam_move_available(state, player_id, beam)
    moonbeam_spell = rules.spells.get("moonbeam")
    can_place_beam = (ready and moonbeam_spell and moonbeam_spell.executable
                      and player.get("concentration") not in state["effects"]
                      and spell_available(state, player_id, "moonbeam", moonbeam_spell, 2))
    wave = rules.spells.get("thunderwave")
    wave_cells = set()
    if (ready and origin is not None and wave and wave.executable
            and any(spell_available(state, player_id, "thunderwave", wave, slot) for slot in (1, 2))):
        wave_cells = {cell for direction in ("n", "e", "s", "w") for cell in grid.forward_cube_cells(origin, direction)}
    pattern_available = _m25_can_cast(state, player_id, rules, "hypnotic_pattern")
    lightning = _m26_can_cast(state, player_id, rules, "lightning_bolt")
    m26_areas = {spell_id: rules.spells[spell_id] for spell_id in ("silence", "spike_growth")
                 if _m26_can_cast(state, player_id, rules, spell_id)}
    shift_cells = (half_speed_paths(state, grid, player_id)
                   if tactical_shift_refusal(state, grid, player_id) is None else {})
    new_areas = []
    if can_aid:
        new_areas.append(("lands_aid_ok", origin, 60, 10))
    if can_place_beam:
        new_areas.append(("moonbeam_ok", origin, 120, 5))
    if can_move_beam:
        new_areas.append(("moonbeam_move_ok", position(beam["pos"]), 60, 5))
    cells = []
    for cell in sorted(rendered):
        row = {"pos": list(cell), "visibility": "visible",
               "difficult": cell in (grid.difficult if cell in visible else static_difficult),
               "obscured": cell in fog_front or cell in sensed - visible,
               "reachable": cell in walking, "spirit_move_ok": cell in spirit_moves,
               "grease_ok": False, "web_ok": False, "entangle_ok": False, "web_ignitable": False}
        if grid.lighting_enabled:
            row["light"] = grid.effective_light(origin, cell, player.get("darkvision_ft", 0))
            if cell in ice and cell in visible:
                row["terrain"] = "ice"
        if cell in visible:
            if cell in grid.cover:
                row["cover_bonus"] = grid.cover[cell]
            if cell in grid.hazards:
                row["hazard"] = grid.hazards[cell]
        for spell_id, footprint, reach in prepared_areas:
            if spell_id == "grease" or cell in visible:
                row[f"{spell_id}_ok"] = _area_anchor_ok(footprint, grid, origin, cell, reach)
        if can_fire_bolt and cell in visible:
            row["web_ignitable"] = web_ignitable(state, grid, player_id, cell, fire_bolt.range_ft)
        if can_cast_fog:
            row["fog_cloud_ok"] = fog_cloud_anchor_ok(grid, origin, cell, fog_cloud.range_ft)
        for spell_id, reach in bard_areas:
            try:
                row[f"{spell_id}_ok"] = bool(bard_area(grid, origin, cell, spell_id, reach))
            except IllegalCommand:
                row[f"{spell_id}_ok"] = False
        for flag, anchor, reach, radius in new_areas:
            if flag == "moonbeam_move_ok" and anchor == cell:
                row[flag] = False
                continue
            try:
                footprint = druid_area(grid, anchor, cell, reach, radius)
                row[flag] = bool(footprint)
                if flag == "lands_aid_ok" and aid_ally is not None:
                    row["lands_aid_ally_ok"] = aid_ally in footprint
            except IllegalCommand:
                row[flag] = False
        if fireball_available and cell in visible:
            row["fireball_ok"] = fireball_anchor_ok(state, grid, player_id, cell)
        if pattern_available and cell in visible:
            row["hypnotic_pattern_ok"] = hypnotic_pattern_anchor_ok(state, grid, player_id, cell)
        if cell in visible:
            if lightning and line_direction(origin, cell):
                row["lightning_bolt_ok"] = True
            for spell_id, spell in m26_areas.items():
                if m26_area_anchor_ok(state, grid, player_id, cell, spell):
                    row[f"{spell_id}_ok"] = True
        if cell in shift_cells:
            row["tactical_shift_ok"] = True
        cells.append(row)
    if origin is not None and origin not in rendered:
        cells.append({"pos": list(origin), "visibility": "seen", "difficult": False, "obscured": False,
                      "reachable": False, "grease_ok": False, "spirit_move_ok": False,
                      "web_ok": False, "entangle_ok": False, "web_ignitable": False,
                      **({"light": grid.effective_light(origin, origin, player.get("darkvision_ft", 0))}
                         if grid.lighting_enabled else {}),
                      **({"lands_aid_ok": True} if can_aid and origin in grid.cells
                         and grid.has_clear_path(origin, origin) else {}),
                      **({"lands_aid_ally_ok": aid_ally in grid.circle_cells(origin, 10)}
                         if aid_ally is not None else {})})
    barriers = _visible_barriers(state, grid, origin, visible) if visible else []
    has_burning_hands = "burning_hands" in player.get("spells", ())

    def in_view(row):
        return row.get("pos") is not None and position(row["pos"]) in visible

    def concentration_view(row):
        effect = state["effects"].get(row.get("concentration"))
        if effect is None:
            return None
        spell = rules.spells.get(effect["kind"])
        return {"spell_id": effect["kind"], "spell_name": spell.zh if spell else effect["kind"]}

    tokens = [
        {"id": key, "pos": list(row["pos"]), "kind": "pc" if key == player_id else
         "hostile" if row.get("team") == "hostile" else "ally", "label": row.get("name", key),
         "hp": row["hp"], "max_hp": row["max_hp"], "prone": "prone" in conditions_for(state, key),
         "grappled": "grappled" in conditions_for(state, key), "spirit_attack_ok": key in spirit_targets,
         "restrained": "restrained" in conditions_for(state, key),
         **({"burning_hands_ok": (key != player_id and row.get("team") == "hostile"
                                 and encounters.in_play(row) and origin is not None
                                 and (direction := compass_direction(origin, row["pos"])) is not None
                                 and position(row["pos"]) in grid.cone_cover(origin, direction, 15))}
            if has_burning_hands else {}),
         **({"faerie_fire": True} if effect_key(state, key, "faerie_fire") is not None else {}),
         **({"starry_wisp_lit": True} if effect_key(state, key, "starry_wisp") is not None else {}),
         **({"ray_of_frost_slowed": True} if effect_key(state, key, "ray_of_frost") is not None else {}),
         **({"thunderwave_ok": True} if key != player_id and row.get("team") == "hostile"
            and encounters.in_play(row) and position(row["pos"]) in wave_cells else {}),
         **({"vicious_mockery_disadvantage": True} if effect_key(state, key, "vicious_mockery") is not None else {}),
         **({"vicious_mockery_ok": bool(can_cast_mockery and row.get("team") == "hostile"
                                       and encounters.in_play(row) and key not in player.get("charmed_by", ())
                                       and vicious_mockery_target_refusal(state, grid, player_id, key, mockery) is None)}
            if knows_mockery else {}),
         **({**_companion_vitals(state), "unconscious": "unconscious" in conditions_for(state, key)}
            if ally is not None and key == "ally" else {}),
         **({"concentration": concentration_view(row)} if grid.lighting_enabled and row.get("team") == "hostile" else {}),
         **(_companion_token_fields(state, player_id, grid, key, ready, rules) if ally is not None else {}),
         **_m25_token_fields(state, player_id, grid, key, rules, ready=ready),
         **_m26_actor_fields(state, key, include_silence=True, include_duration=False),
         **_m27_token_fields(state, key, player_id),
         **({"dispel_ok": dispel_target_ok(state, grid, player_id, key)} if dispel_available else {})}
        for key, row in sorted(state["actors"].items())
        if (key == player_id and origin is not None)
        or (row.get("pos") is not None and position(row["pos"]) in actor_cells
            and actor_visible(state, grid, player_id, key))
    ]
    tokens.extend(
        {"id": key, "pos": list(row["pos"]), "kind": "object", "label": row.get("name", key),
         "hand_liftable": ready and _hand_liftable(state, player_id, key, rules),
         **({"object_kind": "magic_item", "equipment_id": row["equipment_id"], "requires_attunement": False}
            if m27_enabled(state) and row.get("equipment_id") in M27_MAGIC_WEAPONS else {}),
         **({"object_kind": "magic_item", "equipment_id": "mace_plus_1", "requires_attunement": False}
            if m23_enabled(state) and row.get("equipment_id") == "mace_plus_1" else {}),
         **({"object_kind": "magic_item", "equipment_id": "wand_of_magic_missiles", "requires_attunement": False}
            if m26_enabled(state) and row.get("equipment_id") == "wand_of_magic_missiles" else {}),
         **({"object_kind": "magic_item", "equipment_id": "shield_plus_1", "requires_attunement": False}
            if m24_enabled(state) and row.get("equipment_id") == "shield_plus_1" else {}),
         **({"object_kind": "brazier", "lit": bool(row.get("lit")),
             "light_ok": ready and brazier_refusal(state, grid, player_id, key, "light", rules) is None,
             "extinguish_ok": ready and brazier_refusal(state, grid, player_id, key, "extinguish", rules) is None,
             "fire_bolt_light_ok": ready and brazier_refusal(state, grid, player_id, key, "fire_bolt", rules) is None}
            if grid.lighting_enabled and row.get("kind") == "brazier" else {}),
         **({"object_kind": "potion" if row.get("equipment_id") == "potion_of_greater_healing" else "magic_item",
             "equipment_id": row.get("equipment_id"), "requires_attunement": row.get("requires_attunement") is True}
            if m22_enabled(state) and (row.get("equipment_id") in M22_MAGIC_ITEMS
                                       or m25_enabled(state) and row.get("equipment_id") == "ring_of_protection") else {})}
        for key, row in sorted(state["objects"].items())
        if in_view(row) and not row.get("hidden") and not row.get("spent") and not row.get("worn_by")
        and row.get("holder") in (None, row.get("zone"))
    )
    tokens.extend(
        {"id": key, "pos": list(row["pos"]), "kind": "summon",
         "label": row.get("name") or ("法师之手" if row["kind"] == "mage_hand" else "召唤物"),
         **({"dispel_ok": bool(dispel_available and dispel_effect_handle(
             state, grid, player_id, row["concentration"], state["effects"][row["concentration"]]
         ))} if tier and row.get("concentration") in state["effects"] else {})}
        for key, row in sorted(state["summons"].items())
        if in_view(row) and (row["owner"] == player_id or grid.lighting_enabled and row["kind"] == "spiritual_weapon"
                            and actor_visible(state, grid, player_id, row["owner"]))
    )
    tokens.extend(
        {"id": key, "pos": list(trap["pos"]), "kind": "trap", "label": trap["name"], "armed": trap["armed"],
         "trap_disarm_ok": ready and trap_disarm_refusal(state, grid, player_id, trap) is None}
        for key, trap in sorted(state.get("traps", {}).items()) if trap.get("discovered") and in_view(trap)
    )
    areas = []
    for effect_id, row in state["effects"].items():
        if row["kind"] == "spirit_guardians" and m24_enabled(state):
            covered = sorted(visible.intersection(spirit_guardians_cells(state, grid, row)))
            if covered:
                areas.append({"kind": "spirit_guardians", "cells": [list(cell) for cell in covered],
                              "remaining_sec": max(0, row["expires_at_sec"] - state["clock_sec"]),
                              **dispel_fields(effect_id, row)})
            continue
        if row["kind"] == "moonbeam":
            footprint = grid.circle_cells(row["pos"], 5)
            covered = sorted(visible.intersection(footprint))
            if covered:
                areas.append({"kind": "moonbeam", "cells": [list(cell) for cell in covered], **dispel_fields(effect_id, row),
                              "remaining_sec": max(0, row["expires_at_sec"] - state["clock_sec"])})
            continue
        if row["kind"] == "fog_cloud":
            covered = sorted(fog_front.intersection(map(position, row["cells"])))
            remaining = row["expires_at_sec"] - state["clock_sec"]
            if covered and remaining > 0:
                areas.append({"kind": "fog_cloud", "cells": [list(cell) for cell in covered], "remaining_sec": remaining,
                              **dispel_fields(effect_id, row)})
            continue
        if row["kind"] == "web":
            burning = {position(fire["pos"]): fire for fire in row.get("burning", {}).values()}
            intact = visible.intersection(map(position, row["cells"])) - burning.keys()
            if intact:
                areas.append({"kind": "web", "cells": [list(cell) for cell in sorted(intact)], **dispel_fields(effect_id, row),
                              "remaining_sec": row["expires_at_sec"] - state["clock_sec"]})
            for cell in sorted(visible.intersection(burning)):
                fire = burning[cell]
                area = {"kind": "burning_web", "cells": [list(cell)]}
                if state["mode"] != "turn_based" or "expires_at_turn_end" not in fire:
                    area["remaining_sec"] = max(0, fire["expires_at_sec"] - state["clock_sec"])
                areas.append(area)
            continue
        public_m26_area = (m26_enabled(state) and (
            row["kind"] == "silence" or row["kind"] == "spike_growth" and player_id in row["recognized_by"]
        ))
        if not public_m26_area and row["kind"] not in ("grease", "oil", "entangle"):
            continue
        remaining = row["expires_at_sec"] - state["clock_sec"] if "expires_at_sec" in row else None
        # Tactical burning oil persists until the owner's final turn ends, even if the round clock hits zero.
        if row["kind"] == "oil" and "expires_at_turn_end" in row:
            remaining = None
        footprint = [row["pos"]] if row["kind"] == "oil" else row.get("cells", ())
        covered = sorted(visible.intersection(map(position, footprint)))
        if covered and (remaining is None or remaining > 0):
            kind = "burning_oil" if row["kind"] == "oil" and "ignited_by" in row else row["kind"]
            area = {"kind": kind, "cells": [list(cell) for cell in covered], **dispel_fields(effect_id, row)}
            if remaining is not None:
                area["remaining_sec"] = remaining
            areas.append(area)
    return {"cell_ft": 5, "cells": cells, "barriers": barriers, "tokens": tokens, "areas": areas}


def _m22_fields(state, player, grid, rules):
    if not m22_enabled(state):
        return {}
    actor = state["actors"][player]
    class_id = advancement_class(actor)
    next_level = 5 if m23_enabled(state) and actor.get("level") == 4 else 4
    fields = {"can_level_up": level_up_refusal(state, grid, player, next_level) is None}
    if fields["can_level_up"] and next_level == 5:
        fields["level_up_info"] = {
            "target_level": 5, "hp_preview_base": level_four_hp_delta(actor, {}),
            "summary": "已公开解锁北门。可将熟练加值提升至+3并获得五级职业能力。",
        }
    elif fields["can_level_up"]:
        primary = PRIMARY_ABILITIES[class_id]
        labels = {"str": "力量", "dex": "敏捷", "con": "体质", "int": "智力", "wis": "感知", "cha": "魅力"}
        fields["level_up_info"] = {
            "target_level": 4, "primary_ability": primary, "primary_ability_label": labels[primary],
            "hp_preview_base": level_four_hp_delta(actor, {}), "feat_options": [
                {"id": key, **feat} for key, feat in LEVEL_FOUR_FEATS.items()
            ],
        }
    if feats := actor.get("feats"):
        fields["feats"] = [{"id": key, **LEVEL_FOUR_FEATS[key]} for key in feats if key in LEVEL_FOUR_FEATS]
    if actor.get("level", 1) in (4, 5):
        notes = {
            "barbarian": ["武器精通上限 3，本模组尚未启用武器精通。"],
            "fighter": ["武器精通上限 4，本模组尚未启用武器精通。"],
            "monk": ["轻身坠可减免 20 点坠落伤害，本模组暂无坠落场景。"],
            "cleric": ["牧师戏法目前可用圣火术。"],
            "druid": ["SRD 允许六种最高 CR ½ 的无飞行兽形，本模组开放狼与巨狼蛛。"],
            "paladin": ["本模组开放四种一环圣武士法术。"],
            "wizard": ["法术书扩充燃烧之手与粉碎音波，保留既有法术。"],
        }
        progression = {"class_level": actor["level"]}
        if class_id in LEVEL_FOUR_SPELL_CAPS:
            progression["cantrip_cap"], progression["prepared_cap"] = LEVEL_FOUR_SPELL_CAPS[class_id]
        if tier_two(state, player):
            if "prepared_cap" in progression:
                progression["prepared_cap"] += 2 if class_id in ("bard", "cleric", "druid", "sorcerer", "wizard") else 1
            notes.update(
                barbarian=["武器精通上限仍为 3，本模组暂未启用。"],
                monk=["本模组暂无坠落场景，轻身坠不在本切片内。"],
                fighter=["战术转移与武器精通不在本切片内。"],
                paladin=["忠实坐骑和奉献誓言五级常备法术不在本切片内。"],
                ranger=["准备上限为 6，本切片暂无新增二环游侠法术。"],
                rogue=["诡诈打击不在本切片内。"],
                warlock=["祈唤容量为 5，臭云术不在本切片内。"],
                sorcerer=["龙族常备恐惧术与飞行术不在本切片内。"],
                wizard=["短休记忆法术换备不在本切片内。"],
            )
        if m25_enabled(state) and tier_two(state, player):
            notes["fighter"] = ["回气时可以战术转移。武器精通未启用。"]
            notes["rogue"] = ["偷袭命中后可用诡诈打击绊倒或撤退。"]
        if m26_enabled(state) and tier_two(state, player):
            notes["ranger"] = ["五级新增二环法术沉默术、荆棘丛生与援助术。"]
            notes["paladin"] = ["五级新增二环法术援助术。"]
        if m27_enabled(state) and class_id in ("fighter", "barbarian"):
            cap = weapon_mastery_cap(state, player)
            notes[class_id] = [f"可精通 {cap} 种武器，长休可换备 1 种。"]
            if class_id == "fighter" and tier_two(state, player):
                notes[class_id].append("回气时可以战术转移。")
        if class_id in notes:
            progression["notes"] = notes[class_id]
        fields["progression"] = progression

    def item_view(oid, obj):
        equipment_id = obj.get("equipment_id", oid)
        return {
            "id": oid, "equipment_id": equipment_id, "name": obj["name"],
            "summary": rules.equipment.get(equipment_id, {}).get("summary", ""),
            "active": attuned_item_active(state, player, obj),
            **({"worn": obj.get("worn_by") == player} if obj.get("wearable") else {}),
        }

    items = []
    for oid, obj in state["objects"].items():
        weapon = weapon_instance(state, player, oid)
        shield = m24_enabled(state) and obj.get("equipment_id") == "shield_plus_1"
        ring = m25_enabled(state) and obj.get("equipment_id") == "ring_of_protection"
        wand = wand_instance(state, player, oid)
        if ((not weapon and not shield and not ring and not wand and obj.get("equipment_id") not in M22_MAGIC_ITEMS)
                or obj.get("holder") != player
                or obj.get("spent") or obj.get("hidden")):
            continue
        item = item_view(oid, obj)
        item.update(
            requires_attunement=obj.get("requires_attunement") is True, attuned=obj.get("attuned_to") == player,
            can_attune=attunement_refusal(state, grid, player, oid) is None,
            can_unattune=attunement_refusal(state, grid, player, oid, remove=True) is None,
        )
        if weapon:
            item.update(weapon_id=weapon["weapon_id"], weapon_instance_id=oid, active=True,
                        summary="武器命中和伤害各 +1。")
        if shield:
            item.update(shield=True, active=bool(worn_shield(state, player)),
                        can_equip=shield_equip_refusal(state, player, oid, equip=True) is None,
                        can_unequip=shield_equip_refusal(state, player, oid, equip=False) is None)
        if item["equipment_id"] == "potion_of_greater_healing":
            item["can_drink"] = potion_refusal(state, grid, player, oid, player, rules) is None
            item["can_feed_ally"] = potion_refusal(state, grid, player, oid, "ally", rules) is None
        if wand:
            item.update(wand=True, active=True, charges=wand["charges"], max_charges=wand["max_charges"],
                        can_use_wand=wand_refusal(state, player, oid) is None,
                        summary="消耗 1 至 3 点充能施放魔法飞弹。破晓回充。")
        items.append(item)
    if items:
        fields["magic_items"] = items
    bound = attuned_items(state, player)
    if bound or any(item["requires_attunement"] for item in items):
        fields["attunement"] = {
            "used": len(bound), "max": 3, "items": [item_view(oid, obj) for oid, obj in bound],
        }
    return fields


def project_view(state, player_id=None, rules=DEFAULT_RULES):
    """Build Dnd5eView for the authenticated player; retain no references to the save."""
    player_id = player_id or state.get("player_id", "pc")
    actor = state["actors"][player_id]
    clock = state["clock_sec"]
    grid = tactical_grid(state)
    encounter = state.get("encounter") if state["mode"] == "turn_based" else None
    completed = state.get("completed_encounters", ())
    latest = state.get("encounter") or (completed[-1] if completed else {})
    modifiers = proficiency_bonus(actor)
    spell_attack = ability_modifier(actor, actor["spell_ability"]) + modifiers if actor.get("spell_ability") else None
    innate_pool = actor.get("features", {}).get("innate_sorcery") if sorcerer_trait(actor, "innate_sorcery") else None
    innate_remaining = innate_sorcery_remaining(state, player_id) if innate_pool is not None else 0
    innate_active = innate_remaining > 0
    sheet = {
        "id": player_id, "name": actor.get("name", player_id), "level": actor.get("level", 1),
        "hp": actor["hp"], "max_hp": actor["max_hp"], "temp_hp": actor.get("temp_hp", 0),
        "ac": armor_class(state, player_id),
        "spell_save_dc": 8 + spell_attack + innate_active if spell_attack is not None else None,
        "spell_attack_bonus": spell_attack, "proficiency_bonus": modifiers,
        **_drained_hp_fields(state, actor),
        **_m26_actor_fields(state, player_id),
        "abilities": {ability: actor.get("abilities", {}).get(ability, 10) for ability in sorted(ABILITIES)},
    }
    if actor.get("class_name"):
        sheet["class_name"] = actor["class_name"]
    known_spells = [
        rules.spells[spell_id]
        for spell_id in actor.get("spells", ())
        if spell_id in rules.spells and (rules.spells[spell_id].executable or spell_id == "mage_hand" or spell_id in NARRATIVE_TAG_KINDS)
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
    known_weapons = {weapon["id"] for weapon in weapons}
    for key in sorted(actor.get("weapon_counts", {}).keys() - known_weapons):
        if key in rules.weapons:
            spec = rules.weapons[key]
            weapons.append({"id": key, "name": spec["name"], "damage_dice": spec["damage"],
                            "damage_type": spec["damage_type"]})
    for weapon in weapons:
        spec = rules.weapons.get(weapon["id"], {})
        if "thrown_range_ft" in spec:
            weapon.update(quantity=weapon_quantity(actor, weapon["id"]), thrown_range_ft=spec["thrown_range_ft"],
                          thrown_long_range_ft=spec["thrown_long_range_ft"])
    staff = owned_effect(state, player_id, "shillelagh")
    if staff:
        for weapon in weapons:
            if weapon["id"] == staff["weapon_id"]:
                weapon.update(damage_dice="1d10" if tier_two(state, player_id, "druid") else "1d8", damage_type="force")
    arts_die = martial_arts_die(actor)
    if arts_die and tier_two(state, player_id, "monk"):
        for weapon in weapons:
            if weapon["id"].split(":", 1)[0] in MONK_WEAPONS:
                dice = weapon.get("damage_dice", "")
                if dice.startswith("1d") and dice[2:].isdecimal() and int(dice[2:]) < arts_die:
                    weapon["damage_dice"] = f"1d{arts_die}"
    if actor.get("class_id") == "monk" and "unarmed" not in known_weapons:
        weapons.append({"id": "unarmed", "name": "徒手打击", "damage_type": "bludgeoning",
                        **({"damage_dice": f"1d{arts_die}"} if arts_die else {})})
    if m23_enabled(state) or m27_enabled(state):
        for oid in state["objects"]:
            if item := weapon_instance(state, player_id, oid):
                weapon_id = item["weapon_id"]
                spec = rules.weapons[weapon_id]
                dice = spec["damage"] if m27_enabled(state) and weapon_id not in MONK_WEAPONS else f"1d{arts_die or 6}"
                weapons.append({"id": weapon_id, "instance_id": oid, "name": item["name"], "magical": True,
                                "damage_dice": dice, "damage_type": spec["damage_type"]})
    if shield_in_use(state, player_id):
        weapons = [weapon for weapon in weapons if not two_handed_weapon(state, weapon["id"].split(":", 1)[0])]
    mastery_fields = {}
    offhand_economy = {}
    if m27_enabled(state):
        for weapon in weapons:
            base = weapon["id"]
            if mastery := WEAPON_MASTERY.get(base):
                spec = rules.weapons[base]
                if not weapon.get("instance_id") and base == "glaive":
                    weapon["name"] = WEAPON_NAMES[base]
                weapon.update(mastery=mastery, mastery_name=MASTERY_NAMES[mastery], light=base in LIGHT_WEAPONS,
                              mastered=mastery_for_weapon(state, player_id, base) is not None)
                if "reach_ft" in spec:
                    weapon["reach_ft"] = spec["reach_ft"]
        if cap := weapon_mastery_cap(state, player_id):
            mastery_fields.update(weapon_mastery_cap=cap, weapon_masteries=[
                {"weapon_id": base, "weapon_name": WEAPON_NAMES[base], "mastery": mastery,
                 "mastery_name": MASTERY_NAMES[mastery]}
                for base in actor.get("mastered_weapon_ids", ()) if (mastery := mastery_for_weapon(state, player_id, base))
            ])
        mastery_fields.update(_m27_token_fields(state, player_id, player_id))
        targets = [key for key, row in state["actors"].items()
                   if key != player_id and encounters.in_play(row) and _m26_target_visible(state, grid, player_id, key)
                   and _m27_token_fields(state, key, player_id).get("vexed")]
        if targets:
            target = min(targets)
            mastery_fields["vex_target"] = {"id": target, "name": state["actors"][target].get("name", target)}
        for source, field, economy in (("nick", "can_nick", "nick_attack"),
                                       ("light", "can_light_offhand", "light_offhand_attack")):
            if any(light_attack_refusal(state, player_id, {"weapon_id": weapon["id"]}, source) is None
                   for weapon in weapons if not weapon.get("instance_id")):
                mastery_fields[field] = True
                offhand_economy[economy] = True
    sheet["weapons"] = weapons
    initiative = []
    if encounter:
        swapping = (state.get("pending") or {}).get("continuation", {}).get("kind") == "alert_initiative_swap"
        active = None if swapping else encounter["order"][encounter["index"]]
        for other in encounter["order"]:
            if private_ally_initiative(state, other) or not actor_visible(state, grid, player_id, other):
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
            "kind": summon["kind"], "pos": list(summon["pos"]),
            **({"zone_name": zone["name"]} if "name" in zone else {}),
            **_distance(actor.get("pos"), summon.get("pos")),
            "remaining_rounds": (max(0, summon["expires_at_sec"] - clock) + 5) // 6,
            "holding": held,
        })
    concentration = None
    effect = state["effects"].get(actor.get("concentration"))
    if effect is not None:
        spell_id = effect.get("spell_id", effect["kind"])
        spell = rules.spells.get(spell_id)
        concentration = {
            "spell_id": spell_id, "spell_name": spell.zh if spell else spell_id,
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
    hidden = any(effect["kind"] == "hidden" and effect["owner"] == player_id for effect in state["effects"].values())
    if hidden:
        conditions = [condition for condition in conditions if condition["id"] != "invisible"]
        conditions.append({"id": "hidden", "name": "隐匿"})
    if level := exhaustion_level(actor):
        conditions.append({"id": "exhaustion", "name": f"力竭 {level}"})
    status = encounters.status(state)
    local = encounters.local_template(state, player_id, include_default=False)
    ready = not (state.get("ending") or state.get("pending")) and available
    current = state.get("encounter")
    can_enter = bool(ready and state["mode"] == "exploration"
                     and (player_id in current.get("roster", current["order"]) if status == "paused"
                          else local is not None))
    has_encounter = status is not None or local is not None or (not state.get("encounters") and not completed)
    can_hide = (ready and not hidden and (current is None or current["order"][current["index"]] == player_id)
                and has_encounter and hide_geometry(state, grid, player_id))
    grapple = effect_key(state, player_id, "grapple", owner=True)
    prepared_action = effect_key(state, player_id, "ready", owner=True)
    rage = rage_state(state, player_id)
    features = actor.get("features", {})
    pools = {name: {"current": features[name]["uses"], "max": features[name]["max_uses"]}
             for name in ("rage", "lay_on_hands", "paladins_smite", "favored_enemy") if name in features}
    sacred = state["effects"].get(effect_key(state, player_id, "sacred_weapon", owner=True))
    bonus_ready = ready and is_active(state, player_id) and resources["bonus"]
    restoration = rules.spells.get("lesser_restoration")
    mark = hunters_mark(state, player_id)
    marked = mark["targets"][0] if mark else None
    marked_row = state["actors"].get(marked)
    mark_spell = rules.spells.get("hunters_mark")
    stride = longstrider_effect(state, player_id)
    can_move_mark = (ready and mark_spell is not None and mark_spell.executable
                     and hunters_mark_move_refusal(state, player_id, mark) is None
                     and any(hunters_mark_target_refusal(state, grid, player_id, other, mark_spell) is None
                             for other in state["actors"]))
    curse = quarry_effect(state, player_id, "hex")
    hex_target = None
    if curse:
        target = curse["targets"][0]
        target_row = state["actors"].get(target)
        if (target_row and encounters.in_play(target_row) and "dead" not in conditions_for(state, target)
                and actor_visible(state, grid, player_id, target)):
            hex_target = {"id": target, "name": target_row.get("name", target), "ability": curse["ability"]}
    hex_spell = rules.spells.get("hex")
    can_move_hex = (ready and hex_spell is not None and hex_spell.executable
                    and hex_move_refusal(state, player_id, curse) is None
                    and any(hunters_mark_target_refusal(state, grid, player_id, other, hex_spell) is None
                            for other in state["actors"]))
    pact_level = pact_slot_level(actor)
    pact = ({"slot_level": pact_level, "current": actor["slots"].get(str(pact_level), 0),
             "max": max_slots[str(pact_level)]} if pact_level is not None else None)
    focus = monk_focus(actor)
    points = sorcery_points(actor)
    inspiration = bardic_inspiration(actor)
    tactical_map = project_tactical_map(state, player_id, grid, rules)
    guardians = None
    guardian_fields = {}
    if m24_enabled(state):
        effect = owned_effect(state, player_id, "spirit_guardians")
        spell = rules.spells.get("spirit_guardians")
        if effect:
            guardians = {
                "remaining_sec": max(0, effect["expires_at_sec"] - clock), "damage_type": effect["damage_type"],
                "dice": f"{effect.get('cast_level', 3)}d8",
                "excluded_names": [state["actors"][person].get("name", person) for person in effect["excluded_actor_ids"]
                                   if actor_visible(state, grid, player_id, person)],
            }
        if guardians or "spirit_guardians" in actor.get("spells", ()):
            guardian_fields = {
                "spirit_guardians": guardians,
                "can_spirit_guardians": bool(spell and ready and is_active(state, player_id)
                                             and any(spell_available(state, player_id, "spirit_guardians", spell, slot)
                                                     for slot in range(3, 10))),
            }
    m25_fields = {}
    if m25_enabled(state):
        haste = state["effects"].get(effect_key(state, player_id, "haste")) or owned_effect(state, player_id, "haste")
        if haste:
            target = haste["targets"][0]
            if actor_visible(state, grid, player_id, target):
                m25_fields["hasted"] = {"remaining_sec": max(0, haste["expires_at_sec"] - clock),
                                       "target_name": state["actors"][target].get("name", target)}
        if effect_key(state, player_id, "haste_lethargy"):
            m25_fields["haste_lethargy"] = True
        if _m25_can_cast(state, player_id, rules, "haste") and haste_target_refusal(state, grid, player_id, player_id) is None:
            m25_fields["can_haste"] = True
        if any(cell.get("hypnotic_pattern_ok") for cell in tactical_map["cells"]):
            m25_fields["can_hypnotic_pattern"] = True
        if any(cell.get("tactical_shift_ok") for cell in tactical_map["cells"]):
            m25_fields["can_tactical_shift"] = True
        if any(token.get("can_revivify") for token in tactical_map["tokens"]):
            m25_fields["can_revivify_ally"] = True
    m26_fields = {}
    if m26_enabled(state):
        if actor_silenced(state, player_id):
            m26_fields["silenced"] = True
        if effect := aid_effect(state, player_id):
            m26_fields["aid"] = {"bonus": effect["bonus"], "remaining_sec": effect["expires_at_sec"] - clock}
        if _m26_can_cast(state, player_id, rules, "lightning_bolt"):
            m26_fields["can_lightning_bolt"] = True
        for spell_id in ("silence", "spike_growth"):
            if any(cell.get(f"{spell_id}_ok") for cell in tactical_map["cells"]):
                m26_fields[f"can_{spell_id}"] = True
        if _m26_can_cast(state, player_id, rules, "aid"):
            if aid_targets_refusal(state, grid, player_id, [player_id]) is None:
                m26_fields["can_aid"] = True
            if aid_targets_refusal(state, grid, player_id, ["ally"]) is None:
                m26_fields["can_aid_ally"] = True
    illuminated = [token["id"] for token in tactical_map["tokens"] if token.get("faerie_fire")]
    shapes = wild_shape_uses(actor)
    shape = owned_effect(state, player_id, "wild_shape")
    beam = owned_effect(state, player_id, "moonbeam")
    def remaining(effect):
        return max(0, effect["expires_at_sec"] - clock)

    shillelagh_spell = rules.spells.get("shillelagh")
    druid = ({
        "wild_shape_uses": {"current": shapes["uses"], "max": shapes["max_uses"]},
        "wild_shape_form": ({
            "form_id": shape["form_id"], "name": WILD_SHAPE_FORMS[shape["form_id"]]["name"], "ac": sheet["ac"],
            "speed_ft": speed, "remaining_sec": remaining(shape), "blindsight_ft": actor.get("blindsight_ft", 0),
        } if shape else None),
        "can_wild_shape": ready and druid_feature_refusal(state, grid, player_id, "wild_shape") is None,
        "can_end_wild_shape": ready and druid_feature_refusal(state, grid, player_id, "end_wild_shape") is None,
        "can_lands_aid": ready and druid_feature_refusal(state, grid, player_id, "lands_aid") is None,
        "can_shillelagh": bool(ready and is_active(state, player_id) and shillelagh_spell
                               and shillelagh_spell.executable and shillelagh_available(state, player_id, shillelagh_spell)),
        "shillelagh": ({"weapon_id": staff["weapon_id"], "weapon_name": "木棍",
                       "remaining_sec": remaining(staff)} if staff else None),
        "moonbeam": ({"pos": list(beam["pos"]), "remaining_sec": remaining(beam),
                      "can_move": ready and moonbeam_move_available(state, player_id, beam)} if beam else None),
    } if shapes else {})
    def monk_action(feature, *, spend=False):
        return ready and monk_bonus_refusal(state, player_id, feature, spend_focus=spend) is None

    dying = (actor["hp"] == 0 and actor.get("death_saves") is True and not actor.get("stable")
             and "dead" not in conditions_for(state, player_id))
    return {
        "ruleset_id": state["ruleset_id"], "variant_id": state["variant_id"], "clock_sec": clock,
        "mode": state["mode"], "round": encounter["round"] if encounter else None, "actor": sheet,
        "encounter_id": encounters.identifier(state),
        "encounter_status": status or ("ended" if completed else None),
        **({"encounter_outcome": latest.get("outcome")} if completed and not current else {}),
        "encounter_label": latest.get("label"), "completed_encounters_count": len(completed),
        "objective": project_objective(state, player_id),
        **_companion_fields(state, player_id, grid, rules),
        **m25_fields,
        **m26_fields,
        **mastery_fields,
        **_m22_fields(state, player_id, grid, rules),
        **({"lighting_enabled": True} if grid.lighting_enabled else {}),
        **druid,
        **({"bardic_inspiration": {"current": inspiration["uses"], "max": inspiration["max_uses"],
                                   "die": bardic_die(actor)}}
           if inspiration else {}),
        **({"jack_of_all_trades": True} if jack_of_all_trades(actor) else {}),
        **({"faerie_fire_targets": illuminated}
           if illuminated or "faerie_fire" in actor.get("spells", ()) else {}),
        "innate_sorcery": ({"current": innate_pool["uses"], "max": innate_pool["max_uses"],
                            "active": innate_active, "remaining_sec": innate_remaining}
                           if innate_pool is not None else None),
        "sorcery_points": {"current": points["uses"], "max": points["max_uses"]} if points else None,
        "created_spell_slots": dict(actor.get("created_spell_slots", {})),
        "spell_attack_advantage": innate_active,
        "can_innate_sorcery": sorcery_feature_refusal(state, player_id, "innate_sorcery") is None,
        "can_create_spell_slot_levels": [rank for rank in (1, 2, 3)
                                         if sorcery_feature_refusal(state, player_id, "create_spell_slot", rank) is None],
        "can_convert_spell_slot_levels": [rank for rank in (1, 2, 3)
                                          if sorcery_feature_refusal(state, player_id, "convert_spell_slot", rank) is None],
        **({"can_font_of_inspiration_slots": [rank for rank in (1, 2, 3) if tier_two_conversion_refusal(
            state, player_id, "font_of_inspiration", rank
        ) is None]} if tier_two(state, player_id, "bard") else {}),
        **({"can_wild_resurgence_shape_slots": [rank for rank in (1, 2, 3) if tier_two_conversion_refusal(
            state, player_id, "wild_resurgence_shape", rank
        ) is None], "can_wild_resurgence_slot": tier_two_conversion_refusal(
            state, player_id, "wild_resurgence_slot"
        ) is None} if tier_two(state, player_id, "druid") else {}),
        "can_quicken_spell": metamagic_refusal(state, player_id, "quickened") is None,
        "can_heighten_spell": metamagic_refusal(state, player_id, "heightened") is None,
        "focus_points": {"current": focus["uses"], "max": focus["max_uses"]} if focus is not None else None,
        "martial_arts_die": arts_die,
        "monk_focus_dc": monk_focus_dc(actor) if focus is not None else None,
        "can_martial_arts_bonus": monk_action("martial_arts"),
        "can_flurry_of_blows": monk_action("flurry_of_blows"),
        "can_patient_defense": monk_action("patient_defense"),
        "can_patient_defense_focus": monk_action("patient_defense", spend=True),
        "can_step_of_the_wind": monk_action("step_of_the_wind"),
        "can_step_of_the_wind_focus": monk_action("step_of_the_wind", spend=True),
        "death_save_tally": ({"successes": actor.get("death_successes", 0), "failures": actor.get("death_failures", 0)}
                             if dying else None),
        "tactical_map": tactical_map,
        **guardian_fields,
        "grappling_target_id": state["effects"][grapple]["targets"][0] if grapple else None,
        "can_steady_aim": ready and steady_aim_refusal(state, player_id) is None,
        "can_ready": ready and ready_action_refusal(state, player_id) is None and (
            any(weapon["id"] != "unarmed" and weapon.get("quantity", 1) > 0 for weapon in weapons)
            or any(spell_available(state, player_id, key, rules.spells[key], 0)
                   for key in ("fire_bolt", "sacred_flame", "eldritch_blast", "vicious_mockery",
                               "starry_wisp", "ray_of_frost")
                   if key in rules.spells and rules.spells[key].executable)
        ),
        "ready_action": dict(state["effects"][prepared_action]["action"]) if prepared_action else None,
        "raging": rage is not None, "rage_maintained": rage_maintained(state, rage),
        "rage_uses": pools.get("rage"),
        "can_rage": ready and rage_refusal(state, player_id, "rage") is None,
        "can_extend_rage": ready and rage_refusal(state, player_id, "extend_rage") is None,
        "can_end_rage": not (state.get("ending") or state.get("pending")) and rage is not None,
        "reckless_active": effect_key(state, player_id, "reckless_attack", owner=True) is not None,
        "can_reckless": ready and reckless_refusal(state, player_id) is None,
        "frenzy_available": not (state.get("ending") or state.get("pending")) and frenzy_available(state, player_id),
        "lay_on_hands_pool": pools.get("lay_on_hands"), "free_smite_uses": pools.get("paladins_smite"),
        "favored_enemy_uses": pools.get("favored_enemy"),
        "hunters_mark_target": ({"id": marked, "name": marked_row.get("name", marked)}
                                if marked_row and encounters.in_play(marked_row) and "dead" not in conditions_for(state, marked)
                                and actor_visible(state, grid, player_id, marked) else None),
        "can_move_hunters_mark": can_move_mark,
        "pact_magic": pact, "hex_target": hex_target, "can_move_hex": can_move_hex,
        "stable": bool(actor.get("stable") and actor["hp"] == 0 and "dead" not in conditions_for(state, player_id)),
        "can_recover_stable": stable_recovery_refusal(state, grid, player_id) is None,
        "can_roll_death_save": can_roll_death_save(state, player_id),
        "longstrider": ({"speed_bonus_ft": stride["speed_bonus_ft"], "remaining_sec": stride["expires_at_sec"] - clock}
                        if stride else None),
        "sacred_weapon_active": ({"weapon_id": sacred["weapon_id"], "weapon_name": sacred["weapon_name"],
                                  "attack_bonus": sacred["attack_bonus"], "remaining_sec": sacred["expires_at_sec"] - clock}
                                 if sacred else None),
        "shield_of_faith": effect_key(state, player_id, "shield_of_faith") is not None,
        "can_lay_on_hands_heal": bonus_ready and lay_on_hands_points(state, player_id, player_id, "heal") > 0,
        "can_lay_on_hands_cure": bonus_ready and lay_on_hands_points(state, player_id, player_id, "cure_poison") > 0,
        "can_sacred_weapon": ready and sacred_weapon_available(state, player_id) and any(
            entry["id"] != "unarmed" and "reach_ft" in rules.weapons.get(entry["id"], {})
            and entry.get("quantity", 1) > 0 for entry in weapons),
        "can_end_sacred_weapon": ready and sacred is not None,
        "can_lesser_restoration": (bonus_ready and restoration is not None and restoration.executable
                                   and len(restorable_conditions(state, player_id)) == 1
                                   and any(spell_available(state, player_id, "lesser_restoration", restoration, slot)
                                           for slot in range(restoration.level, 10))),
        "can_hide": bool(can_hide), "can_enter_turn_based": can_enter,
        "hit_dice": hit_dice_view(actor),
        "can_short_rest": ready and rest_refusal(state, grid, player_id, public_only=m22_enabled(state)) is None,
        "can_escape_web": (ready and effect_key(state, player_id, "web") is not None
                           and mundane_action_refusal(state, player_id) is None),
        "can_escape_entangle": ready and entangle_escape_refusal(state, player_id) is None,
        "features": [{"id": name, **{key: row[key] for key in ("name", "uses", "max_uses")}}
                     for name, row in actor.get("features", {}).items()
                     if isinstance(row, dict) and {"name", "uses", "max_uses"} <= row.keys()],
        "economy": {
            "action": available and resources["action"], "bonus_action": available and resources["bonus"],
            "extra_action": available and resources.get("extra_action", False),
            **offhand_economy,
            **({"haste_action": haste_action_available(state, player_id)}
               if m25_enabled(state) and effect_key(state, player_id, "haste") else {}),
            "reaction": available and resources["reaction"],
            "movement_remaining_ft": max(0, resources["movement_ft"]) if speed > 0 else 0, "movement_max_ft": speed,
            **({"attack_action_remaining": remaining_attacks}
               if (remaining_attacks := attack_action_remaining(state, player_id)) else {}),
            "leveled_slot_used_this_turn": actor.get("slot_turn") == state["turn_id"],
            "quickened_used_this_turn": actor.get("quickened_turn") == state["turn_id"],
        },
        "spell_slots": {
            str(rank): {"current": actor["slots"].get(str(rank), 0), "max": max_slots.get(str(rank), 0)}
            for rank in sorted(set(max_slots) | set(actor["slots"]), key=int)
        },
        "concentration": concentration, "conditions": conditions, "summons": summons,
        **({"scene_tags": project_scene_tags(state, player_id, grid)} if "scene_tags" in state else {}),
        "initiative_order": initiative, "pending": project_pending(state, player_id),
    }


def project_rolls(events, player_id=None):
    """Return only public die faces and finalized outcomes. Omit all RNG cursors."""
    events = tuple(events)
    records = []
    component_rolls = {(event.actor_id, event.target_id, roll)
                       for event in events if event.public and event.kind == "damage" for roll in event.rolls}
    special_labels = ("sneak_attack", "colossus_slayer", "frenzy", "hunters_mark_damage", "hex_damage", "divine_smite")
    component_kinds = {(event.actor_id, event.target_id, roll): event.kind
                       for event in events if event.public and event.kind in special_labels for roll in event.rolls}
    for event in events:
        if not event.public or not event.rolls or event.kind == "attack_roll":
            continue
        label = "诗人激励" if event.kind == "bardic_inspiration_used" else _ROLL_LABELS.get(event.kind, "掷骰")
        if event.kind == "initiative":
            event_id = event.payload.get("event_id")
            if event.public is not True or (type(event_id) is int and event_id < 0):
                continue
            name = event.payload.get("actor_name")
            if not name and (match := re.fullmatch(r"(.+?)(?:的先攻为 -?\d+|重新加入战斗)[。.]?", event.summary)):
                name = match[1]
            if name:
                label = f"{name} · 先攻"
        if event.payload.get("ready_attack"):
            label = "预备戏法豁免" if event.kind == "saving_throw" else "预备攻击"
        spell_id = event.payload.get("spell_id")
        if spell_id == "eldritch_blast":
            label = "魔能爆"
        elif spell_id == "hellish_rebuke" and event.kind != "hellish_rebuke_save":
            label = "炼狱叱喝"
        elif spell_id == "vicious_mockery" and event.kind == "damage":
            label = "恶言相加"
        elif event.kind == "damage" and event.payload.get("wand_of_magic_missiles"):
            label = "魔法飞弹魔杖"
        if event.payload.get("flurry_of_blows"):
            label = "疾风连击"
        elif event.payload.get("martial_arts"):
            label = "武艺"
        elif event.payload.get("deflect_redirect"):
            label = "反制偏转"
        for index, roll in enumerate(event.rolls):
            key = (event.actor_id, event.target_id, roll)
            if event.kind in special_labels and key in component_rolls:
                continue
            component = component_kinds.get(key)
            record = {
                "label": _ROLL_LABELS.get(component, label if index == 0 else "附加骰"),
                "formula": roll.formula, "rolls": list(roll.rolls), "kept": list(roll.kept),
                "modifier": roll.modifier, "total": roll.total, "mode": roll.mode,
            }
            if component:
                flag = {"hunters_mark_damage": "hunters_mark", "hex_damage": "hex"}.get(component, component)
                record[flag] = True
            if index == 0:
                if adjustments := event.payload.get("damage_adjustments"):
                    record["label"] += f" · {'、'.join(adjustments)}→实伤 {event.payload['amount']}"
                elif len(event.rolls) > 1 and "damage_type" in event.payload and "amount" in event.payload:
                    record["label"] += f" · 合计 {event.payload['amount']}"
                if (mastery := event.payload.get("mastery")) in MASTERY_NAMES:
                    record.update(weapon_mastery=mastery, mastery_label=MASTERY_NAMES[mastery])
                for flag in ("reckless", "thrown", "danger_sense", "sacred_weapon",
                             "martial_arts", "flurry_of_blows", "open_hand", "deflect_redirect", "jack_of_all_trades",
                             "wild_shape", "shillelagh", "help", "pack_tactics", "savage_attacker", "greater_healing",
                             "cloak_of_protection", "stone_of_good_luck", "alert_feat", "fireball", "dispel_magic",
                             "stunning_strike", "uncanny_dodge", "sear_undead", "magical_weapon",
                             "counterspell", "spirit_guardians", "life_drain", "ghoul_paralysis",
                             "hypnotic_pattern", "haste", "cunning_strike", "ring_of_protection",
                             "lightning_bolt", "spike_growth", "wand_of_magic_missiles",
                             "cleave", "nick", "light_offhand"):
                    if event.payload.get(flag):
                        record[flag] = True
                if event.kind == "bardic_inspiration_used" or event.payload.get("bardic_inspiration"):
                    record["bardic_inspiration"] = True
                    record["bardic_inspiration_total"] = event.payload.get(
                        "after_total", event.payload.get("bardic_inspiration_total", roll.total)
                    )
                if event.kind == "concentration_save" and "broken" in event.payload:
                    record["concentration_save"] = True
                if spell_id in ("hold_person", "spiritual_weapon"):
                    record[spell_id] = True
                if event.payload.get("weapon_id") == "pact_blade":
                    record["pact_blade"] = True
                if event.payload.get("brazier_ignite"):
                    record["brazier_ignite"] = True
                if event.kind == "stabilize_check":
                    record["stabilize"] = True
                if event.kind == "frenzy":
                    record["frenzy"] = True
                if event.kind == "divine_smite":
                    record["divine_smite"] = True
                if event.kind in ("hunters_mark_damage", "colossus_slayer"):
                    record["hunters_mark" if event.kind == "hunters_mark_damage" else event.kind] = True
                if spell_id in ("eldritch_blast", "hellish_rebuke"):
                    record[spell_id] = True
                if event.kind == "hex_damage":
                    record["hex"] = True
                if event.kind == "deflect_attacks":
                    record["deflect_attacks"] = True
                if spell_id == "burning_hands":
                    record["burning_hands"] = True
                if spell_id in ("vicious_mockery", "faerie_fire", "shatter"):
                    record[spell_id] = True
                if spell_id in ("starry_wisp", "ray_of_frost", "thunderwave", "moonbeam"):
                    record[spell_id] = True
                if event.kind in ("lands_aid_damage", "lands_aid_save", "lands_aid_heal"):
                    record["lands_aid"] = True
                if event.kind in ("cutting_words_attack", "cutting_words_damage"):
                    record["cutting_words"] = True
                if event.kind in ("attack_hit", "attack_missed") and "cutting_words_total" in event.payload:
                    record["cutting_words_total"] = event.payload["cutting_words_total"]
                if event.payload.get("innate_sorcery"):
                    record["innate_sorcery"] = True
                if event.payload.get("metamagic") == "quickened":
                    record["metamagic_quickened"] = True
                if event.payload.get("heightened") or event.kind == "burning_hands_damage" and event.payload.get(
                    "metamagic"
                ) == "heightened":
                    record["metamagic_heightened"] = True
                if cover := event.payload.get("cover_bonus"):
                    record["cover_bonus"] = cover
                if event.kind == "attack_hit":
                    record["outcome"] = "crit" if event.payload.get("critical") else "hit"
                elif event.kind == "attack_missed":
                    record["outcome"] = "fumble" if roll.kept == (1,) else "miss"
                elif isinstance(event.payload.get("success"), bool):
                    record["outcome"] = "success" if event.payload["success"] else "failure"
                if type(event.payload.get("dc")) is int and (
                    player_id is None or event.actor_id == player_id or record.get("concentration_save")
                ):
                    record["target_dc"] = event.payload["dc"]
                if type(event.payload.get("target_ac")) is int and player_id is not None and event.target_id == player_id:
                    record["target_ac"] = event.payload["target_ac"]
            records.append(record)
    return records


_LOCATION_DIRECTIONS = {
    "n": "北侧", "ne": "东北侧", "e": "东侧", "se": "东南侧",
    "s": "南侧", "sw": "西南侧", "w": "西侧", "nw": "西北侧",
}
_COORDINATES = re.compile(r"[（(\[]\s*-?\d+\s*[,，]\s*-?\d+\s*[）)\]]")

# WS1 refusal codes are kept internal even when geometry could be disclosed.
_REFUSAL_GROUPS = (
    ("对方没有按这个办法作出回应。", ("nonhumanoid_target", "turn_undead_unavailable")),
    ("眼下还做不到，得先稳住局面。", (
        "unsafe_rest", "level_up_requires_exploration", "recovery_unavailable", "milestone_not_reached", "observed_hide",
    )),
    ("这个方向暂时行不通。", ("shove_blocked", "shove_terrain", "invalid_weapon_destination", "no_weapon_space")),
    ("眼下无法让这个效果继续。", ("mark_transfer_unavailable", "hex_transfer_unavailable", "revivify_expired")),
    ("这一步暂时无法做到。", (
        "wand_pickup", "wand_unavailable", "invalid_wand_volley", "mace_target", "level5_door_not_known",
    )),
    ("从这里做不到。", ("total_cover", "no_clear_path", "out_of_range")),
)
PUBLIC_REFUSALS = {code: text for text, codes in _REFUSAL_GROUPS for code in codes}


def public_refusal(reason):
    if reason == "visible_hostile_nearby":
        return "附近仍有看得见的敌人，战斗还没结束。"
    return PUBLIC_REFUSALS.get(reason, "这个办法眼下行不通。")


def _public_actor(state, grid, player, actor):
    row = state["actors"].get(actor)
    return row is not None and (actor == player or (
        not row.get("hidden") and actor_visible(state, grid, player, actor)
        and "invisible" not in conditions_for(state, actor) and row.get("pos") is not None
        and visible_cell(state, grid, player, row["pos"])
    ))


def project_scene_tags(state, player, grid):
    hidden_names = {row["name"] for key, row in state["actors"].items()
                    if row.get("name") and not _public_actor(state, grid, player, key)}
    hidden_names.update(obj["name"] for obj in state["objects"].values()
                        if obj.get("name") and obj.get("holder") != player
                        and (obj.get("hidden") or obj.get("magical") or obj.get("wand")
                             or obj.get("requires_attunement")))
    tags = []
    for tag in state.get("scene_tags", ())[-5:]:
        effect = state["effects"].get(tag["effect_id"])
        label = tag["label"]
        if (not effect or effect["owner"] != player or _COORDINATES.search(label)
                or any(name in label for name in hidden_names)
                or any(not _public_actor(state, grid, player, target) for target in effect["targets"])):
            continue
        remaining = effect["expires_at_sec"] - state["clock_sec"]
        if remaining > 0:
            tags.append({**tag, "remaining_label": f"约 {((remaining + 59) // 60)} 分钟"})
    return tags


def _relative_location(origin, target):
    feet = distance_ft(origin, target)
    band = "近战贴身" if feet <= 5 else "数步外" if feet <= 30 else "远端"
    side = _LOCATION_DIRECTIONS.get(compass_direction(origin, target), "身边")
    return f"{side}，{band}"


def build_public_turn_facts(state, resolution, rules):
    """Return only observable facts for narration and NPC dialogue."""
    player = state.get("player_id", "pc")
    grid = tactical_grid(state)
    origin = state["actors"][player].get("pos")
    actors = {
        actor: {"id": actor, "name": row.get("name", "旅人"),
                "faction": row.get("team", "neutral"),
                "location": _relative_location(origin, row["pos"]) if origin and row.get("pos") else "",
                **({"hp": row["hp"], "max_hp": row["max_hp"]} if actor == player else {})}
        for actor, row in state["actors"].items() if _public_actor(state, grid, player, actor)
    }
    events = []
    for event in resolution.events:
        data = event.payload
        event_id = data.get("event_id")
        if event.public is not True or type(event_id) is not int or event_id < 0:
            continue
        # An event can predate a move, a light going out, or entry into fog.
        if any(person in state["actors"] and person not in actors for person in (event.actor_id, event.target_id)):
            continue
        fact = {"event_id": event_id, "kind": event.kind}
        for key, actor in (("actor", event.actor_id), ("target", event.target_id)):
            if actor in actors:
                fact[f"{key}_id"] = actor
                fact[f"{key}_name"] = actors[actor]["name"]
            elif actor in state["objects"]:
                obj = state["objects"][actor]
                if obj.get("hidden") or obj.get("pos") is None or not visible_cell(state, grid, player, obj["pos"]):
                    continue
                fact[f"{key}_name"] = "眼前的物件"
        for key in ("amount", "critical", "absorbed", "slot_spent", "success"):
            if type(data.get(key)) in (int, bool):
                fact[key] = data[key]
        if "amount" in fact and isinstance(data.get("damage_type"), str):
            fact["damage_type"] = data["damage_type"]
        if event.kind == "narrative_ruling":
            fact["ruling"] = data["ruling"]
        if (not data.get("wand_of_magic_missiles") or event.actor_id == player) and (
            spell := rules.spells.get(data.get("spell_id"))
        ):
            fact["spell_name"] = spell.zh
        if event.kind in ("narrative_spell_cast", "social_attempt"):
            # Immunity and a successful save have the same observable outcome.
            fact["save_outcome"] = "resisted" if data.get("save_outcome") in ("immune", "succeeded") else data.get("save_outcome")
        if event.kind in ("object_taken", "item_picked_up") and event.actor_id == player:
            obj = state["objects"].get(event.target_id, {})
            if obj.get("holder") == player and obj.get("name") and not obj.get("hidden"):
                fact["target_name"] = obj["name"]
        if event.kind in ("move", "moved") and origin is not None and data.get("to_pos") is not None:
            dest = data["to_pos"]
            if visible_cell(state, grid, player, dest):
                reference = data.get("from_pos") if event.actor_id == player else origin
                fact["location"] = _relative_location(reference or origin, dest)
        events.append(fact)
    zone = state["zones"].get(state["actors"][player].get("zone"), {})
    facts = {
        "mode": state["mode"],
        "location_name": zone.get("name", ""),
        "visible_actors": list(actors.values()),
        "events": events,
        "scene_tags": project_scene_tags(state, player, grid),
        **({"refusal": public_refusal(resolution.reason)} if resolution.reason else {}),
    }
    current = state.get("encounter")
    if state["mode"] == "turn_based" and current and encounters.status(state) == "active":
        order = current.get("order", ())
        visible = {person for person in order if person in actors and not private_ally_initiative(state, person)}
        facts["initiative_order"] = [actors[person]["name"] for person in order if person in visible]
        swapping = (state.get("pending") or {}).get("continuation", {}).get("kind") == "alert_initiative_swap"
        index = current.get("index", 0)
        # Read the active seat from the original order so filtering cannot advance the turn.
        if not swapping and 0 <= index < len(order) and (active := order[index]) in visible:
            facts["active_actor"] = actors[active]["name"]
    return facts
