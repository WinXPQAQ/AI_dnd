"""SRD 5.2.1 Mage Hand, as a kernel operation on an isolated working copy.

The host controls authorization, transaction/version, geometry, payment and
checks. A held object has one holder and derives its position from that holder.
See https://www.dndbeyond.com/srd (Mage Hand, Casting Spells).
"""
from __future__ import annotations

from collections.abc import Collection, Iterable
from copy import deepcopy
from dataclasses import replace
from typing import Protocol

from .adjudicator import Refused, check_snapshot, require
from .types import AuthoritativeEvent, Command, DiceRng, Resolution, RngRoll

RANGE_FT = 30
MAX_LB = 10
DURATION_SEC = 60
_ACTIONS = ("open", "lift", "pull", "move", "drop")


class HandRules(Protocol):
    """Kernel services. Unknown geometry must return None, never a default distance."""

    def distance_ft(self, a: list, b: list) -> int | None: ...

    def clear_path(self, state: dict, origin: list, dest: list) -> bool | None:
        """Is this a legal point of creation, including the total-cover check?"""

    def route_ft(self, state: dict, start: list, dest: list, caster: list, radius: int) -> int | None:
        """Cost of a traversable route staying within the radius at every step."""

    def spend_magic_action(self, state: dict, command: Command) -> bool:
        """Charge the draft only if eligible, including V/S and known spell on cast."""

    def check(self, state: dict, actor_id: str, check_id: str, rng: DiceRng) -> tuple[bool, RngRoll]:
        """Resolve the scene's named ability check and advance the draft cursor."""


def _position(pos):
    require(isinstance(pos, list) and len(pos) == 2 and all(type(n) is int for n in pos),
            "unknown_position")
    return pos


def _distance(rules, a, b):
    distance = rules.distance_ft(_position(a), _position(b))
    require(type(distance) is int and distance >= 0, "unknown_distance")
    return distance


def _held(state, hand_id):
    items = [(key, obj) for key, obj in state["objects"].items() if obj.get("holder") == hand_id]
    require(len(items) <= 1, "invalid_custody")
    return items[0] if items else None


def _drop(hand, held):
    _, obj = held
    obj.update(holder=hand["zone"], zone=hand["zone"], pos=hand["pos"].copy())


def _remove(state, hand_id, reason):
    hand = state["summons"].pop(hand_id)
    held = _held(state, hand_id)
    if held:
        _drop(hand, held)
    return AuthoritativeEvent(
        "summon_ended", hand["owner"], hand_id, public=hand["owner"] == state.get("player_id", "pc"),
        summary="法师之手消散，手里的东西落在原处。" if held else "法师之手消散了。",
        payload={"reason": reason, "pos": hand["pos"], "dropped": held[0] if held else None},
    )


def _expire(state: dict, rules: HandRules) -> Resolution:
    """Run on clock ticks and each caster movement step, even without a command."""
    expired = {}
    for key, hand in state.get("summons", {}).items():
        if hand.get("kind") != "mage_hand":
            continue
        owner = state["actors"].get(hand["owner"])
        if state["clock_sec"] >= hand["expires_at_sec"]:
            expired[key] = "expired"
        elif not owner:
            expired[key] = "owner_gone"
        elif _distance(rules, owner["pos"], hand["pos"]) > RANGE_FT:
            expired[key] = "out_of_range"
    if not expired:
        return Resolution("committed", state)
    draft = deepcopy(state)
    events = tuple(_remove(draft, key, reason) for key, reason in expired.items())
    return Resolution("committed", draft, events)


def expire(state: dict, rules: HandRules) -> Resolution:
    try:
        return _expire(state, rules)
    except Refused as error:
        return Resolution("rejected", state, reason=str(error))


def _weight(obj):
    weight = obj.get("weight_lb")
    require(type(weight) in (int, float) and 0 <= weight <= MAX_LB, "invalid_load")


def _zone_at(state, pos):
    # Coordinates are authoritative, including movement between nearby rooms.
    x, y = pos
    matches = []
    for key, zone in state["zones"].items():
        (left, bottom), (right, top) = zone["bounds"]
        if left <= x <= right and bottom <= y <= top:
            matches.append(key)
    require(len(matches) == 1, "unknown_zone")
    return matches[0]


def _door(state, key):
    return next((edge for edge in state["grid"]["edges"]
                 if edge["id"] == key and edge["kind"] == "door"), None)


def _destination(state, args, held):
    action = args.get("action")
    require(action in _ACTIONS, "forbidden_action")
    if action in ("move", "drop"):
        require(action != "drop" or held, "empty_hand")
        return _position(args.get("pos")), None
    require(not held, "hand_occupied")
    key = args["target"]
    require(isinstance(key, str) and key, "unavailable_target")
    edge = _door(state, key) if action == "open" else None
    obj = edge or state["objects"].get(key)
    require(obj and not obj.get("hidden") and not obj.get("activates_magic")
            and action in obj.get("hand_actions", _ACTIONS), "unavailable_target")
    if edge:
        require(len(edge["cells"]) == 1, "unknown_position")
        pos = _position(edge["cells"][0])
    else:
        pos = _position(obj.get("pos"))
        zone = _zone_at(state, pos)
        require(obj.get("zone") == zone and obj.get("holder") == zone and not obj.get("worn_by"),
                "not_loose")
    if action == "open":
        require((edge or obj.get("kind") == "container")
                and obj.get("closed") is True and obj.get("locked") is False, "cannot_open")
    elif action == "lift":
        require(obj.get("kind", "item") == "item" and not obj.get("fixed"), "not_loose")
        _weight(obj)
    elif action == "pull":
        require(obj.get("kind") == "mechanism" and obj.get("toggled") is False
                and obj.get("magical") is False, "cannot_pull")
    return pos, obj


def choices(state: dict, actor_id: str, *, casting: bool, visible_ids: Collection[str],
            permitted: Iterable[tuple[str, str | list]]) -> tuple[Command, ...]:
    """Bind trusted (verb, target) pairs from one clause, never the DM's proposal.

    Only the server can supply legal points. Named approaches on a scene object
    let a DM choose how to try the same effect, without choosing a DC or result.
    """
    options = []
    kind = "cast_spell" if casting else "command_summon"
    for action, target in permitted:
        if action not in _ACTIONS:
            continue
        args = {"spell_id": "mage_hand"} if casting else {"summon_id": "mage_hand:" + actor_id}
        args["action"] = action
        if action in ("move", "drop"):
            args["pos"] = _position(target).copy()
            obj = None
        else:
            if not isinstance(target, str) or target not in visible_ids:
                continue
            args["target"] = target
            obj = (_door(state, target) if action == "open" else None) or state["objects"].get(target)
            if not obj or obj.get("hidden"):
                continue
        check = obj.get("hand_check") if obj else None
        variants = [dict(args, approach=k) for k in check] if isinstance(check, dict) else [args]
        options.extend(Command(kind, actor_id, variant, state_version=state["state_version"])
                       for variant in variants)
    return tuple(options)


def _check_id(obj, args):
    check = obj.get("hand_check") if obj else None
    if isinstance(check, dict):
        approach = args.get("approach")
        require(isinstance(approach, str) and approach in check, "invalid_approach")
        check = check[approach]
    else:
        require("approach" not in args, "invalid_approach")
    require(check is None or isinstance(check, str) and check.strip(), "invalid_check")
    return check


def _operate(draft, command, rules, rng):
    actor_id, args = command.actor_id, command.args
    caster = draft["actors"].get(actor_id)
    require(caster and caster.get("zone") and type(draft.get("turn_id")) is int, "unknown_caster")
    hand_id = "mage_hand:" + actor_id
    summons = draft.setdefault("summons", {})
    hand = summons.get(hand_id)
    casting = command.kind == "cast_spell"
    ref = "spell_id" if casting else "summon_id"
    field = "pos" if args.get("action") in ("move", "drop") else "target"
    require(args.keys() - {"approach"} == {ref, "action", field}, "invalid_arguments")
    if hand is not None:
        require(hand.get("owner") == actor_id and hand.get("kind") == "mage_hand"
                and hand.get("id") == hand_id, "wrong_owner")
    else:
        require(not _held(draft, hand_id), "invalid_custody")
    if casting:
        require(args[ref] == "mage_hand", "wrong_spell")
        held = None
    else:
        require(command.kind == "command_summon" and args[ref] == hand_id and hand, "no_hand")
        require(draft["turn_id"] > hand["created_turn"], "not_later_turn")
        require(draft["clock_sec"] < hand["expires_at_sec"]
                and _distance(rules, caster["pos"], hand["pos"]) <= RANGE_FT, "inactive_hand")
        held = _held(draft, hand_id)
        if held:
            _weight(held[1])

    dest, obj = _destination(draft, args, held)
    zone = _zone_at(draft, dest)
    distance = _distance(rules, caster["pos"], dest)
    require(distance <= RANGE_FT, "out_of_range")
    if casting:
        require(rules.clear_path(draft, caster["pos"], dest) is True, "no_clear_path")
    else:
        cost = rules.route_ft(draft, hand["pos"], dest, caster["pos"], RANGE_FT)
        require(type(cost) is int and _distance(rules, hand["pos"], dest) <= cost <= RANGE_FT,
                "no_legal_route")

    check_id = _check_id(obj, args)
    require(rules.spend_magic_action(draft, command) is True, "magic_unavailable")
    events = []
    if casting:
        if hand:
            events.append(_remove(draft, hand_id, "recast"))
        hand = summons[hand_id] = {
            "id": hand_id, "kind": "mage_hand", "owner": actor_id,
            "created_turn": draft["turn_id"], "expires_at_sec": draft["clock_sec"] + DURATION_SEC,
            "concentration": False,
        }
    hand.update(pos=dest.copy(), zone=zone)
    events.append(AuthoritativeEvent(
        "summon_created" if casting else "summon_controlled", actor_id, hand_id,
        summary="法师之手在指定位置浮现。" if casting else "你操控了法师之手。",
        payload={"pos": dest.copy(), "expires_at_sec": hand["expires_at_sec"]},
    ))

    if args["action"] != "move":
        events.extend(_interact(draft, command, hand, held, obj, check_id, rules, rng))
    return tuple(events)


def _interact(draft, command, hand, held, obj, check_id, rules, rng):
    actor_id, args = command.actor_id, command.args
    action = args["action"]
    events = []
    rolls = ()
    if check_id:
        passed, roll = rules.check(draft, actor_id, check_id, rng)
        rolls = (roll,)
        if not passed:
            return (AuthoritativeEvent("hand_check_failed", actor_id, args["target"],
                                       summary="法师之手没能完成这次操作。", rolls=rolls),)
    if action == "open":
        obj["closed"] = False
        summary = f"法师之手打开了{obj['name']}。"
    elif action == "lift":
        obj.update(holder=hand["id"], pos=None, zone=None)
        summary = f"法师之手提起了{obj['name']}。"
    elif action == "pull":
        obj["toggled"] = True
        door = _door(draft, obj.get("controls"))
        if door and args["target"] in door.get("unlock_by", ()) and door.get("locked"):
            door["locked"] = False
            events.append(AuthoritativeEvent("door_unlocked", actor_id, door["id"], public=False))
        summary = f"法师之手拨动了{obj['name']}。"
    else:
        _drop(hand, held)
        summary = f"法师之手放下了{held[1]['name']}。"
    target = held[0] if action == "drop" else args["target"]
    events.append(AuthoritativeEvent("hand_" + action, actor_id, target, summary=summary, rolls=rolls))
    return tuple(events)


def resolve(state: dict, command: Command, rules: HandRules, rng: DiceRng) -> Resolution:
    """Kernel dispatch for an authorized hand command. No independent save or RNG."""
    try:
        check_snapshot(state, command)
        draft = deepcopy(state)
        events = _operate(draft, command, rules, rng)
        if command.actor_id != state.get("player_id", "pc"):
            events = tuple(replace(event, public=False) for event in events)
    except Refused as error:
        return Resolution("rejected", state, reason=str(error))
    return Resolution("committed", draft, events)
