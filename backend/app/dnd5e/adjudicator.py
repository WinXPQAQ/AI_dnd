"""Server-side authorization of one proposed operation per player clause.

The host supplies commands scoped to the authenticated actor, visible scene and
player intent. Never use the model's plan as the source of these grants.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from copy import deepcopy
from dataclasses import replace
from itertools import groupby, pairwise

from .compendium import DEFAULT_RULES
from .types import RULESET_ID, Command, PendingWindow, Resolution


class Refused(ValueError):
    """A private rejection code. Do not interpolate it into player narration."""


def require(condition, code):
    if not condition:
        raise Refused(code)


def lighting_enabled(state):
    return ((state.get("grid") or {}).get("lighting") or {}).get("enabled") is True


def strict_player_scope(state):
    """Party and dynamic-lighting games expose only the player's perspective."""
    return bool(state.get("companion_id")) or lighting_enabled(state)


WINDOW_ONLY = ("stunning_strike", "pass_stunning_strike", "uncanny_dodge", "pass_uncanny_dodge",
               "counterspell", "pass_counterspell", "cunning_strike", "cleave", "pass_cleave")


def _same(value, expected):
    # Python treats True, 1 and 1.0 as equal. JSON tool arguments must not.
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(_same(value[k], v) for k, v in expected.items())
    if isinstance(expected, list):
        return len(value) == len(expected) and all(_same(v, e) for v, e in zip(value, expected))
    return type(expected) in (str, int, bool, type(None)) and value == expected


def grapple_partner(state, actor_id, *, escaping=False):
    """Bind the implicit victim (or captor) of a one-to-one command.

    Never pick the first matching effect if a save has conflicting bindings.
    The partner is checked here, not added to the model's empty command args.
    """
    matches = []
    for effect in state["effects"].values():
        if effect["kind"] != "grapple":
            continue
        owner, targets = effect["owner"], effect["targets"]
        if escaping and actor_id in targets:
            matches.append(owner)
        elif not escaping and owner == actor_id:
            matches.extend(targets)
    if len(matches) == 1 and matches[0] in state["actors"] and matches[0] != actor_id:
        return matches[0]
    return None


def check_snapshot(state: dict, command: Command) -> None:
    require(state.get("ruleset_id") == RULESET_ID, "wrong_ruleset")
    require(type(command.state_version) is int and command.state_version >= 0
            and _same(state.get("state_version"), command.state_version), "stale_snapshot")
    require(isinstance(command.request_id, str) and command.request_id.strip(), "missing_request_id")
    require(isinstance(command.actor_id, str) and command.actor_id.strip(), "missing_actor")
    require(isinstance(command.args, dict), "invalid_arguments")
    pending = state.get("pending")
    if isinstance(pending, PendingWindow):
        pending = pending.to_dict()
    if pending is not None:
        require(isinstance(pending, dict) and command.kind == "respond"
                and command.args.keys() == {"pending_id", "option_id"}
                and pending.get("responder_id") == command.actor_id
                and pending.get("pending_id") and command.args.get("pending_id") == pending["pending_id"]
                and any(option["option_id"] == command.args["option_id"]
                        for option in pending.get("options", ())), "pending_decision")
    else:
        require(command.kind != "respond", "no_pending_decision")
    if command.kind in ("enter_turn_based", "exit_turn_based"):
        expected = "exploration" if command.kind == "enter_turn_based" else "turn_based"
        require(state.get("mode") == expected and not command.args, "invalid_transition")


def authorize(state: dict, proposal: dict, *, actor_id: str, request_id: str,
              state_version: int, choices: Iterable[Command]) -> Command:
    """Match a complete, server-issued choice. Never merge args across choices."""
    meta = state.get("meta") or {}
    if strict_player_scope(state) or meta.get("m26_rules") is True or meta.get("m27_rules") is True:
        # Only the host can authenticate a pending button's original action_id.
        # This includes solo Shield windows on maps without dynamic lighting.
        require(actor_id == state.get("player_id") == "pc", "not_authorized")
        require(state.get("pending") is None, "pending_decision")
    require(isinstance(proposal, dict) and proposal.keys() == {"tool", "args"}
            and isinstance(proposal["tool"], str) and isinstance(proposal["args"], dict),
            "invalid_proposal")
    # A solo game can also have a button-only decision. Even a forged choices
    # list must not turn a copied action_id into the model's authority to respond.
    pending = state.get("pending")
    if isinstance(pending, PendingWindow):
        pending = pending.to_dict()
    if pending and any(option.get("command_kind") in WINDOW_ONLY
                       or str(option.get("option_id", "")).startswith(WINDOW_ONLY)
                       for option in pending.get("options", ())):
        raise Refused("pending_decision")
    identifiers = (proposal["tool"], *(proposal["args"].get(k) for k in (
        "feature_id", "spell_id", "option_id", "action_source")))
    require(not any(isinstance(key, str) and key.startswith(WINDOW_ONLY) for key in identifiers), "not_authorized")
    for choice in choices:
        if (choice.actor_id == actor_id and choice.kind == proposal["tool"]
                and _same(choice.state_version, state_version)
                and choice.request_id in (None, request_id)
                and _same(proposal["args"], choice.args)):
            command = Command(choice.kind, actor_id, deepcopy(choice.args), request_id, state_version)
            check_snapshot(state, command)
            return command
    raise Refused("not_authorized")


def adjudicate(state, proposal, rules, rng, *, resolve, **scope) -> Resolution:
    """Call inside the commit transaction with fresh state and freshly scoped choices."""
    try:
        command = authorize(state, proposal, **scope)
    except Refused as error:
        return Resolution("rejected", state, reason=str(error))
    return resolve(state, command, rules, rng)


ABILITY_NAMES = {"str": "力量", "dex": "敏捷", "con": "体质", "int": "智力", "wis": "感知", "cha": "魅力"}
_HIT_RIDERS = {"colossus_slayer": "巨像杀手", "hunters_mark_damage": "猎人印记", "hex_damage": "脆弱诅咒（黯蚀）"}
_EXTRA_PACKETS = {"hunters_mark_damage": "force", "hex_damage": "necrotic"}
_DAMAGE_NAMES = {"bludgeoning": "钝击", "piercing": "穿刺", "slashing": "挥砍", "poison": "毒素",
                 "fire": "火焰", "cold": "寒冷", "lightning": "闪电", "thunder": "雷鸣", "acid": "酸蚀",
                 "radiant": "光耀", "necrotic": "黯蚀", "force": "力场", "psychic": "心灵"}
_CAST_DIRECTIONS = {"n": "北", "ne": "东北", "e": "东", "se": "东南",
                    "s": "南", "sw": "西南", "w": "西", "nw": "西北"}


def _cast_line(cast, meta, actors):
    """A public cast alone is enough to name a direction, never a victim."""
    caster, verb, spell = cast.summary.partition("施放了")
    if not verb:
        return None
    costs, details = [], []
    level = cast.payload.get("slot_level")
    if type(level) is int and 1 <= level <= 9 and not cast.payload.get("free"):
        costs.append(f"{level} 环法术位")
    if meta:
        mode, cost, current = (meta.payload.get(key) for key in ("metamagic", "cost", "current"))
        if (mode not in ("quickened", "heightened") or cast.payload.get("metamagic", mode) != mode
                or type(cost) is not int or cost <= 0):
            return None
        costs.append(f"{cost} 点术法点")
        label = "瞬发" if mode == "quickened" else "极效"
        # Only metamagic_used binds the publicly visible designated target.
        if mode == "heightened" and (name := actors.get(meta.target_id, {}).get("name")):
            label += f"指定{name}"
        details.append(label)
        if type(current) is int and current >= 0:
            details.append(f"术法点剩余 {current} 点")
    spend = "消耗 " + "和 ".join(costs) + "，" if costs else ""
    direction = _CAST_DIRECTIONS.get(str(cast.payload.get("direction")))
    toward = f"向{direction}" if direction else ""
    extra = f"（{'，'.join(details)}）" if details else ""
    return f"{caster}{spend}{toward}{verb}{spell.removesuffix('。')}{extra}。"


_SAVE_DAMAGE = {"burning_hands": "fire", "fireball": "fire", "lightning_bolt": "lightning",
                "shatter": "thunder", "vicious_mockery": "psychic",
                "thunderwave": "thunder", "moonbeam": "radiant", "lands_aid": "necrotic"}
_SPELL_SAVES = {f"{spell}_save" for spell in _SAVE_DAMAGE} | {
    "faerie_fire_save", "stunning_strike_save", "counterspell_save", "spirit_guardians_save",
    "life_drain_save", "ghoul_paralysis_save", "hypnotic_pattern_save", "cunning_strike_save",
}
_SHARED_ROLLS = {f"{spell}_damage" for spell in _SAVE_DAMAGE if spell != "vicious_mockery"} | {"spirit_guardians_damage"}
_AREA_NAMES = {"lands_aid": "大地之助", "moonbeam": "月华之光", "spirit_guardians": "灵体守卫"}
_SUPPORT_RESULTS = {"healing_word": "healed", "cure_wounds": "healed",
                    "lesser_restoration": "lesser_restoration", "shield_of_faith": "shield_of_faith",
                    "longstrider": "longstrider_applied"}


def _support_cast(events, group, cast_index, spell, actors):
    """Join a public party spell only to results of that cast and pulse."""
    cast = events[cast_index]
    effects = [i for i in group.get(_SUPPORT_RESULTS[spell], ()) if i > cast_index
               and events[i].actor_id == cast.actor_id and events[i].target_id in ("pc", "ally")
               and events[i].payload.get("spell_id", spell) == spell]
    limit = 2 if spell == "longstrider" and cast.payload.get("slot_level") in (2, 3) else 1
    if not effects or len(effects) > limit:
        return
    names = [actors.get(events[i].target_id, {}).get("name") for i in effects]
    if not all(names) or len({events[i].target_id for i in effects}) != len(effects):
        return
    result = events[effects[0]]
    if spell == "lesser_restoration":
        # Only condition_removed can confirm the cure. Keep the binding for it.
        events[effects[0]] = replace(result, summary=cast.summary)
        events[cast_index] = None
        return

    def confirmed(effect, key, bonus, suffix):
        # Older reaction frames carried only the public result sentence.
        if key in effect.payload:
            return effect.payload[key] == bonus
        return effect.payload.get("carried") is True and effect.summary.endswith(suffix)

    if spell == "longstrider":
        if not all(confirmed(events[i], "speed_bonus_ft", 10, "移速提高 10 英尺。") for i in effects):
            return
        outcome = "、".join(names) + ("的移速各提高" if len(names) == 2 else "的移速提高") + " 10 英尺。"
    elif spell == "shield_of_faith":
        if not confirmed(result, "ac_bonus", 2, "护甲等级提高 2。"):
            return
        outcome = f"{names[0]}的护甲等级提高 2。"
    else:
        amount = result.payload.get("amount")
        if type(amount) is not int or amount < 0:
            return
        subject = names[0] if cast.actor_id != result.target_id else ""
        outcome = f"{subject}恢复了 {amount} 点生命值。"
    events[cast_index] = replace(cast, target_id=result.target_id if len(effects) == 1 else None,
                                 summary=cast.summary.removesuffix("。") + "，" + outcome)
    for i in effects:
        events[i] = None


def _shared_damage(events, group, spell, caster, source, damage_type):
    """A public cast alone cannot establish whether anyone was in the area."""
    level = source.payload.get("slot_level")
    rolls = group.get(f"{spell}_damage", ())
    label = _DAMAGE_NAMES[damage_type]
    if spell == "lands_aid":
        count, sides = 2, 6
    elif spell == "moonbeam":
        count, sides = 2, 10
    elif spell == "spirit_guardians":
        # A later pulse has no cast record. Its own public roll (or the
        # carried total) is the only evidence of the dice used.
        if not rolls and source.payload.get("carried") is True:
            total = source.payload.get("shared_total")
            return f"，共享{label}伤害骰掷出 {total} 点" if type(total) is int and 3 <= total <= 72 else ""
        if len(rolls) != 1 or len(dice := events[rolls[0]].rolls) != 1 or not re.fullmatch(r"[3-9]d8", dice[0].formula):
            return ""
        count, sides = int(dice[0].formula[0]), 8
    elif type(level) is not int:
        return ""
    elif spell in ("fireball", "lightning_bolt") and 3 <= level <= 9:
        count, sides = level + 5, 6
    elif spell == "burning_hands" and 1 <= level <= 9:
        count, sides = level + 2, 6
    elif (spell == "shatter" and 2 <= level <= 9) or (spell == "thunderwave" and 1 <= level <= 9):
        count, sides = level + 1, 8
    else:
        return ""
    formula = f"{count}d{sides}"
    if len(rolls) == 1:
        event = events[rolls[0]]
        if event.actor_id != caster:
            return ""
        if spell == "lightning_bolt" and not event.rolls and event.payload.get("carried") is True:
            # The carrier retains a public roll marker, but never rolls again.
            total = event.payload.get("shared_total")
        elif len(event.rolls) == 1 and event.rolls[0].formula == formula:
            total = event.rolls[0].total
        else:
            return ""
    elif not rolls and source.payload.get("carried") is True:
        # The original die was already projected before the reaction. Never
        # reconstruct its result from HP loss or the number of saving throws.
        total = source.payload.get("shared_total")
        if total is None and spell != "lightning_bolt":
            return f"，共享 {formula} {label}伤害骰"
    else:
        return ""
    if type(total) is int and count <= total <= count * sides:
        return f"，共享{label}伤害骰 {formula} 掷出 {total} 点"
    return ""


def _save_results(events, group, spell, caster, cast=None):
    """Pair each public save with its own post-defense packet, even across a window."""
    damage_type = _SAVE_DAMAGE.get(spell)
    saves = {}
    for i in group.get(f"{spell}_save", ()):
        save = events[i]
        if save.target_id == caster and save.summary:
            saves.setdefault(save.actor_id, []).append(i)
    if not saves:
        return ""
    # An area pulse need not have a spell_cast in this turn. Its first
    # public save carries the shared total after an interruption.
    first = events[group[f"{spell}_save"][0]]
    shared = _shared_damage(events, group, spell, caster, cast or first, damage_type) if damage_type else ""
    heading = _AREA_NAMES.get(spell)
    for i in group.get("damage", ()):
        damage = events[i]
        amount = damage.payload.get("amount")
        matches = saves.get(damage.target_id, ())
        effect = damage.payload.get("spell_id", damage.payload.get("feature_id"))
        if spell == "spirit_guardians" and effect == spell:
            # Alignment is a cast-time decision. Only use a disclosed packet
            # from this pulse, never the caster's current sheet or effect.
            damage_type = damage.payload.get("damage_type")
            if damage_type not in ("radiant", "necrotic"):
                continue
        if (len(matches) != 1 or damage.actor_id != caster
                or effect != spell or damage.payload.get("damage_type") != damage_type
                or type(amount) is not int or amount < 0):
            continue
        save = events[matches[0]]
        if spell == "spirit_guardians" and heading:
            shared = _shared_damage(events, group, spell, caster, first, damage_type)
        summary = _tactical_summary(save, save.summary).removesuffix("。")
        halved = save.payload.get("half", damage.payload.get("half", save.payload.get("success")))
        half = "按半伤结算，" if halved is True and spell != "vicious_mockery" else ""
        label = _DAMAGE_NAMES[damage_type]
        line = f"{summary}，{half}实际受到 {amount} 点{label}伤害"
        if heading:
            if (intro := group.get("announcement")) is not None:
                lead = events[intro]
                events[intro] = replace(lead, summary=lead.summary.removesuffix("。") + shared + "。")
            else:
                line = heading + "生效" + (shared + "。" if shared else "，") + line
            heading = None
        if spell == "vicious_mockery":
            for index in group.get("vicious_mockery_applied", ()):
                effect = events[index]
                if effect.actor_id == caster and effect.target_id == damage.target_id and effect.summary:
                    line += "，下一次攻击检定具有劣势"
                    events[index] = None
                    break
        events[i] = replace(damage, summary=line + "。")
        events[matches[0]] = None
        del saves[damage.target_id]
    return shared


def _m25_cast_line(events, group, cast_index, spell, line):
    if spell == "hypnotic_pattern":
        # This is true even when every creature is hidden or immune.
        return line.removesuffix("。") + "，图纹一闪即逝。"
    # A revived ally can roll initiative between the cast and the outcome.
    # Bind the public result by cast ID, never by proximity.
    indices = group.get("revivified" if spell == "revivify" else "haste", ())
    if len(indices) != 1 or indices[0] <= cast_index:
        return line
    cast, effect = events[cast_index], events[indices[0]]
    if effect.actor_id != cast.actor_id or effect.target_id not in ("pc", "ally") or not effect.summary:
        return line
    outcome = effect.summary
    if spell == "revivify":
        outcome = outcome.removeprefix(cast.summary.partition("施放了")[0])
        if (effect.payload.get("equipment_id") == "revivify_diamond"
                and outcome.startswith("消耗一颗钻石，") and "环法术位，" in line):
            line = line.replace("环法术位，", "环法术位和一颗价值 300 gp 的钻石，", 1)
            outcome = outcome.removeprefix("消耗一颗钻石，")
    elif outcome.endswith("受到加速术强化。"):
        subject = "" if effect.target_id == cast.actor_id else outcome.removesuffix("受到加速术强化。") + "的"
        outcome = subject + "速度翻倍，护甲等级 +2，敏捷豁免具有优势，每回合多一次受限动作。"
    events[indices[0]] = None
    return line.removesuffix("。") + "，" + outcome


def _wand_cast(events, group, index):
    """The level describes the missiles. Only the wand pays for this cast."""
    cast = events[index]
    uses = group.get("wand_used", ())
    if len(uses) != 1 or uses[0] <= index:
        return
    used = events[uses[0]]
    spent = used.payload.get("charges", cast.payload.get("slot_level"))
    left = used.payload.get("charges_left")
    caster, verb, _ = cast.summary.partition("使用魔杖施放了")
    if (not verb or used.actor_id != cast.actor_id or type(spent) is not int or not 1 <= spent <= 3
            or type(left) is not int or not 0 <= left <= 7 - spent):
        return
    line = f"{caster}使用魔法飞弹魔杖，消耗 {spent} 点充能，发射 {spent + 2} 枚飞弹，剩余 {left} 点充能。"
    events[uses[0]] = None
    checks = group.get("wand_exhaustion", ())
    if not left and len(checks) == 1 and checks[0] > uses[0]:
        check = events[checks[0]]
        destroyed = check.payload.get("destroyed")
        if check.actor_id == cast.actor_id and type(destroyed) is bool:
            line += "魔杖随即碎裂。" if destroyed else "魔杖完好。"
            events[checks[0]] = None
    events[index] = replace(cast, summary=line)
    # Shield can resolve between payment and impact. Keep the observed order
    # and do not reconstruct any target list from the continuation.
    for kind in ("missiles_blocked", "damage"):
        for i in group.get(kind, ()):
            hit = events[i]
            if i <= index or hit.actor_id != cast.actor_id or not hit.target_id or not hit.summary:
                continue
            count = hit.payload.get("missile_count")
            number = f" {count} 枚" if type(count) is int and 1 <= count <= spent + 2 else ""
            if kind == "missiles_blocked":
                text = hit.summary.replace("的魔法飞弹", f"的{number}魔法飞弹")
            elif hit.payload.get("damage_type") == "force":
                text = hit.summary.replace("受到 ", f"被{number}飞弹命中，受到 ", 1).replace("点伤害。", "点力场伤害。")
            else:
                continue
            events[i] = replace(hit, summary=text)


def _aid_cast(events, group, index, line):
    """Each beneficiary gets only their observed increase, even on a recast."""
    for i in group.get("aid_applied", ()):
        effect = events[i]
        target = effect.target_id
        name, sep, _ = effect.summary.rpartition("的援助术")
        if i <= index or not sep or target not in ("pc", "ally") or effect.actor_id != events[index].actor_id:
            continue
        bonus, delta = effect.payload.get("bonus"), effect.payload.get("delta")
        if type(bonus) is not int or type(delta) is not int or not 0 <= delta <= bonus:
            continue
        if not delta:
            detail = f"{name}的生命上限加成仍为 {bonus} 点，当前生命值不变。"
        else:
            heals = [j for j in group.get("aid_healed", ()) if index < j < i and events[j]
                     and events[j].target_id == target and events[j].actor_id == effect.actor_id]
            if len(heals) != 1:
                continue
            healed = events[heals[0]]
            gain = healed.payload.get("amount")
            if type(gain) is not int or gain != delta:
                continue
            woke = "，恢复了意识" if healed.payload.get("hp_after") == gain else ""
            detail = f"{name}的当前生命值和生命上限各增加 {gain} 点{woke}。"
            events[heals[0]] = None
        events[i] = None
        line += detail
    return line


def _area_cast(events, group, index, spell, line):
    created = group.get(f"{spell}_created", ())
    if len(created) != 1 or created[0] <= index:
        return line
    area = events[created[0]]
    if area.actor_id != events[index].actor_id or area.actor_id != "pc" or not area.summary:
        return line
    pos = area.payload.get("pos")
    center = ""
    if isinstance(pos, (list, tuple)) and len(pos) == 2 and all(type(v) is int for v in pos):
        center = f"以 {tuple(pos)} 为中心，"
    outcome = "无法发声或施放含言语成分的法术" if spell == "silence" else "地面变为困难地形"
    events[created[0]] = None
    return line.removesuffix("。") + f"，{center}半径 20 尺内{outcome}。"


def _cast_events(result):
    """Join only public records of one cast, including carried reaction facts."""
    rules = result.state.get("meta") or {}
    m25, m26 = rules.get("m25_rules") is True, rules.get("m26_rules") is True
    groups = {}
    previous = None
    events = list(result.events)
    for i, event in enumerate(result.events):
        if event.public is not True:
            continue
        cast_id = event.payload.get("cast_id")
        pulse_id = event.payload.get("pulse_id")
        if isinstance(cast_id, str) and cast_id and (pulse_id is None or type(pulse_id) in (str, int)):
            group = groups.setdefault((cast_id, pulse_id), {})
            if previous is not None:
                lead = result.events[previous]
                if (event.kind in ("lands_aid_save", "moonbeam_save")
                        and lead.kind in ("spell_cast", "feature_used", "moonbeam_moved")
                        and lead.actor_id == event.target_id and lead.payload.get("cast_id") == cast_id):
                    group["announcement"] = previous
                elif (event.kind == "moonbeam_reverted" and event.summary and lead.kind == "wild_shape_ended"
                      and lead.actor_id == event.target_id):
                    # Both events describe a single involuntary reversion.
                    events[previous] = None
                    events[i] = replace(event, payload={**event.payload, "temp_hp": lead.payload.get("temp_hp")})
            group.setdefault(event.kind, []).append(i)
        if event.summary and event.kind not in _SHARED_ROLLS:
            previous = i
    if not groups:
        return result.events
    for (_, pulse_id), group in groups.items():
        casts, metas = group.get("spell_cast", ()), group.get("metamagic_used", ())
        # Movement, entry and turn-end saves may all be in one resolution.
        # Never attribute a different pulse's roll to a later target.
        for area in _AREA_NAMES:
            saves = group.get(f"{area}_save", ())
            if saves and (area == "lands_aid" or pulse_id is not None):
                caster = events[saves[0]].target_id
                if caster:
                    _save_results(events, group, area, caster)
        # Ready pays and announces the cantrip earlier. Only its save and
        # effects belong to this response, with no second cast or payment.
        mockery = group.get("vicious_mockery_save", ())
        if not casts and len(mockery) == 1 and (caster := events[mockery[0]].target_id):
            _save_results(events, group, "vicious_mockery", caster)
        if len(casts) != 1:
            continue
        cast = events[casts[0]]
        meta = events[metas[0]] if len(metas) == 1 else None
        if meta and (meta.actor_id != cast.actor_id or meta.payload.get("spell_id") != cast.payload.get("spell_id")):
            meta = None
        spell = cast.payload.get("spell_id")
        if spell == "lightning_bolt" and not m26:
            continue
        if m26 and spell == "magic_missile" and cast.payload.get("wand_of_magic_missiles") is True:
            _wand_cast(events, group, casts[0])
            continue
        support = result.state.get("companion_id") and spell in _SUPPORT_RESULTS
        spell25 = m25 and spell in ("hypnotic_pattern", "haste", "revivify")
        spell26 = m26 and spell in ("lightning_bolt", "silence", "spike_growth", "aid")
        if not (spell25 or spell26 or support or meta) and spell not in _SAVE_DAMAGE and spell not in (
                "faerie_fire", "healing_word", "dispel_magic", "spirit_guardians", "counterspell"):
            continue
        # An area spell may end in a different lighting state. Its public
        # saves already name any visible Heightened target at cast time.
        actors = ({} if spell25 or spell26 or spell in ("fireball", "spirit_guardians", "counterspell")
                  else result.state.get("actors", {}))
        line = _cast_line(cast, meta, actors)
        if line:
            if spell in _SAVE_DAMAGE and spell not in _AREA_NAMES:
                shared = _save_results(events, group, spell, cast.actor_id, cast)
                line = line.removesuffix("。") + shared + "。"
            elif spell25:
                line = _m25_cast_line(events, group, casts[0], spell, line)
            elif spell26 and spell == "aid":
                line = _aid_cast(events, group, casts[0], line)
            elif spell26:
                line = _area_cast(events, group, casts[0], spell, line)
            events[casts[0]] = replace(cast, summary=line)
            if meta:
                events[metas[0]] = None
            if support:
                _support_cast(events, group, casts[0], spell, result.state.get("actors", {}))
    return (event for event in events if event is not None)


def _fold_hit(parts):
    """Only total a complete, adjacent set of public post-defense packets."""
    riders = []
    for event in parts:
        if event.kind == "damage":
            break
        riders.append(event.kind)
    packets = parts[len(riders):]
    if not riders or not packets or not all(
        e.kind == "damage" and type(e.payload.get("amount")) is int and e.payload["amount"] >= 0
        for e in packets
    ):
        return None
    first, base = parts[0], packets[0]
    name, sep, _ = base.summary.rpartition("受到")
    if not sep:
        return None
    if riders == ["divine_smite"]:
        if len(packets) != 2 or packets[1].payload.get("damage_type", "radiant") != "radiant":
            return None
        caster, marker, _ = first.summary.partition("以至圣斩追加")
        level = first.payload.get("slot_level")
        summary = first.summary
        if marker and first.payload.get("free") is True:
            summary = f"{caster}免费施放了至圣斩。"
        elif marker and first.payload.get("free") is False and type(level) is int and 1 <= level <= 9:
            summary = f"{caster}消耗 {level} 环法术位施放了至圣斩。"
    elif len(set(riders)) == len(riders) and all(kind in _HIT_RIDERS for kind in riders):
        # Slayer is part of the base damage. Mark and Hex are mutually
        # exclusive and each adds one independent, post-defense packet.
        extras = [_EXTRA_PACKETS[k] for k in riders if k in _EXTRA_PACKETS]
        if len(extras) > 1 or len(packets) != 1 + len(extras):
            return None
        if extras and packets[1].payload.get("damage_type", "force") != extras[0]:
            return None
        summary = "触发了" + "和".join(_HIT_RIDERS[kind] for kind in riders) + "。"
    else:
        return None
    total = sum(e.payload["amount"] for e in packets)
    detail = ""
    if (len(packets) > 1 and (base.payload.get("magical_weapon") or base.payload.get("beam_count") == 2)
            and all(e.payload.get("damage_type") in _DAMAGE_NAMES for e in packets)):
        # The first packet's type does not describe the total with Hex,
        # Hunter's Mark, or Divine Smite.
        detail = "（" + "、".join(f"{e.payload['amount']} 点{_DAMAGE_NAMES[e.payload['damage_type']]}"
                                 for e in packets) + "）"
    return (first, summary), (base, f"{name}共受到 {total} 点伤害{detail}。")


def _protected_strike(words, event):
    """The bard targets the source, while the source hits the public victim."""
    index = words.payload.get("strike_index")
    return (words.actor_id == "pc" and words.target_id not in (None, "pc", "ally")
            and words.payload.get("victim_id") == "ally"
            and (event.actor_id, event.target_id) == (words.target_id, "ally")
            and (index is None or event.payload.get("strike_index", index) == index))


def _one_attack(events):
    """Riders can omit the strike metadata. Conflicting public identifiers must never be summed."""
    for field in ("attack_id", "parent_attack_id", "strike_index", "action_source", "mastery"):
        values = (e.payload[field] for e in events if field in e.payload)
        first = next(values, None)
        if any(value != first for value in values):
            return False
    return True


def _group_summaries(events, *, m27=False):
    """Group adjacent public results without combining their dice or durations."""
    def hit_index(event):
        # M27 checks all available identifiers together, including partial
        # metadata on a rider followed by fully identified damage packets.
        return None if m27 else event.payload.get("strike_index")

    def group_key(event):
        amount = event.payload.get("amount")
        if (event.kind == "short_rest_healing" and event.summary
                and type(amount) is int and amount >= 0):
            return event.kind, event.actor_id, event.target_id
        if event.kind in ("web_ignited", "oil_ignited") and event.summary:
            return event.kind, event.actor_id, event.payload.get("cast_id"), event.summary
        if ((event.kind == "repelling_blast"
             or event.kind == "thunderwave_push" and event.payload.get("cast_id")
             or event.kind == "open_hand_push" and type(event.payload.get("strike_index")) is int)
                and event.summary
                and event.payload.get("distance_ft") == 5 and event.payload.get("applied") is not False):
            step = "cast_id" if event.kind == "thunderwave_push" else "strike_index"
            return event.kind, event.actor_id, event.target_id, event.payload.get(step), event.summary
        if (event.kind in ("divine_smite", "damage") or event.kind in _HIT_RIDERS) and event.summary:
            return "hit", event.actor_id, event.target_id, hit_index(event)
        return None

    previous = None
    for key, group in groupby(events, key=group_key):
        prior, previous = previous, None
        if key is None:
            for event in group:
                previous = event
                yield event, event.summary
        elif key[0] in ("web_ignited", "oil_ignited"):
            fires = list(group)
            label = "蛛网燃烧起来了" if key[0] == "web_ignited" else "灯油燃了起来"
            yield fires[0], fires[0].summary if len(fires) == 1 else f"{len(fires)} 格{label}。"
        elif key[0] in ("repelling_blast", "open_hand_push", "thunderwave_push"):
            # Sum observed steps of one strike, never its requested distance.
            steps = list(group)
            limit = 3 if key[0] == "open_hand_push" else 2
            feet = re.search(r"(?<!\d)5(?=\s*(?:英?尺|ft))", steps[0].summary)
            if (2 <= len(steps) <= limit and feet
                    and all(a.payload.get("to_pos") is not None and a.payload["to_pos"] == b.payload.get("from_pos")
                            for a, b in pairwise(steps))):
                line = steps[0].summary
                yield steps[0], line[:feet.start()] + str(len(steps) * 5) + line[feet.end():]
            else:
                for step in steps:
                    yield step, step.summary
        elif key[0] == "hit":
            parts = list(group)
            packets = (prior and prior.summary and (not m27 or _one_attack([prior, *parts])) and all(
                e.kind == "damage" and type(e.payload.get("amount")) is int and e.payload["amount"] >= 0
                for e in parts
            ))
            if packets:
                positive = [e.payload for e in parts if e.payload["amount"]]
                detail = ""
                if all(p.get("damage_type") in _DAMAGE_NAMES for p in positive):
                    detail = "、".join(f"{p['amount']} 点{_DAMAGE_NAMES[p['damage_type']]}" for p in positive)
                # A deflection already states the post-defense total.
                if (prior.kind == "deflect_attacks"
                        and key[2:] == (prior.actor_id, hit_index(prior))
                        and sum(p["amount"] for p in positive) == prior.payload.get("remaining")):
                    if len(positive) > 1 and detail:
                        yield parts[0], f"其中有 {detail}伤害。"
                    continue
                # Cutting Words reports remaining inspiration, never remaining
                # damage. Keep the post-defense packets even if the totals agree.
                same_hit = (prior.kind == "attack_hit"
                            and key[1:] == (prior.actor_id, prior.target_id, hit_index(prior)))
                after_words = prior.kind == "cutting_words_damage" and (
                    _protected_strike(prior, parts[0]) if prior.payload.get("victim_id") == "ally"
                    else key[1:3] == (prior.target_id, prior.actor_id))
                if (same_hit and prior.payload.get("weapon_id") == "giant_wolf_spider_bite"
                        and [e.payload.get("damage_type") for e in parts] == ["piercing", "poison"]):
                    # An immune target still has a settled, zero-damage poison packet.
                    detail = f"{parts[0].payload['amount']} 点穿刺、{parts[1].payload['amount']} 点毒素"
                after_dodge = (prior.kind == "uncanny_dodge" and key[1:3] == (prior.target_id, prior.actor_id)
                               and all(e.payload.get("uncanny_dodge") is True for e in parts))
                if ((same_hit or after_words or after_dodge) and len(parts) == 2 and (detail or not positive)
                        and parts[0].payload.get("damage_type") != parts[1].payload.get("damage_type")
                        and (name := parts[0].summary.partition("受到")[0])
                        and all(e.summary.startswith(name + "受到") for e in parts)):
                    packet = parts[0]
                    absorbed = [e.payload.get("absorbed") for e in parts]
                    if all(type(n) is int and n >= 0 for n in absorbed) and sum(absorbed):
                        packet = replace(packet, payload={**packet.payload, "absorbed": sum(absorbed)})
                    yield packet, f"{name}受到 {detail or '0 点'}伤害。"
                    continue
            if (not m27 or _one_attack(parts)) and (folded := _fold_hit(parts)):
                yield from folded
                continue
            for event in parts:
                # Even partial groups must not present a pre-resistance die
                # total from the rider's summary as damage actually taken.
                label = _HIT_RIDERS.get(event.kind)
                yield event, f"触发了{label}。" if label else event.summary
        else:
            heals = list(group)
            amount = sum(e.payload["amount"] for e in heals)
            yield heals[0], f"消耗 {len(heals)} 枚生命骰，恢复了 {amount} 点生命值。"


_READY_FACTS = {
    "ready_set": "已预备动作，等待触发。",
    "ready_triggered": "预备动作已触发。",
    "ready_used": "已消耗反应，执行预备动作。",
    "ready_passed": "已忽略本次触发，保留反应和预备动作。",
    "ready_expired": "预备动作已失效。",
}


_M27_WEAPON_NAMES = {"longsword_plus_1": "+1 长剑", "longbow_plus_1": "+1 长弓"}
_M27_ATTACK_SOURCES = {"cleave": "顺劈", "nick": "迅击", "light": "副手"}
M27_ATTACK_LABELS = (*_M27_WEAPON_NAMES.values(), *_M27_ATTACK_SOURCES.values())


def _tactical_summary(event, summary, *, party=False, deaths=(), m27=False):
    """Use settled flags, even when opposing sources of Advantage cancel."""
    if not summary:
        return _READY_FACTS.get(event.kind, "")
    if event.kind == "bardic_inspiration_granted":
        die, seconds, uses = (event.payload.get(k) for k in ("die", "remaining_sec", "uses"))
        if type(die) is int and die in (6, 8) and seconds == 3600 and type(uses) is int and uses >= 0:
            return summary.removesuffix("。") + f"（1d{die}，持续 1 小时，激励剩余 {uses} 次）。"
    if (event.kind in ("cutting_words_attack", "cutting_words_damage")
            and len(event.rolls) == 1 and event.rolls[0].formula == "1d8"):
        return summary.replace("以尖刻嘲弄", "以尖刻嘲弄（1d8）", 1)
    companion = event.kind == "companion_level_up" and event.actor_id == "ally"
    if ((companion or event.kind == "level_up" and event.actor_id == "pc")
            and event.payload.get("level") in (4, 5)):
        level = event.payload["level"]
        gains = []
        increases = event.payload.get("ability_increases")
        if level == 5 and event.payload.get("proficiency_bonus") == 3 and "熟练" not in summary:
            gains.append("熟练加值提升至 +3")
        if (level == 4 and (companion or event.payload.get("feat_id") == "ability_score_improvement")
                and isinstance(increases, dict)
                and all(k in ABILITY_NAMES and type(n) is int and n > 0 for k, n in increases.items())
                and sum(increases.values()) == 2):
            gains.extend(f"{label} +{increases[key]}" for key, label in ABILITY_NAMES.items() if key in increases)
        hp = event.payload.get("hp_gain")
        if type(hp) is int and hp > 0:
            # A dying or stable companion can gain capacity without waking.
            gains.append(f"生命上限增加 {hp} 点" if companion else f"生命值和上限各增加 {hp} 点")
        if gains:
            return "，".join([summary.removesuffix("。"), *gains]) + "。"
    if event.kind == "max_hp_reduced":
        loss, maximum = event.payload.get("amount"), event.payload.get("max_hp")
        if type(loss) is int and loss > 0 and type(maximum) is int and maximum >= 0:
            # An anonymous public loss carries no information about its source.
            target = event.target_id or event.actor_id
            recovery = "，完成长休后恢复" if maximum and target not in deaths else ""
            return f"{summary.removesuffix('。')}（降低 {loss} 点{recovery}）。"
    if event.kind == "vicious_mockery_consumed":
        return summary.replace("用掉了恶言相加的下击劣势", "这次攻击受到恶言相加的劣势影响")
    if event.kind in ("font_of_inspiration", "wild_resurgence_shape"):
        rank, left = event.payload.get("slot_level"), event.payload.get("uses")
        if type(rank) is int and rank in (1, 2, 3) and type(left) is int and left > 0:
            return f"{summary.removesuffix('。')}（消耗 1 个 {rank} 环法术位，当前可用 {left} 次）。"
    if event.kind == "wild_resurgence_slot" and event.payload.get("slot_level") == 1:
        return summary.removesuffix("。") + "（消耗 1 次荒野形态）。"
    if event.kind == "sorcerous_restoration":
        current = event.payload.get("current")
        if type(current) is int and current >= 0:
            return f"{summary.removesuffix('。')}（当前 {current} 点）。"
    if event.kind == "sear_undead" and event.payload.get("damage_type", "radiant") == "radiant":
        return summary.replace("受到 ", "因灼烧不死受到 ", 1).replace("点伤害", "点光耀伤害")
    if event.kind == "stunning_strike":
        left = event.payload.get("remaining")
        summary = summary.replace("发动了震慑击", "消耗 1 点专注发动震慑击")
        if type(left) is int and left >= 0:
            summary = f"{summary.removesuffix('。')}（剩余 {left} 点）。"
    if event.kind == "feature_used" and event.payload.get("feature_id") == "lands_aid":
        current = event.payload.get("current")
        cost = "消耗 1 次荒野形态施展了大地之助"
        if type(current) is int and current >= 0:
            cost += f"（剩余 {current} 次）"
        return summary.replace("施展了大地之助", cost)
    if event.kind == "shillelagh_applied" and event.payload.get("duration_sec") == 60:
        return summary.replace("强化了手中的木棍", "用橡棍术强化了手中的木棍，持续 1 分钟")
    if event.kind == "starry_wisp_lit" and event.payload.get("light_radius_ft") == 10:
        return summary.removesuffix("。") + "，照亮周围 10 英尺，施法者下回合结束前无法受益于隐形。"
    if event.kind == "ray_of_frost_slowed" and event.payload.get("speed_penalty_ft") == 10:
        return summary.removesuffix("。") + "，持续至施法者下回合开始。"
    if event.kind in ("wild_shape_started", "wild_shape_ended", "moonbeam_reverted"):
        if event.payload.get("reason") == "new_form":
            return ""  # A direct switch is announced by the new form.
        current, maximum, temp = (event.payload.get(k) for k in ("current", "max", "temp_hp"))
        details = []
        if event.kind == "wild_shape_started":
            duration = event.payload.get("duration_sec")
            if duration in (3600, 7200):
                details.append(f"至多持续 {1 if duration == 3600 else 2} 小时")
            if all(type(n) is int for n in (current, maximum)) and 0 <= current <= maximum:
                details.append(f"荒野形态剩余 {current}/{maximum} 次")
        # Only state the balance. Entering a new form might keep a higher value.
        if type(temp) is int and temp > 0:
            details.append(f"当前临时生命值 {temp} 点")
        if details:
            return "，".join([summary.removesuffix("。"), *details]) + "。"
    if event.kind in ("innate_sorcery_started", "innate_sorcery_ended"):
        uses, bonus = event.payload.get("uses"), event.payload.get("dc_bonus")
        duration = event.payload.get("duration_sec")
        details = []
        if event.kind == "innate_sorcery_started":
            if type(duration) is int and duration > 0:
                details.append(f"持续 {duration} 秒")
            if type(bonus) is int and bonus > 0:
                details.append(f"术士法术豁免 DC +{bonus}")
        elif type(bonus) is int and bonus == 0:
            details.append("术士法术豁免 DC 恢复原值")
        if type(uses) is int and uses >= 0:
            details.append(f"剩余 {uses} 次")
        if details:
            return "，".join([summary.removesuffix("。"), *details]) + "。"
    if event.kind in ("spell_slot_created", "spell_slot_converted"):
        points, slots = event.payload.get("sorcery_points"), event.payload.get("slots_left")
        if all(type(n) is int and n >= 0 for n in (points, slots)):
            return f"{summary.removesuffix('。')}，术法点剩余 {points} 点，同环法术位共 {slots} 个。"
    if event.kind in ("sorcery_points_restored", "bardic_inspiration_restored", "wild_shape_restored"):
        current, maximum = event.payload.get("current"), event.payload.get("max")
        if all(type(n) is int for n in (current, maximum)) and 0 <= current <= maximum:
            return f"{summary.removesuffix('。')}（当前 {current}/{maximum}）。"
    if event.kind in ("attack_hit", "attack_missed") and event.payload.get("flurry_of_blows") is True:
        index = event.payload.get("strike_index")
        if type(index) is int and index in (0, 1) and not re.search(r"第\s*[一二12]\s*击", summary):
            summary = ("第一击，" if index == 0 else "第二击，") + summary
    if event.kind == "damage" and "共受到" not in summary and (
        event.payload.get("deflect_redirect") is True or event.payload.get("shillelagh")
        or event.payload.get("uncanny_dodge") or event.payload.get("magical_weapon") or event.payload.get("life_drain")
        or event.payload.get("beam_count") == 2
        or event.payload.get("wild_shape") or event.payload.get("spell_id") in ("starry_wisp", "ray_of_frost")
    ):
        kind = _DAMAGE_NAMES.get(event.payload.get("damage_type"))
        if kind:
            summary = summary.replace("点伤害", f"点{kind}伤害")
    if event.kind == "deflect_attacks" and len(event.rolls) == 1:
        # The roll may exceed the entire hit. Only the finalized public event
        # can give the amount prevented and the damage left after defenses.
        reduced, remaining = event.payload.get("reduced"), event.payload.get("remaining")
        subject, marker, _ = summary.partition("拨挡攻击")
        if marker and all(type(n) is int and n >= 0 for n in (reduced, remaining)):
            summary = (f"{subject}拨挡攻击掷出 {event.rolls[0].total}，"
                       f"实际减免 {reduced} 点，剩余 {remaining} 点伤害。")
    if event.kind == "open_hand_save":
        technique = {"push": "推击", "topple": "击倒"}.get(event.payload.get("technique"))
        if technique and technique not in summary:
            summary = summary.replace("豁免", technique + "豁免", 1)
    if event.kind == "redirect_save" and event.payload.get("success") is True and summary.endswith("豁免成功。"):
        summary = summary.removesuffix("。") + "，免受反制伤害。"
    labels = []
    if event.kind == "initiative" and event.payload.get("alert_feat") is True and "警觉" not in summary:
        labels.append("警觉")
    if event.kind == "damage" and event.payload.get("savage_attacker") is True and "凶猛攻击者" not in summary:
        labels.append("凶猛攻击者")
    if event.kind in ("hunters_mark_applied", "hex_applied"):
        # Only the initial cast spends a slot. Favored Enemy applies to Mark alone.
        free, level = event.payload.get("free"), event.payload.get("slot_level")
        if event.kind == "hunters_mark_applied" and free is True and "免费" not in summary:
            labels.append("免费")
        elif ((free is False or event.kind == "hex_applied")
              and type(level) is int and 1 <= level <= 9 and "环" not in summary):
            labels.append(f"消耗 {level} 环法术位")
    elif event.kind in ("attack_hit", "attack_missed"):
        beam = event.payload.get("beam_index")
        if (event.payload.get("spell_id") == "eldritch_blast" and event.payload.get("beam_count") == 2
                and type(beam) is int and beam in (1, 2)):
            summary = ("第一束，" if beam == 1 else "第二束，") + summary
        if event.payload.get("weapon_instance_id") == "mace_plus_1" and "+1 钉头锤" not in summary:
            labels.append("+1 钉头锤")
        if m27:
            # A mastery on the opening strike does not mean the optional
            # follow-up was taken. Name only the settled source and instance.
            instance = event.payload.get("weapon_instance_id")
            weapon = _M27_WEAPON_NAMES.get(instance)
            if weapon and weapon not in summary and event.payload.get("weapon_id") in (
                    None, instance.removesuffix("_plus_1")):
                labels.append(weapon)
            source = _M27_ATTACK_SOURCES.get(event.payload.get("action_source"))
            if source and source not in summary:
                labels.append(source)
        bite = {"wolf_bite": "狼咬", "giant_wolf_spider_bite": "巨狼蛛噬咬"}.get(event.payload.get("weapon_id"))
        if bite and bite not in summary:
            labels.append(bite)
        for flag, label in (("reckless", "鲁莽"), ("thrown", "投掷"), ("sacred_weapon", "圣化"),
                            ("innate_sorcery", "天生魔力"), ("shillelagh", "橡棍术")):
            if event.payload.get(flag) is True and label not in summary:
                labels.append(label)
        if party and event.actor_id in ("pc", "ally"):
            # A consumed source may have cancelled disadvantage. Do not claim
            # the final roll had advantage or repeat it for help_consumed.
            for flag, label in (("help", "协助"), ("pack_tactics", "集群战术")):
                if event.payload.get(flag) is True and label not in summary:
                    labels.append(label)
    elif event.kind == "saving_throw" or event.kind.endswith("_save"):
        if event.kind in _SPELL_SAVES:
            summary = re.sub(r"(DEX|CON|WIS)(?=豁免)", lambda m: ABILITY_NAMES[m[1].lower()], summary)
            if event.kind == "life_drain_save":
                summary = "面对生命汲取，" + summary
            elif event.kind == "ghoul_paralysis_save":
                summary = "遭到食尸鬼爪击后，" + summary
            if event.kind == "shatter_save" and event.payload.get("construct_disadvantage") is True and "劣势" not in summary:
                labels.append("构装体劣势")
        if (event.kind in _SPELL_SAVES
                or event.kind in ("saving_throw", "grease_save", "web_save", "entangle_save")
                and (event.payload.get("heightened") is True or event.payload.get("innate_sorcery") is True)):
            dc = event.payload.get("dc")
            if type(dc) is int and dc > 0 and "DC " not in summary:
                labels.append(f"DC {dc}")
        for flag, label in (("danger_sense", "危险感知"), ("heightened", "极效"), ("innate_sorcery", "天生魔力")):
            if event.payload.get(flag) is True and label not in summary:
                labels.append(label)
    if event.kind in ("hex_applied", "hex_moved"):
        ability = ABILITY_NAMES.get(str(event.payload.get("ability")))
        if ability and "检定" not in summary:
            labels.append(f"{ability}检定具有劣势")
    if event.kind == "dark_ones_blessing" and "黑暗赐福" not in summary:
        summary = summary.replace("获得了", "因黑暗赐福获得了", 1)
    if event.kind == "stable_recovered" and "苏醒" not in summary:
        summary = summary.replace("恢复了", "苏醒，恢复了", 1)
        seconds = event.payload.get("seconds")
        if type(seconds) is int and seconds > 0:
            hours, rest = divmod(seconds, 3600)
            minutes, seconds = divmod(rest, 60)
            elapsed = " ".join(f"{n} {unit}" for n, unit in ((hours, "小时"), (minutes, "分钟"), (seconds, "秒")) if n)
            summary = f"{elapsed}后，{summary}"
    if event.kind in ("attack_hit", "attack_missed", "saving_throw", "hellish_rebuke_save",
                      "redirect_save", "burning_hands_save", "faerie_fire_save", "fireball_save", "lightning_bolt_save"):
        bonus = event.payload.get("cover_bonus")
        if type(bonus) is int and bonus in (2, 5) and "掩护" not in summary:
            labels.append(f"掩护 +{bonus}")
    if labels:
        return f"{summary.removesuffix('。')}（{'、'.join(labels)}）。"
    if "炉渣" not in summary and (
        event.kind == "ember_damage" or event.kind == "damage" and event.payload.get("source") == "ember"
    ):
        return summary.removesuffix("。") + "（炽热炉渣）。"
    return summary


def _m25_summary(event, summary):
    """Use the public event, not the spell's remaining targets or final visibility."""
    kind, data = event.kind, event.payload
    if kind == "hypnotic_pattern_save" and summary and data.get("success") is False:
        return summary.removesuffix("。") + "，陷入魅惑与失能，速度降为 0。"
    if kind == "cunning_strike_save" and summary and data.get("success") is True:
        return summary.removesuffix("。") + "，避开了绊倒。"
    if kind == "sneak_attack" and data.get("cunning_strike") is True:
        formula = event.rolls[0].formula if len(event.rolls) == 1 else data.get("formula")
        total = data.get("raw_amount")
        if formula in ("2d6", "3d6", "4d6", "6d6") and type(total) is int:
            return f"偷袭 {formula} 掷出 {total} 点。"
    if kind == "haste_lethargy" and summary:
        return summary.removesuffix("。") + "，失能且速度为 0，持续至其下一回合结束。"
    if (kind == "resource_spent" and event.actor_id in ("pc", "ally")
            and data.get("resource") == "haste_action" and not summary):
        return "战友使用了加速动作。" if event.actor_id == "ally" else "你使用了加速动作。"
    if kind == "effect_ended" and not summary:
        effect, reason = data.get("effect"), data.get("reason")
        if effect == "hypnotic_pattern":
            # A single concentration ends many child effects. Don't enumerate
            # them, or infer a private awakening from a change in their count.
            if event.target_id is not None:
                return "受伤使目标摆脱了催眠图纹。" if reason == "damage" else ""
            if event.actor_id == "pc":
                return "你结束了对催眠图纹的专注。" if reason == "voluntary" else "你对催眠图纹的专注结束了。"
        if effect == "haste_lethargy" and event.actor_id in ("pc", "ally"):
            return "战友的加速术反噬结束了。" if event.actor_id == "ally" else "你的加速术反噬结束了。"
    return summary


def _m26_summary(event, summary):
    data = event.payload
    if not summary:
        return summary
    if (event.kind == "spike_growth_damage" or event.kind == "damage" and data.get("spike_growth") is True):
        # One packet per actual step. Never infer distance from a movement budget.
        if "荆棘" not in summary:
            summary = summary.replace("受到 ", "被荆棘刺中，受到 ", 1)
        return summary.replace("点伤害。", "点穿刺伤害。")
    if event.kind == "aid_ended" and event.target_id in ("pc", "ally"):
        name, sep, _ = summary.rpartition("的援助术")
        hp, maximum, bonus = (data.get(key) for key in ("hp_after", "max_hp", "bonus"))
        if sep and all(type(n) is int and n >= 0 for n in (hp, maximum, bonus)) and hp <= maximum:
            change = f"加成降至 {bonus} 点" if bonus else "加成结束"
            return f"{name}的援助术{change}，当前生命值 {hp}/{maximum}。"
    if event.kind == "wand_recharged" and event.actor_id == "pc":
        left = data.get("charges_left")
        if type(left) is int and 1 <= left <= 7:
            return summary.removesuffix("。") + f"，现有 {left}/7 点充能。"
    return summary


def _narration_events(result: Resolution):
    """Expose only committed summaries and the keys needed to group adjacent events."""
    if result.status != "committed":
        return
    survived = set()
    stunned = set()
    self_healer = None
    traps = result.state.get("traps", {})
    player = result.state.get("player_id", "pc")
    party = bool(result.state.get("companion_id"))
    lighting = lighting_enabled(result.state)
    druid = result.state.get("actors", {}).get(player, {}).get("class_id") == "druid"

    def disclosed(event):
        event_id = event.payload.get("event_id")
        if event.public is not True or type(event_id) is not int or event_id < 0:
            return False
        # The reaction prompt already announced the attempt. Once settled,
        # either the interruption or the actual cast describes what happened.
        if event.kind == "spell_declared":
            return False
        if (event.kind in ("item_attuned", "item_unattuned") and event.actor_id == "pc"
                and event.payload.get("carried") is True and not event.payload.get("reason")):
            # Already announced when the first Hit Die choice was shown.
            return False
        if (event.kind in ("sorcerous_restoration", "bardic_inspiration_restored") and event.actor_id == "pc"
                and event.payload.get("carried") is True and meta.get("m23_rules") is True):
            # The first Hit Die prompt announced this recovery.
            return False
        # A shared roll contributes only through a matched cast with a public save.
        if event.kind in _SHARED_ROLLS:
            return False
        if event.kind.startswith("trap_") or event.kind == "disarm_trap":
            trap_id = event.payload.get("trap_id")
            if trap_id is not None:
                return traps.get(trap_id, {}).get("discovered") is True
        return True

    meta = result.state.get("meta") or {}
    m25, m26 = meta.get("m25_rules") is True, meta.get("m26_rules") is True
    m27 = meta.get("m27_rules") is True
    if party or lighting or m25 or m26 or m27 or any(meta.get(k) is True for k in ("m22_rules", "m23_rules", "m24_rules")):
        # Inserting an unseen AI step must not change the grouping of public
        # facts. Visibility is fixed at event time, not at the end of the turn.
        result = replace(result, events=tuple(
            e for e in result.events if (disclosed(e) or e.public is True and e.kind in _SHARED_ROLLS)
            and not (type(e.payload.get("event_id")) is int and e.payload["event_id"] < 0)
        ))
    # A second strike can kill a drained creature in this same public batch.
    # Never infer its fate from the private roster or a later visibility change.
    deaths = {e.actor_id for e in result.events if e.public is True and (
        e.kind == "died" or e.kind == "death_save" and e.payload.get("dead") is True
    )}
    batches = groupby(_cast_events(result), key=disclosed)
    facts = (fact for visible, batch in batches if visible for fact in _group_summaries(batch, m27=m27))
    for event, summary in facts:
        # A check is public even on a miss. Never echo a hidden target,
        # discovery DC or count from a search, even in a diagnostic summary.
        if event.kind == "search_check":
            if event.summary:
                found = any((e.kind == "trap_discovered" or m26 and e.kind == "spike_growth_revealed")
                            and disclosed(e) for e in result.events)
                text = "你仔细搜查了周围。" if found else "你仔细搜查了周围，没有新的发现。"
                yield replace(event, target_id=None, payload={}), text
            continue
        if event.kind == "effect_started" and event.payload.get("effect") == "stunning_strike":
            stunned.add((event.actor_id, event.target_id))
        elif event.kind == "stunning_strike" and (event.actor_id, event.target_id) in stunned:
            # Immunity can prevent Stunned even after a failed save.
            event = replace(event, payload={**event.payload, "applied": True})
            stunned.discard((event.actor_id, event.target_id))
        elif event.kind == "effect_started" and event.payload.get("effect") == "ghoul_claw":
            summary = "陷入麻痹，持续至受击者下回合结束。"
        # Fortitude changes the result of this damage packet only. A later
        # hit in the same command can still drop the same creature.
        if event.kind in ("damage", "sear_undead") or m26 and event.kind == "spike_growth_damage":
            survived.discard(event.target_id)
        elif event.kind == "undead_fortitude_save" and event.payload.get("survived") is True:
            survived.add(event.actor_id)
        elif event.kind in ("downed", "died") and event.actor_id in survived:
            continue
        elif m26 and event.kind == "died" and summary.endswith("倒下了。"):
            summary = summary.removesuffix("倒下了。") + "已经阵亡。"
        elif (event.kind == "shove_prone" and event.payload.get("applied") is False
              and "推倒" in event.summary):
            # Keep explicit immunity/already-prone outcomes, never claim a new fall.
            continue
        elif (event.kind in ("open_hand_topple", "open_hand_push", "open_hand_addle")
              and event.payload.get("applied") is False
              and not any(word in summary for word in ("免疫", "已倒地", "未", "无法"))):
            summary = "散打技法未生效。"
        if (event.kind == "effect_ended" and not summary and event.payload.get("reason") == "voluntary"
                and event.actor_id == result.state.get("player_id", "pc")):
            # A voluntary release discloses the player's spell only.
            spell = {"hunters_mark": "猎人印记", "entangle": "纠缠术", "hex": "脆弱诅咒",
                     "faerie_fire": "妖火", "moonbeam": "月华之光",
                     "spirit_guardians": "灵体守卫"}.get(event.payload.get("effect"))
            if m26 and not spell:
                spell = {"silence": "沉默术", "spike_growth": "荆棘丛生"}.get(event.payload.get("effect"))
            if spell:
                summary = f"你结束了对{spell}的专注。"
        summary = _tactical_summary(event, summary, party=party, deaths=deaths, m27=m27)
        if m25:
            summary = _m25_summary(event, summary)
        if m26:
            summary = _m26_summary(event, summary)
        if lighting:
            summary = _lighting_summary(event, summary)
        if (summary and event.kind == "damage"
                and (druid and event.target_id == player or event.payload.get("life_drain"))):
            absorbed = event.payload.get("absorbed")
            if type(absorbed) is int and absorbed > 0:
                summary = summary.removesuffix("。") + f"，其中临时生命值吸收了 {absorbed} 点。"
        elif druid and summary and event.kind == "concentration_save" and event.actor_id == player:
            summary = summary.replace("CON豁免", "专注豁免")
        # A previously hidden target can have a public reveal with no public save.
        # Never look up the private target list to augment either event.
        if event.kind == "faerie_fire_save" and summary and event.payload.get("success") is False:
            summary = summary.removesuffix("。") + "，身上泛起微光。"
        if not summary and event.kind == "help_expired" and party:
            summary = "协助创造的攻击机会已结束。"
        if not summary:
            continue
        if (event.kind == "attack_hit" and event.payload.get("spell_id") == "eldritch_blast"
                and event.actor_id == result.state.get("player_id", "pc")
                and "agonizing_blast" in result.state.get("actors", {}).get(event.actor_id, {}).get("traits", ())
                and "苦痛魔爆" not in summary):
            summary = summary.removesuffix("。") + "（苦痛魔爆）。"
        if (event.kind == "lands_aid_heal" or event.kind == "healed" and self_healer is not None
                and self_healer == event.actor_id == event.target_id):
            # Use the capped gain, not a die total or the points spent.
            amount = event.payload.get("amount")
            if type(amount) is int and amount >= 0:
                name, _, _ = summary.rpartition("恢复了")
                summary = f"{name}恢复了 {amount} 点生命值。"
        healing_word = event.kind == "spell_cast" and event.payload.get("spell_id") == "healing_word"
        self_healer = event.actor_id if healing_word or event.kind in ("potion_used", "lay_on_hands") else None
        yield event, summary


def _paired_aid(lead, result):
    """A check, spell or feature alone does not establish successful treatment."""
    if lead.actor_id != result.actor_id:
        return False
    if any(lead.payload.get(k) != result.payload.get(k) for k in ("cast_id", "pulse_id")):
        return False
    if result.kind == "lands_aid_heal":
        return (lead.kind == "feature_used" and lead.payload.get("feature_id") == "lands_aid"
                and bool(lead.payload.get("cast_id")))
    if lead.target_id != result.target_id:
        return False
    if result.kind == "stabilized":
        return lead.kind == "stabilize_check" and lead.payload.get("success") is True
    if result.kind == "healed":
        if lead.kind == "potion_used":
            return lead.actor_id == "pc" and lead.target_id == "ally"
        return lead.kind == "lay_on_hands" and lead.payload.get("mode", "heal") == "heal"
    if result.kind == "condition_removed" and result.payload.get("source_feature", lead.kind) == lead.kind:
        if lead.kind == "lay_on_hands":
            return lead.payload.get("mode") == "cure_poison" and result.payload.get("condition") == "poisoned"
        return lead.kind == "lesser_restoration" and result.payload.get("condition") == lead.payload.get("condition")
    return False


def _party_summaries(facts, actors, *, m22=False, m26=False):
    """Combine only public facts with matching helper and beneficiary IDs."""
    previous = None
    for event, summary in facts:
        actor, target, data = event.actor_id, event.target_id, event.payload
        if event.kind == "help_granted":
            summary = summary.replace("为队友创造攻击机会", "协助队友在下次攻击该目标时获得优势")
        elif event.kind == "stabilize_check" and type(data.get("success")) is bool:
            dc = "（DC 10）" if data.get("dc") == 10 else ""
            outcome = "成功" if data["success"] else "失败"
            summary = summary.removesuffix("。") + f"{dc}，检定{outcome}。"
        elif event.kind == "death_save" and type(data.get("success")) is bool:
            outcome = "成功" if data["success"] else "失败"
            if data.get("dead") is True:
                outcome += "，已经阵亡"
            elif data.get("stable") is True:
                outcome += "，伤势已稳定"
            summary = summary.removesuffix("。").replace("进行了死亡豁免", "的死亡豁免") + outcome + "。"
        elif event.kind == "short_rest_healing" and summary.startswith("消耗 "):
            name = event.summary.rpartition("恢复了")[0] if m22 else actors.get(actor, {}).get("name", "")
            summary = name + summary
        elif event.kind in ("healed", "lands_aid_heal"):
            gain = data.get("amount")
            # A fed ally can leave sight before a later prompt resolves. The
            # healing event, not the final party roster, names the recipient.
            name = summary.rpartition("恢复了")[0] if m22 else actors.get(target, {}).get("name")
            if name and type(gain) is int and gain >= 0:
                summary = f"{name}恢复了 {gain} 点生命值。"
        if previous:
            lead, line = previous
            if (not m26 and event.kind == "adventure_defeated" and lead.kind == "death_save"
                    and lead.payload.get("dead")):
                previous = lead, line.replace("，已经阵亡。", "。")
            if _paired_aid(lead, event):
                summary = line.removesuffix("。") + "，" + summary
                if (lead.kind == "potion_used" and type(data.get("amount")) is int
                        and data["amount"] > 0 and data.get("hp_after") == data["amount"]):
                    summary = summary.removesuffix("。") + "，苏醒了。"
            else:
                yield previous
        previous = event, summary
    if previous:
        yield previous


def _lighting_summary(event, summary):
    data = event.payload
    spell, dc, success = data.get("spell_id"), data.get("dc"), data.get("success")
    if (event.kind == "effect_ended" and data.get("reason") == "incapacitated"
            and data.get("effect") in ("hold_person", "spiritual_weapon")):
        return f"施法者失能，{DEFAULT_RULES.spells[data['effect']].zh}的专注中断。"
    if not summary:
        return summary
    if event.kind in ("attack_hit", "attack_missed"):
        label = ("灵体武器" if spell == "spiritual_weapon" else
                 "契约之刃" if data.get("weapon_id") == "pact_blade" else "")
        if label and label not in summary:
            return summary.removesuffix("。") + f"（{label}）。"
    if type(dc) is int and type(success) is bool:
        if event.kind == "saving_throw" and spell == "hold_person":
            line = summary.replace("WIS豁免", "感知豁免").removesuffix("。")
            outcome = "" if success else "，处于麻痹状态"
            return f"{line}（定身术 DC {dc}）{outcome}。"
        if event.kind == "concentration_save" and data.get("broken", not success) is (not success):
            who, sep, _ = summary.partition("的CON豁免")
            if sep and 10 <= dc <= 30:
                # Never recover a spell from the actor's current concentration.
                name = data.get("spell_name")
                if not any(s.zh == name and spell in (None, key) for key, s in DEFAULT_RULES.spells.items()):
                    name = ""
                effect = f"{name}的" if name else ""
                result = f"成功，维持了{effect}专注" if success else f"失败，{effect}专注中断"
                return f"{who}的体质豁免（DC {dc}）{result}。"
    return summary


def _inspired_checks(facts):
    """Only the settled result, after a possible Shield, determines success."""
    pending = None
    for event, summary in facts:
        if pending:
            grant, detail = pending
            test = grant.payload.get("test_kind")
            same = (event.actor_id, event.target_id) == (grant.actor_id, grant.target_id)
            if same and event.kind == "attack_roll" and test == "attack":
                continue  # The total already includes the inspiration die.
            if (test == "attack" and event.kind == "spell_cast" and event.actor_id == grant.target_id
                    and event.payload.get("spell_id") == "shield"):
                pending = grant, detail.removesuffix("。") + "，" + summary
                continue
            if (same and (test == "attack" and event.kind in ("attack_hit", "attack_missed")
                          or test == "death_save" and event.kind == "death_save"
                          or test == "saving_throw" and (event.kind == "saving_throw" or event.kind.endswith("_save")))
                    or test == "saving_throw" and event.kind == "damage"
                    and (event.target_id, event.actor_id) == (grant.actor_id, grant.target_id)
                    and "豁免" in summary):
                summary = detail.removesuffix("。") + "，" + summary
            else:
                yield pending
            pending = None
        if event.kind == "bardic_inspiration_used" and event.actor_id == "ally":
            before, bonus, after = (event.payload.get(k) for k in ("before_total", "die_roll", "after_total"))
            if (all(type(n) is int for n in (before, bonus, after)) and 1 <= bonus <= 8 and before + bonus == after):
                pending = event, f"诗人激励加掷 {bonus} 点（{before} → {after}）。"
                continue
        yield event, summary
    if pending:
        yield pending


def _lighting_facts(facts):
    """Join only disclosed facts. Never look up a cast's targets or a summon's owner."""
    rows = []
    for event, summary in facts:
        kind = event.kind
        spell = event.payload.get("spell_id")
        actor, target = event.actor_id, event.target_id
        attack = kind in ("attack_hit", "attack_missed")
        if rows and attack and spell == "spiritual_weapon":
            roll, line = rows[-1]
            if roll.kind == "attack_roll" and (roll.actor_id, roll.target_id) == (actor, target):
                rows.pop()
                summary = line.removesuffix("。") + ("，命中" if kind == "attack_hit" else "，未命中")
                summary += "（灵体武器）。"
        if rows:
            lead, line = rows[-1]
            prior_spell = lead.payload.get("spell_id")
            same_cast = (lead.payload.get("cast_id") and lead.payload["cast_id"] == event.payload.get("cast_id"))
            same_actor = lead.actor_id == actor
            if (lead.kind == "damage" and kind == "concentration_save"
                    and lead.target_id == actor and "专注" in summary):
                name, sep, _ = line.partition("受到")
                if sep and name:
                    summary = summary.removeprefix(name.removesuffix("共") + "的")
                rows[-1] = lead, line.removesuffix("。") + "，" + summary
                continue
            if (lead.kind == "spell_cast" and prior_spell == spell == "hold_person"
                    and kind == "saving_throw" and lead.actor_id == target and same_cast):
                rows.pop()
                summary = line.removesuffix("。") + "，" + summary.replace("（定身术 DC ", "（DC ")
            elif (lead.kind == "spell_cast" and prior_spell == "spiritual_weapon" and same_actor
                  and kind == "summon_created" and same_cast and "灵体武器" in summary):
                rows.pop()  # The public summon announcement already names the spell.
            elif (lead.kind == "summon_created" and spell == "spiritual_weapon" and attack
                  and same_actor and same_cast and "灵体武器" in line):
                rows.pop()
                caster = line.partition("在 ")[0]
                outcome = summary.removeprefix(caster).removeprefix("的").removesuffix("（灵体武器）。")
                summary = line.removesuffix("。") + "，" + outcome + "。"
            elif (lead.kind == "spell_cast" and prior_spell == spell == "fire_bolt" and same_actor
                  and attack and "火焰箭" in summary and ("brazier_ignite" in event.payload or "火盆" in summary)):
                rows.pop()
                summary = line.removesuffix("。") + "，" + summary.partition("火焰箭")[2]
            elif (lead.kind == "attack_hit" and prior_spell == "fire_bolt" and same_actor
                  and kind == "brazier_changed" and target == lead.target_id and event.payload.get("lit") is True):
                rows.pop()
                summary = line.removesuffix("。") + "，火盆燃了起来。"
        rows.append((event, summary))
    return rows


def _dispel_outcome(rows, event, summary):
    """Name only spells whose removal the kernel publicly confirmed."""
    spells = summary.partition("解除了")[2].removesuffix("。")
    if not spells:
        return "没有看到法术消散的迹象。" if summary == "没有可公开确认的法术被解除。" else summary
    if (len(rows) >= 2 and event.target_id is None and rows[-2][0].kind == "spell_cast"
            and rows[-2][0].actor_id == event.actor_id and rows[-2][0].payload.get("spell_id") == "dispel_magic"):
        previous, line = rows[-1]
        # A single selected summon or cloud may announce its own dismissal.
        if (previous.payload.get("reason") == "dispelled"
                and (previous.kind, spells, line) in (
                    ("summon_ended", "灵体武器", "灵体武器消散了。"),
                    ("fog_cloud_ended", "云雾术", "云雾散去了。"),
                )):
            rows.pop()
            return line
    prefix = "目标身上的" if event.target_id is not None else ""
    return f"{prefix}{spells}随之消散。"


def _progression_facts(facts):
    """Join public facts without consulting the current roster or initiative order."""
    rows = []
    for event, summary in facts:
        if event.kind == "dispel_magic":
            summary = _dispel_outcome(rows, event, summary)
        elif event.kind == "counterspell_resolved" and event.payload.get("blocked") is True:
            spell = DEFAULT_RULES.spells.get(event.payload.get("spell_id"))
            if spell:
                summary = summary.replace("的施法。", f"的{spell.zh}。")
        # Recharge can precede its short_rest event, even after attunement.
        # Keep both bindings when moving the recovery behind the rest.
        recovery = None
        if (event.kind == "short_rest" and rows and rows[-1][0].kind == "bardic_inspiration_restored"
                and rows[-1][0].actor_id == event.actor_id):
            recovery = rows.pop()
        if event.kind == "initiative_swapped" and (event.actor_id, event.target_id) == ("pc", "ally"):
            # A resumed window can also carry both original initiative rolls.
            # Retain other public rolls and state only the exchanged scores.
            start = len(rows)
            while start and rows[start - 1][0].kind == "initiative":
                start -= 1
            rows[start:] = [r for r in rows[start:] if r[0].actor_id not in ("pc", "ally")]
            pc, ally = event.payload.get("initiative"), event.payload.get("ally_initiative")
            if type(pc) is int and type(ally) is int:
                summary = summary.removesuffix("。") + f"（你 {pc}，战友 {ally}）。"
        if rows:
            lead, line = rows[-1]
            same_cast = lead.payload.get("cast_id") and lead.payload["cast_id"] == event.payload.get("cast_id")
            join = False
            if (lead.kind in ("item_attuned", "item_unattuned") and event.kind == "short_rest"
                    and lead.actor_id == event.actor_id == "pc" and not lead.payload.get("reason")):
                name = summary.removesuffix("完成了短休。")
                if name and line.startswith(name + "与"):
                    line, summary = summary, line.removeprefix(name)
                join = True
            elif (lead.kind == "cutting_words_attack" and event.kind in ("attack_hit", "attack_missed")
                  and _protected_strike(lead, event)):
                # The final attack carries cover, weapon and the actual hit result.
                line = line.removesuffix("。").removesuffix("，改判未命中").removesuffix("，仍然命中")
                victim = lead.payload.get("victim_name")
                if isinstance(victim, str) and victim and victim not in line and victim not in summary:
                    line = f"为保护{victim}，{line}"
                join = True
            elif (lead.kind == "attack_hit" and event.kind == "cutting_words_damage"
                  and _protected_strike(event, lead)):
                if "strike_index" in lead.payload and "strike_index" not in event.payload:
                    event = replace(event, payload={**event.payload, "strike_index": lead.payload["strike_index"]})
                join = True
            elif (lead.kind == "cutting_words_damage" and event.kind == "damage"
                  and _protected_strike(lead, event)):
                join = True
            elif (lead.kind == "spell_cast" and lead.payload.get("spell_id") == "spirit_guardians"
                  and event.kind == "spirit_guardians_started" and same_cast and lead.actor_id == event.actor_id):
                summary = "灵体随你移动，周围 15 英尺内未受保护的生物移速减半。"
                join = True
            elif (lead.kind == "spell_cast" and lead.payload.get("spell_id") == "counterspell"
                  and event.kind == "counterspell_save" and lead.actor_id == event.target_id and same_cast):
                line = line.replace("消耗 ", "消耗反应和 ", 1)
                join = True
            elif (lead.kind == "counterspell_save" and event.kind == "counterspell_resolved" and same_cast
                  and (lead.actor_id, lead.target_id) == (event.target_id, event.actor_id)
                  and type(lead.payload.get("success")) is bool
                  and event.payload.get("blocked") is (not lead.payload["success"])):
                join = True
            elif (lead.kind == "ghoul_paralysis_save" and event.kind == "effect_started"
                  and event.payload.get("effect") == "ghoul_claw" and lead.payload.get("success") is False
                  and (lead.actor_id, lead.target_id) == (event.target_id, event.actor_id)):
                summary = "因此" + summary
                join = True
            elif (lead.kind == "life_drain_save" and event.kind == "damage" and event.payload.get("life_drain")
                  and lead.payload.get("success") is False
                  and (lead.actor_id, lead.target_id) == (event.target_id, event.actor_id)):
                name, sep, _ = summary.partition("受到")
                if sep and name and name + "的体质" in line:
                    summary = summary.removeprefix(name)
                join = True
            elif (event.kind == "max_hp_reduced" and (
                    lead.kind == "damage" and lead.payload.get("life_drain")
                    and (lead.actor_id, lead.target_id) == (event.actor_id, event.target_id)
                    or lead.kind == "health_loss" and lead.actor_id == event.actor_id and event.target_id is None)):
                name, sep, rest = summary.partition("的生命上限")
                if sep and name and name in line:
                    summary = "生命上限" + rest
                join = True
            elif (lead.kind == "stunning_strike_save" and event.kind == "stunning_strike"
                  and (lead.actor_id, lead.target_id) == (event.target_id, event.actor_id)
                  and type(lead.payload.get("success")) is bool
                  and lead.payload["success"] is event.payload.get("success", lead.payload["success"])
                  and lead.payload.get("dc") == event.payload.get("dc", lead.payload.get("dc"))):
                line, summary = summary, line
                if lead.payload["success"]:
                    summary = (summary.removesuffix("。") + "，至武僧下回合开始，速度减半，"
                               "针对它的下一次攻击检定具有优势。")
                elif event.payload.get("applied") is True:
                    summary = summary.removesuffix("。") + "，陷入震慑，持续至武僧下回合开始。"
                elif event.payload.get("applied") is False:
                    summary = summary.removesuffix("。") + "，但未陷入震慑。"
                join = True
            elif (lead.kind == "attack_hit" and event.kind == "uncanny_dodge"
                  and (lead.actor_id, lead.target_id) == (event.target_id, event.actor_id)):
                join = True
            elif (lead.kind == "uncanny_dodge" and event.kind == "damage"
                  and event.payload.get("uncanny_dodge") is True
                  and (lead.actor_id, lead.target_id) == (event.target_id, event.actor_id)):
                name, sep, _ = summary.partition("受到")
                if sep and name and name + "以直觉闪避" in line:
                    summary = summary.removeprefix(name)
                join = True
            elif (lead.kind == "undead_turned" and event.kind == "sear_undead"
                  and (lead.actor_id, lead.target_id) == (event.actor_id, event.target_id)):
                summary = summary.removeprefix(line.partition("受到驱散")[0])
                event = lead  # Retain the binding to the preceding Turn Undead save.
                join = True
            elif (lead.kind == "spell_cast" and lead.payload.get("spell_id") == "dispel_magic"
                  and event.kind == "dispel_magic" and lead.actor_id == event.actor_id
                  and event.payload.get("cast_id", lead.payload.get("cast_id")) == lead.payload.get("cast_id")):
                join = True
            if join:
                rows.pop()
                summary = line.removesuffix("。") + "，" + summary
        rows.append((event, summary))
        if recovery:
            rows.append(recovery)
    return rows


def _free_move(rows, actor, feature, summary):
    """Join only a visible endpoint to the immediately preceding attack or Second Wind."""
    name, sep, dest = summary.partition("移到 ")
    if not sep:
        return summary
    shift = feature == "tactical_shift"
    verb = "战术转移至" if shift else "借诡诈打击撤退至"
    move = f"{verb} {dest}"
    if rows and rows[-1][0].actor_id == actor:
        lead, line = rows[-1]
        if not shift and lead.kind == "damage" and lead.payload.get("cunning_strike") is True:
            rows.pop()
            return line + name + move
        if shift and lead.kind == "feature_used" and lead.payload.get("feature_id") == "second_wind":
            rows.pop()
            if rows:
                heal, gain = rows[-1]
                if heal.kind == "healed" and heal.actor_id == heal.target_id == actor:
                    rows.pop()
                    line = line.removesuffix("。") + "，" + gain.removeprefix(name)
            return line.removesuffix("。") + "，随后" + move
    return name + move


def _m25_combat_facts(facts):
    """Fold settled attacks and free movement, stopping at any intervening public fact."""
    def movement(fact):
        event, _ = fact
        feature = event.payload.get("movement_feature")
        if event.kind == "moved" and feature in ("cunning_strike", "tactical_shift"):
            return event.actor_id, feature
        return None

    rows = []
    for key, group in groupby(facts, key=movement):
        if key:
            # Only the last observed step establishes how far the actor moved.
            actor, feature = key
            step, summary = list(group)[-1]
            summary = _free_move(rows, actor, feature, summary)
            # Don't let a later ordinary step replace the combined outcome.
            rows.append((replace(step, kind=feature), summary))
            continue
        for event, summary in group:
            if event.kind == "adventure_defeated":
                # Public attunement losses can separate the fatal save from the ending.
                for index, (save, line) in enumerate(rows):
                    if save.kind == "death_save" and save.actor_id == event.actor_id and save.payload.get("dead"):
                        rows[index] = save, line.replace("，已经阵亡。", "。")
            if rows and event.kind == "move_stopped" and summary.endswith("停在原处。"):
                # A blocked pass through a friendly square can roll the actor
                # back. Only the public stop, not the last step, fixes the end.
                step, line = rows[-1]
                stop = event.payload.get("pos")
                if (step.kind in ("tactical_shift", "cunning_strike") and step.actor_id == event.actor_id
                        and isinstance(stop, (list, tuple)) and len(stop) == 2 and all(type(v) is int for v in stop)):
                    prefix, sep, _ = line.rpartition("至 ")
                    if sep:
                        rows.pop()
                        summary = f"{prefix}受阻，停在 {tuple(stop)}。"
            if rows and event.payload.get("cunning_strike") is True:
                lead, line = rows[-1]
                same = (lead.actor_id, lead.target_id) == (event.actor_id, event.target_id)
                reverse = (lead.target_id, lead.actor_id) == (event.actor_id, event.target_id)
                pair = lead.kind, event.kind
                if lead.payload.get("cunning_strike") is True and (
                        same and pair in (("attack_hit", "sneak_attack"), ("sneak_attack", "damage"))
                        or reverse and (pair == ("damage", "cunning_strike_save")
                                        or pair == ("cunning_strike_save", "cunning_strike_trip")
                                        and lead.payload.get("success") is False)):
                    rows.pop()
                    if event.kind == "damage":
                        summary = summary.replace("受到 ", "共受到 ", 1)
                    elif event.kind == "cunning_strike_trip":
                        summary = "被绊倒在地。"
                    separator = "。" if event.kind == "cunning_strike_save" else "，"
                    summary = line.removesuffix("。") + separator + summary
            rows.append((event, summary))
    return rows


def _m26_death_facts(facts):
    """Announce each public death once, even across intervening attunement losses."""
    rows, announced = list(facts), set()
    for index in reversed(range(len(rows))):
        event, line = rows[index]
        actor = event.actor_id
        if event.kind == "adventure_defeated":
            announced.add(actor)
            if event.payload.get("ending_id") == "party_defeated":
                announced.add("ally")
        elif event.kind == "revivified":
            announced.discard(event.target_id)
        elif event.kind == "death_save" and event.payload.get("dead") is True and "，已经阵亡。" in line:
            if actor in announced:
                rows[index] = event, line.replace("，已经阵亡。", "。")
            announced.add(actor)
        elif event.kind == "died":
            if actor in announced:
                rows[index] = None
            announced.add(actor)
    return (row for row in rows if row is not None)


def narration_rows(result: Resolution, *, group_attacks=False):
    facts = _narration_events(result)
    m22 = (result.state.get("meta") or {}).get("m22_rules") is True
    m26 = (result.state.get("meta") or {}).get("m26_rules") is True
    group_attacks = group_attacks and (result.state.get("meta") or {}).get("m27_rules") is True
    if result.state.get("companion_id"):
        facts = _party_summaries(facts, result.state.get("actors", {}), m22=m22, m26=m26)
        facts = _inspired_checks(facts)
    if lighting_enabled(result.state):
        facts = _lighting_facts(facts)
    if m22 or any((result.state.get("meta") or {}).get(key) is True for key in ("m23_rules", "m24_rules")):
        facts = _progression_facts(facts)
    if (result.state.get("meta") or {}).get("m25_rules") is True:
        facts = _m25_combat_facts(facts)
    if m26:
        facts = _m26_death_facts(facts)
    for event, summary in facts:
        kind = event.kind
        if kind == "moved":
            start, end = event.payload.get("from_pos"), event.payload.get("to_pos")
            if start and end:
                dx, dy = end[0] - start[0], end[1] - start[1]
                direction = ("西" if dx < 0 else "东" if dx else "") + ("北" if dy < 0 else "南" if dy else "")
                steps = max(abs(dx), abs(dy))
                motion = "挪开一步" if steps == 1 else "快步移动" if steps < 5 else "疾行了一段"
                movement = f"向{direction}{motion}" if direction else "稳住脚步"
            else:
                movement = "出现在视野里"
            prefix, sep, _ = summary.partition("移到 ")
            if sep:
                summary = prefix + movement + "。"
        if kind in ("cutting_words_attack", "cutting_words_damage") and event.payload.get("victim_id") == "ally":
            # Do not let a partial guard join a different attack on the bard
            # via the legacy two-party narration keys.
            kind = "cutting_words"
        index = event.payload.get("strike_index", event.payload.get("beam_index"))
        if group_attacks and event.payload.get("attack_id") is not None:
            # A resumed attack can reuse another attack's local strike index.
            index = event.payload["attack_id"], event.payload.get("parent_attack_id"), index
        yield kind, event.actor_id, event.target_id, summary, index


def narration_facts(result: Resolution):
    for kind, actor, target, summary, _ in narration_rows(result):
        yield kind, actor, target, summary


def public_facts(result: Resolution) -> tuple[str, ...]:
    """No pending rolls, trace, private reasons, proposed prose or raw payload."""
    return tuple(summary for _, _, _, summary in narration_facts(result))
