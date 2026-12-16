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

from .types import RULESET_ID, Command, PendingWindow, Resolution


class Refused(ValueError):
    """A private rejection code. Do not interpolate it into player narration."""


def require(condition, code):
    if not condition:
        raise Refused(code)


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
    require(isinstance(proposal, dict) and proposal.keys() == {"tool", "args"}
            and isinstance(proposal["tool"], str) and isinstance(proposal["args"], dict),
            "invalid_proposal")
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


_SAVE_DAMAGE = {"burning_hands": "fire", "shatter": "thunder", "vicious_mockery": "psychic",
                "thunderwave": "thunder", "moonbeam": "radiant", "lands_aid": "necrotic"}
_SPELL_SAVES = {f"{spell}_save" for spell in _SAVE_DAMAGE} | {"faerie_fire_save"}
_SHARED_ROLLS = {f"{spell}_damage" for spell in _SAVE_DAMAGE if spell != "vicious_mockery"}
_AREA_NAMES = {"lands_aid": "大地之助", "moonbeam": "月华之光"}


def _shared_damage(events, group, spell, caster, source):
    """A public cast alone cannot establish whether anyone was in the area."""
    level = source.payload.get("slot_level")
    if spell == "lands_aid":
        count, sides = 2, 6
    elif spell == "moonbeam":
        count, sides = 2, 10
    elif type(level) is not int:
        return ""
    elif spell == "burning_hands" and level in (1, 2):
        count, sides = level + 2, 6
    elif (spell == "shatter" and 2 <= level <= 9) or (spell == "thunderwave" and level in (1, 2)):
        count, sides = level + 1, 8
    else:
        return ""
    formula = f"{count}d{sides}"
    label = _DAMAGE_NAMES[_SAVE_DAMAGE[spell]]
    rolls = group.get(f"{spell}_damage", ())
    if len(rolls) == 1:
        event = events[rolls[0]]
        if event.actor_id != caster or len(event.rolls) != 1 or event.rolls[0].formula != formula:
            return ""
        total = event.rolls[0].total
    elif not rolls and source.payload.get("carried") is True:
        # The original die was already projected before the reaction. Never
        # reconstruct its result from HP loss or the number of saving throws.
        total = source.payload.get("shared_total")
        if total is None:
            return f"，共享 {formula} {label}伤害骰"
    else:
        return ""
    if type(total) is int and count <= total <= count * sides:
        return f"，共享{label}伤害骰 {formula} 掷出 {total} 点"
    return ""


def _save_results(events, group, spell, caster, cast=None):
    """Pair each public save with its own post-defense packet, even across a window."""
    damage_type = _SAVE_DAMAGE[spell]
    saves = {}
    for i in group.get(f"{spell}_save", ()):
        save = events[i]
        if save.target_id == caster and save.summary:
            saves.setdefault(save.actor_id, []).append(i)
    if not saves:
        return ""
    # A later Moonbeam pulse and a Land's Aid use have no spell_cast here.
    # Their first public save carries the shared total after an interruption.
    first = events[group[f"{spell}_save"][0]]
    shared = _shared_damage(events, group, spell, caster, cast or first)
    heading = _AREA_NAMES.get(spell)
    for i in group.get("damage", ()):
        damage = events[i]
        amount = damage.payload.get("amount")
        matches = saves.get(damage.target_id, ())
        effect = damage.payload.get("spell_id", damage.payload.get("feature_id"))
        if (len(matches) != 1 or damage.actor_id != caster
                or effect != spell or damage.payload.get("damage_type") != damage_type
                or type(amount) is not int or amount < 0):
            continue
        save = events[matches[0]]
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


def _cast_events(result):
    """Join only public records of one cast, including carried reaction facts."""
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
            if saves and (area != "moonbeam" or pulse_id is not None):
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
        if not meta and spell not in _SAVE_DAMAGE and spell not in ("faerie_fire", "healing_word"):
            continue
        line = _cast_line(cast, meta, result.state.get("actors", {}))
        if line:
            if spell in _SAVE_DAMAGE and spell not in _AREA_NAMES:
                shared = _save_results(events, group, spell, cast.actor_id, cast)
                line = line.removesuffix("。") + shared + "。"
            events[casts[0]] = replace(cast, summary=line)
            if meta:
                events[metas[0]] = None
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
    return (first, summary), (base, f"{name}共受到 {total} 点伤害。")


def _group_summaries(events):
    """Group adjacent public results without combining their dice or durations."""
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
            return "hit", event.actor_id, event.target_id, event.payload.get("strike_index")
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
            packets = (prior and prior.summary and all(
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
                        and key[2:] == (prior.actor_id, prior.payload.get("strike_index"))
                        and sum(p["amount"] for p in positive) == prior.payload.get("remaining")):
                    if len(positive) > 1 and detail:
                        yield parts[0], f"其中有 {detail}伤害。"
                    continue
                # Cutting Words reports remaining inspiration, never remaining
                # damage. Keep the post-defense packets even if the totals agree.
                same_hit = (prior.kind == "attack_hit"
                            and key[1:] == (prior.actor_id, prior.target_id, prior.payload.get("strike_index")))
                after_words = prior.kind == "cutting_words_damage" and key[1:3] == (prior.target_id, prior.actor_id)
                if (same_hit and prior.payload.get("weapon_id") == "giant_wolf_spider_bite"
                        and [e.payload.get("damage_type") for e in parts] == ["piercing", "poison"]):
                    # An immune target still has a settled, zero-damage poison packet.
                    detail = f"{parts[0].payload['amount']} 点穿刺、{parts[1].payload['amount']} 点毒素"
                if ((same_hit or after_words) and len(parts) == 2 and (detail or not positive)
                        and parts[0].payload.get("damage_type") != parts[1].payload.get("damage_type")
                        and (name := parts[0].summary.partition("受到")[0])
                        and all(e.summary.startswith(name + "受到") for e in parts)):
                    packet = parts[0]
                    absorbed = [e.payload.get("absorbed") for e in parts]
                    if all(type(n) is int and n >= 0 for n in absorbed) and sum(absorbed):
                        packet = replace(packet, payload={**packet.payload, "absorbed": sum(absorbed)})
                    yield packet, f"{name}受到 {detail or '0 点'}伤害。"
                    continue
            if folded := _fold_hit(parts):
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


def _tactical_summary(event, summary):
    """Use settled flags, even when opposing sources of Advantage cancel."""
    if not summary:
        return _READY_FACTS.get(event.kind, "")
    if event.kind == "vicious_mockery_consumed":
        return summary.replace("用掉了恶言相加的下击劣势", "这次攻击受到恶言相加的劣势影响")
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
            if event.payload.get("duration_sec") == 3600:
                details.append("至多持续 1 小时")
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
    if event.kind == "damage" and (
        event.payload.get("deflect_redirect") is True or event.payload.get("shillelagh")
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
    if event.kind in ("hunters_mark_applied", "hex_applied"):
        # Only the initial cast spends a slot. Favored Enemy applies to Mark alone.
        free, level = event.payload.get("free"), event.payload.get("slot_level")
        if event.kind == "hunters_mark_applied" and free is True and "免费" not in summary:
            labels.append("免费")
        elif ((free is False or event.kind == "hex_applied")
              and type(level) is int and 1 <= level <= 9 and "环" not in summary):
            labels.append(f"消耗 {level} 环法术位")
    elif event.kind in ("attack_hit", "attack_missed"):
        bite = {"wolf_bite": "狼咬", "giant_wolf_spider_bite": "巨狼蛛噬咬"}.get(event.payload.get("weapon_id"))
        if bite and bite not in summary:
            labels.append(bite)
        for flag, label in (("reckless", "鲁莽"), ("thrown", "投掷"), ("sacred_weapon", "圣化"),
                            ("innate_sorcery", "天生魔力"), ("shillelagh", "橡棍术")):
            if event.payload.get(flag) is True and label not in summary:
                labels.append(label)
    elif event.kind == "saving_throw" or event.kind.endswith("_save"):
        if event.kind in _SPELL_SAVES:
            summary = re.sub(r"(DEX|CON|WIS)(?=豁免)", lambda m: ABILITY_NAMES[m[1].lower()], summary)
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
                      "redirect_save", "burning_hands_save", "faerie_fire_save"):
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


def narration_rows(result: Resolution):
    """Expose only committed summaries and the keys needed to group adjacent events."""
    if result.status != "committed":
        return
    survived = set()
    self_healer = None
    traps = result.state.get("traps", {})
    player = result.state.get("player_id", "pc")
    druid = result.state.get("actors", {}).get(player, {}).get("class_id") == "druid"

    def disclosed(event):
        if event.public is not True:
            return False
        # A shared roll contributes only through a matched cast with a public save.
        if event.kind in _SHARED_ROLLS:
            return False
        if event.kind.startswith("trap_") or event.kind == "disarm_trap":
            trap_id = event.payload.get("trap_id")
            if trap_id is not None:
                return traps.get(trap_id, {}).get("discovered") is True
        return True

    # A hidden event also breaks a sequence of otherwise adjacent public steps.
    batches = groupby(_cast_events(result), key=disclosed)
    facts = (fact for visible, batch in batches if visible for fact in _group_summaries(batch))
    for event, summary in facts:
        # A check is public even on a miss. Never echo a hidden target,
        # discovery DC or count from a search, even in a diagnostic summary.
        if event.kind == "search_check":
            if event.summary:
                found = any(e.kind == "trap_discovered" and disclosed(e) for e in result.events)
                text = "你仔细搜查了周围。" if found else "你仔细搜查了周围，没有新的发现。"
                yield event.kind, event.actor_id, None, text, None
            continue
        # Fortitude changes the result of this damage packet only. A later
        # hit in the same command can still drop the same creature.
        if event.kind == "damage":
            survived.discard(event.target_id)
        elif event.kind == "undead_fortitude_save" and event.payload.get("survived") is True:
            survived.add(event.actor_id)
        elif event.kind in ("downed", "died") and event.actor_id in survived:
            continue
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
                     "faerie_fire": "妖火", "moonbeam": "月华之光"}.get(event.payload.get("effect"))
            if spell:
                summary = f"你结束了对{spell}的专注。"
        summary = _tactical_summary(event, summary)
        if druid and summary:
            if event.kind == "damage" and event.target_id == player:
                absorbed = event.payload.get("absorbed")
                if type(absorbed) is int and absorbed > 0:
                    summary = summary.removesuffix("。") + f"，其中临时生命值吸收了 {absorbed} 点。"
            elif event.kind == "concentration_save" and event.actor_id == player:
                summary = summary.replace("CON豁免", "专注豁免")
        # A previously hidden target can have a public reveal with no public save.
        # Never look up the private target list to augment either event.
        if event.kind == "faerie_fire_save" and summary and event.payload.get("success") is False:
            summary = summary.removesuffix("。") + "，身上泛起微光。"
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
        yield event.kind, event.actor_id, event.target_id, summary, event.payload.get("strike_index")


def narration_facts(result: Resolution):
    for kind, actor, target, summary, _ in narration_rows(result):
        yield kind, actor, target, summary


def public_facts(result: Resolution) -> tuple[str, ...]:
    """No pending rolls, trace, private reasons, proposed prose or raw payload."""
    return tuple(summary for _, _, _, summary in narration_facts(result))
