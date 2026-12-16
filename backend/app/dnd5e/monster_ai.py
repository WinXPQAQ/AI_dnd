"""Deterministic actions for enemy units controlled by the encounter."""

from heapq import heappop, heappush

from . import encounter
from .grid import distance_ft, position
from .types import Command


def advance(turn):
    """Advance the same draft until a player decision or a manual actor's turn."""
    # Each choice either spends a resource, traverses a cell, yields a player's
    # window, or advances the initiative index. The first window can precede initiative.
    budget = len(turn.actors) * (len(turn.grid.cells) + 12) + 1
    for _ in range(budget):
        if pending := turn.state["pending"]:
            actor = pending["responder_id"]
            if not _controlled(turn, actor):
                return
            option = _reaction(pending)
            turn.execute(Command("respond", actor, {
                "pending_id": pending["pending_id"], "option_id": option,
            }))
            turn.settle_encounters()
            continue
        if not turn.combat():
            return
        actor = turn.current_actor()
        if not _controlled(turn, actor):
            return
        turn.execute(next_command(turn, actor))
        turn.settle_encounters()
    from .kernel import IllegalCommand
    raise IllegalCommand("monster_turn_did_not_settle")


def _controlled(turn, actor):
    row = turn.actors[actor]
    return _automated_hostile(turn.state, actor, row)


def _automated_hostile(state, actor, row):
    return actor != state.get("player_id") and row.get("team") == "hostile" and bool(row.get("ai"))


def standing_down(state, player):
    """Solo monsters formally stop fighting a stable, unconscious adventurer."""
    current = state.get("encounter")
    if not current or not state.get("auto_monsters") or not encounter.solo_player(state, player):
        return ()
    hostiles = encounter.living_hostiles(state, current.get("roster", current["order"]))
    if all(_automated_hostile(state, actor, state["actors"][actor]) for actor in hostiles):
        return hostiles
    return ()


def remember_player(turn):
    from .kernel import actor_visible

    player = turn.state.get("player_id")
    for actor, row in turn.actors.items():
        if _controlled(turn, actor) and actor_visible(turn.state, turn.grid, actor, player):
            row["ai_last_seen"] = list(turn.actors[player]["pos"])


def _reaction(pending):
    # An order-of-effects decision is also owned by the moving character.
    options = pending["options"]
    for option in options:
        if option["option_id"] in ("opportunity_attack", "use_ready"):
            return option["option_id"]
    for option in options:
        if option["option_id"] in ("pass_deflect", "pass_redirect", "pass_cutting_words_attack",
                                    "pass_cutting_words_damage"):
            return option["option_id"]
    if pending["kind"] == "decision":
        return options[0]["option_id"]
    if any(option["option_id"] == "pass_rebuke" for option in options):
        return "pass_rebuke"
    return "pass"


def next_command(turn, actor):
    from .kernel import _NO_ACTION, actor_visible, effect_key

    state = turn.state
    player = state.get("player_id")
    row = turn.actors[actor]
    target = turn.actors.get(player)
    end = Command("end_turn", actor)
    turning = next((effect for effect in reversed(turn.effects.values())
                    if effect["kind"] == "turn_undead" and actor in effect["targets"]), None)
    if key := effect_key(state, actor, "grapple"):
        if turn.conditions(actor) & _NO_ACTION or not row["resources"]["action"]:
            return end
        grappler = turn.effects[key]["owner"]
        dest = turn.actors[grappler]["pos"]
        origin = row["pos"]
        patch = turn.oil_at(origin)
        if (turning is None and "prone" not in turn.conditions(actor) and not (patch and "ignited_by" in patch)
                and _can_target(turn, actor, grappler) and actor_visible(state, turn.grid, actor, grappler)
                and turn.grid.has_clear_path(origin, dest)):
            for weapon, profile in turn.attack_profiles(actor).items():
                if distance_ft(origin, dest) <= profile.get("reach_ft", 0):
                    return Command("attack", actor, {"target": grappler, "weapon_id": weapon})
        return Command("escape_grapple", actor)
    for kind in ("web", "entangle"):
        if effect_key(state, actor, kind):
            if turn.conditions(actor) & _NO_ACTION or not row["resources"]["action"]:
                return end
            return Command(f"escape_{kind}", actor)
    if turning is not None:
        return _flee(turn, actor, turning["owner"]) or end
    if (not target or not row.get("pos") or target["hp"] <= 0
            or turn.conditions(actor) & _NO_ACTION or not _can_target(turn, actor, player)):
        return end
    if turn.stand_cost(actor) is not None:
        return Command("combat_maneuver", actor, {"maneuver": "stand"})

    origin = position(row["pos"])
    sees_player = actor_visible(state, turn.grid, actor, player)
    if sees_player:
        goal = position(target["pos"])
        row["ai_last_seen"] = list(goal)
    elif row.get("ai_last_seen") is not None:
        goal = position(row["ai_last_seen"])
    else:
        return end
    distance = distance_ft(origin, goal)
    resources = row["resources"]
    attacks = turn.attack_profiles(actor)
    melee = next((key for key, profile in attacks.items() if "reach_ft" in profile), None)
    ranged = next((key for key, profile in attacks.items() if "range_ft" in profile), None)
    occupied = turn.occupied(actor)
    reach = attacks[melee]["reach_ft"] if melee else 5
    clear = sees_player and turn.grid.has_clear_path(origin, goal)
    allowance = resources["movement_ft"] if turn.speed(actor) else 0

    if resources["action"]:
        if melee and distance <= reach and clear:
            return Command("attack", actor, {"target": player, "weapon_id": melee})
        approach = _approach(turn, actor, origin, goal, reach, allowance, occupied) if allowance else []
        if melee and approach and distance_ft(approach[-1], goal) <= reach:
            return Command("move", actor, {"path": [list(cell) for cell in approach]})
        if ranged and clear and distance <= attacks[ranged].get("long_range_ft", attacks[ranged]["range_ft"]):
            return Command("attack", actor, {"target": player, "weapon_id": ranged})
        if approach:
            return Command("move", actor, {"path": [list(cell) for cell in approach]})
        return end

    if sees_player and allowance and distance <= reach and "nimble_escape" in row.get("traits", ()):
        retreat = _retreat(turn, actor, origin, goal, reach, allowance, occupied)
        if retreat:
            if turn.effect_on(actor, "disengage"):
                return Command("move", actor, {"path": [list(cell) for cell in retreat]})
            if resources["bonus"]:
                return Command("combat_maneuver", actor, {"maneuver": "disengage", "bonus": True})
    return end


def _can_target(turn, actor, target):
    return ("charmed" not in turn.conditions(actor) or target not in turn.actors[actor].get("charmed_by", ()))


def _flee(turn, actor, caster):
    row = turn.actors[actor]
    if not turn.effect_on(caster, "hidden"):
        caster_pos = turn.actors[caster].get("pos")
    elif caster == turn.state.get("player_id"):
        caster_pos = row.get("ai_last_seen")
    else:
        caster_pos = None
    if row.get("pos") is None or caster_pos is None or not turn.speed(actor):
        return None

    origin, source = position(row["pos"]), position(caster_pos)
    occupied = turn.occupied(actor)
    allowance = row["resources"]["movement_ft"]
    costs, previous = {origin: 0}, {}
    queue = [(0, origin)]
    while queue:
        cost, cell = heappop(queue)
        if cost != costs[cell]:
            continue
        distance = distance_ft(cell, source)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                dest = cell[0] + dx, cell[1] + dy
                if dest in occupied or distance_ft(dest, source) < distance:
                    continue
                step = turn.step_cost(actor, cell, dest)
                if step is not None and cost + step <= allowance and cost + step < costs.get(dest, allowance + 1):
                    costs[dest] = cost + step
                    previous[dest] = cell
                    heappush(queue, (cost + step, dest))

    dest = min(costs, key=lambda cell: (-distance_ft(cell, source), costs[cell], cell))
    path = []
    while dest != origin:
        path.append(list(dest))
        dest = previous[dest]
    if path:
        return Command("move", actor, {"path": path[::-1]})


def _approach(turn, actor, origin, target, reach, allowance, occupied):
    if allowance <= 0:
        return []
    radius = reach // 5
    candidates = [
        (target[0] + dx, target[1] + dy)
        for dx in range(-radius, radius + 1) for dy in range(-radius, radius + 1)
        if dx or dy
    ]
    paths = []
    for cell in candidates:
        if not turn.grid.has_clear_path(cell, target):
            continue
        path = turn.grid.path(origin, cell, occupied=occupied)
        if not path:
            continue
        length = 0
        prefix = []
        for src, dest in zip([origin, *path], path):
            length += turn.step_cost(actor, src, dest)
            if length > allowance:
                break
            prefix.append(dest)
        if prefix and distance_ft(prefix[-1], target) < distance_ft(origin, target):
            paths.append((distance_ft(prefix[-1], target), len(prefix), prefix))
    return min(paths)[2] if paths else []


def _retreat(turn, actor, origin, target, reach, allowance, occupied):
    options = []
    for cell in turn.grid.cells:
        if distance_ft(cell, target) <= reach or distance_ft(origin, cell) > allowance:
            continue
        path = turn.grid.path(origin, cell, occupied=occupied)
        if path:
            cost = sum(turn.step_cost(actor, a, b) for a, b in zip([origin, *path], path))
            if cost <= allowance:
                options.append((cost, cell, path))
    return min(options)[2] if options else []
