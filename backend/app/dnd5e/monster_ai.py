"""Deterministic actions for the encounter’s enemies and companion."""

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
            if actor == turn.state.get("player_id") or not _controlled(turn, actor):
                return
            option = _reaction(pending, companion=actor == "ally" and encounter.companion(turn.state) is not None)
            frame = pending["continuation"]
            if (actor == "ally" and frame.get("cutting_words_responder") == turn.state.get("player_id")
                    and frame["natural"] != 20 and frame["total"] < turn.ac(actor, frame["cover"]) + 5):
                option = next((row["option_id"] for row in pending["options"]
                               if row["option_id"].split(":", 1)[0] == "shield"), option)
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
        command = (companion_command(turn, actor)
                   if actor == "ally" and encounter.companion(turn.state) is not None else next_command(turn, actor))
        turn.execute(command)
        # A last hit can end initiative immediately. Clear the threshold before
        # settling, using the same movement budget and opportunity reactions.
        if (actor == "ally" and command.kind in ("attack", "cast_spell") and not turn.state["pending"]
                and encounter.companion(turn.state) is not None and turn.visible(actor)
                and not turn.actors[actor]["resources"]["action"]):
            if step := _door_aid(turn, actor, turn.state["player_id"]):
                turn.execute(step)
        turn.settle_encounters()
    from .kernel import IllegalCommand
    raise IllegalCommand("monster_turn_did_not_settle")


def _controlled(turn, actor):
    row = turn.actors[actor]
    if encounter.companion(turn.state) is not None:
        return actor == "ally" or bool(turn.state.get("auto_monsters") and _automated_hostile(turn.state, actor, row))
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
    if encounter.companion(turn.state) is not None:
        for actor, row in turn.actors.items():
            if _automated_hostile(turn.state, actor, row):
                for member in (player, "ally"):
                    if actor_visible(turn.state, turn.grid, actor, member):
                        row.setdefault("ai_last_seen_party", {})[member] = list(turn.actors[member]["pos"])
        return
    for actor, row in turn.actors.items():
        if _controlled(turn, actor) and actor_visible(turn.state, turn.grid, actor, player):
            row["ai_last_seen"] = list(turn.actors[player]["pos"])


def _reaction(pending, *, companion=False):
    # An order-of-effects decision is also owned by the moving character.
    options = pending["options"]
    for option in options:
        if option["option_id"] == "opportunity_attack" or not companion and option["option_id"] == "use_ready":
            return option["option_id"]
    for option in options:
        if option["option_id"] in ("pass_ready", "pass_deflect", "pass_redirect", "pass_cutting_words_attack",
                                    "pass_cutting_words_damage"):
            return option["option_id"]
    if pending["kind"] == "decision":
        return options[0]["option_id"]
    if any(option["option_id"] == "pass_rebuke" for option in options):
        return "pass_rebuke"
    return "pass"


def next_command(turn, actor):
    from .kernel import _NO_ACTION, actor_visible, effect_key, m24_enabled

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
    if command := _wake_teammate(turn, actor):
        return command
    party_mode = encounter.companion(state) is not None
    if party_mode:
        if not row.get("pos") or turn.conditions(actor) & _NO_ACTION:
            return end
        player = _party_target(turn, actor)
        target = turn.actors.get(player)
    if (not target or not row.get("pos") or not party_mode and target["hp"] <= 0
            or turn.conditions(actor) & _NO_ACTION or not _can_target(turn, actor, player)):
        return end
    if turn.stand_cost(actor) is not None:
        return Command("combat_maneuver", actor, {"maneuver": "stand"})

    origin = position(row["pos"])
    sees_player = actor_visible(state, turn.grid, actor, player)
    if party_mode:
        last_seen = row.setdefault("ai_last_seen_party", {})
        if sees_player:
            last_seen[player] = list(target["pos"])
        goal = position(last_seen[player])
    elif sees_player:
        goal = position(target["pos"])
        row["ai_last_seen"] = list(goal)
    elif row.get("ai_last_seen") is not None:
        goal = position(row["ai_last_seen"])
    else:
        return end
    if row.get("ai") == "cultist_fanatic" and sees_player:
        if command := _fanatic_spell(turn, actor, player):
            return command
    distance = distance_ft(origin, goal)
    resources = row["resources"]
    attacks = turn.attack_profiles(actor)
    melee = next((key for key, profile in attacks.items() if "reach_ft" in profile), None)
    ranged = next((key for key, profile in attacks.items() if "range_ft" in profile), None)
    occupied = _known_occupants(turn, actor)
    reach = attacks[melee]["reach_ft"] if melee else 5
    clear = sees_player and turn.grid.has_clear_path(origin, goal)
    allowance = resources["movement_ft"] if turn.speed(actor) else 0

    if resources["action"]:
        if melee and distance <= reach and clear:
            if m24_enabled(state) and row.get("ai") == "ghoul":
                if (target.get("creature_type") != "undead" and target.get("ancestry") != "elf"
                        and target["hp"] > 0 and "paralyzed" not in turn.conditions(player)
                        and "paralyzed" not in target.get("condition_immunities", ())
                        and (party_mode or state["encounter"]["round"] % 2 == 1)):
                    return Command("attack", actor, {"target": player, "weapon_id": "ghoul_claw"})
                return Command("monster_multiattack", actor, {"target": player, "strikes": ["ghoul_bite"] * 2})
            if m24_enabled(state) and row.get("ai") == "wight":
                return Command("monster_multiattack", actor, {"target": player, "strikes": ["life_drain", melee]})
            return Command("attack", actor, {"target": player, "weapon_id": melee})
        approach = _approach(turn, actor, origin, goal, reach, allowance, occupied) if allowance else []
        if melee and approach and distance_ft(approach[-1], goal) <= reach:
            return Command("move", actor, {"path": [list(cell) for cell in approach]})
        if ranged and clear and distance <= attacks[ranged].get("long_range_ft", attacks[ranged]["range_ft"]):
            if m24_enabled(state) and row.get("ai") == "wight":
                return Command("monster_multiattack", actor, {"target": player, "strikes": [ranged] * 2})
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


def _fanatic_spell(turn, actor, target):
    from .kernel import spiritual_reaches, spiritual_weapon_refusal, visible_cell

    row = turn.actors[actor]
    origin, dest = row["pos"], turn.actors[target]["pos"]
    if row.get("concentration"):
        summon_id = f"spiritual_weapon:{actor}"
        summon = turn.state["summons"].get(summon_id)
        if spiritual_weapon_refusal(turn.state, actor, summon) is not None:
            return None
        occupied = turn.summon_occupants(actor)
        costs, _ = turn.grid.walk_costs(position(summon["pos"]), occupied=occupied,
                                        max_cost=20, flying=True)
        for cell in sorted(costs, key=lambda cell: (costs[cell], cell)):
            if (cell not in occupied and cell not in turn.grid.movement_blocked
                    and visible_cell(turn.state, turn.grid, actor, cell) and spiritual_reaches(turn.grid, cell, dest)):
                return Command("command_summon", actor, {"summon_id": summon_id, "target": target, "pos": list(cell)})
        return None
    # The first solo turn establishes pressure without locking down the only character.
    if (encounter.companion(turn.state) is not None or turn.state["encounter"]["round"] > 1):
        spell = turn.rules.spells["hold_person"]
        if (turn.can_cast(actor, "hold_person", spell, 2)
                and turn.actors[target].get("creature_type") == "humanoid"
                and distance_ft(origin, dest) <= spell.range_ft and turn.grid.has_clear_path(origin, dest)):
            return Command("cast_spell", actor, {"spell_id": "hold_person", "target": target})
    spell = turn.rules.spells["spiritual_weapon"]
    if not turn.can_cast(actor, "spiritual_weapon", spell, 2):
        return None
    occupied = turn.summon_occupants(actor)
    for cell in sorted(turn.grid.cells, key=lambda cell: (distance_ft(origin, cell), cell)):
        if (cell not in occupied and cell not in turn.grid.movement_blocked
                and distance_ft(origin, cell) <= spell.range_ft
                and visible_cell(turn.state, turn.grid, actor, cell) and turn.grid.has_clear_path(origin, cell)
                and spiritual_reaches(turn.grid, cell, dest)):
            return Command("cast_spell", actor, {"spell_id": "spiritual_weapon", "target": target, "pos": list(cell)})
    return None


def _known_occupants(turn, actor):
    """Route approach and retreat from the same actor's perception."""
    from .kernel import actor_visible

    if turn.private_dice is None:
        return turn.occupied(actor)
    return {position(other["pos"]) for key, other in turn.actors.items()
            if key != actor and other.get("pos") is not None and not other.get("dead")
            and actor_visible(turn.state, turn.grid, actor, key)}


def _party_target(turn, actor):
    from .kernel import _NO_ACTION, actor_visible

    row = turn.actors[actor]
    origin = row["pos"]
    profiles = turn.attack_profiles(actor).values()
    reach = max((profile.get("long_range_ft", profile.get("range_ft", profile.get("reach_ft", 0)))
                 for profile in profiles), default=0)
    current = turn.state["encounter"]
    memory = row.setdefault("ai_last_seen_party", {})
    choices = []
    for member in (turn.state.get("player_id"), "ally"):
        if member not in current["order"] or not _can_target(turn, actor, member):
            continue
        target = turn.actors[member]
        seen = actor_visible(turn.state, turn.grid, actor, member)
        if seen and target.get("pos") is not None:
            memory[member] = list(target["pos"])
        goal = memory.get(member)
        if goal is None or seen and "dead" in turn.conditions(member):
            continue
        distance = distance_ft(origin, goal)
        actionable = not (turn.conditions(member) & _NO_ACTION) if seen else True
        reachable = seen and distance <= reach and turn.grid.has_clear_path(origin, goal)
        # Give unconscious creatures their rescue/death-save opportunity once no one is fighting back.
        if not actionable:
            continue
        choices.append((not reachable, not seen, distance, member))
    return min(choices)[-1] if choices else None


def _known_spikes(turn, actor):
    from .kernel import active_area_effects, m26_enabled

    if not m26_enabled(turn.state):
        return set()
    return {position(cell) for effect in active_area_effects(turn.state, "spike_growth")
            if actor in effect["recognized_by"] for cell in effect["cells"]}


def _movement_grid(turn, actor):
    from .kernel import m26_enabled, tactical_grid

    return tactical_grid(turn.state, observer=actor) if m26_enabled(turn.state) else turn.grid


def _safe_party_cells(turn):
    from .kernel import actor_visible, visible_cell

    state, grid = turn.state, turn.grid
    player = state["player_id"]
    # Seeing an empty-looking square does not certify it against invisible occupants or unseen traps.
    # The companion can use the player's confirmed footsteps, with visibility and hazards checked afresh.
    trail = set(map(position, state.get("companion_trail", ())))
    start = state["actors"][player].get("pos")
    if start is not None:
        trail.add(position(start))
    safe = {cell for cell in trail if visible_cell(state, grid, player, cell)
            and cell not in grid.hazards and cell not in grid.movement_blocked}
    for trap in state.get("traps", {}).values():
        if trap.get("discovered") and trap.get("armed"):
            safe.discard(position(trap["pos"]))
    for effect in turn.effects.values():
        if effect["kind"] in ("web", "entangle", "grease"):
            safe.difference_update(map(position, effect["cells"]))
        elif effect["kind"] == "moonbeam":
            safe.difference_update(grid.circle_cells(effect["pos"], 5))
        elif effect["kind"] == "oil":
            safe.discard(position(effect["pos"]))
    occupied = {position(row["pos"]) for key, row in turn.actors.items()
                if key not in (player, "ally") and row.get("pos") is not None and not row.get("dead")
                and actor_visible(state, grid, player, key)}
    return safe - occupied - _known_spikes(turn, "ally")


def _companion_route(turn, goal, allowance, *, prefer=(), reach=5, avoid=()):
    from .kernel import crawl_cost, visible_cell

    origin = position(turn.actors["ally"]["pos"])
    dest = position(goal)
    safe = _safe_party_cells(turn)
    player = turn.state["player_id"]
    player_cell = position(turn.actors[player]["pos"])
    # Keep the rail/door thresholds and authored object/guardian landing cells clear.
    no_stop = {player_cell, *map(position, avoid)}
    no_stop.update(position(cell) for edge in turn.state["grid"].get("edges", ()) for cell in edge["cells"])
    for template in turn.state.get("encounters", {}).values():
        no_stop.update(position(row["pos"]) for row in template.get("spawn_actors", {}).values() if row.get("pos"))
    no_stop.update(position(row["pos"]) for row in turn.state["objects"].values()
                   if row.get("pos") is not None and row.get("holder") in (None, row.get("zone"))
                   and not row.get("hidden") and not row.get("spent")
                   and visible_cell(turn.state, turn.grid, player, row["pos"]))
    costs, previous = _movement_grid(turn, "ally").walk_costs(origin, allowed=safe, max_cost=allowance,
                                           extra_ft=crawl_cost(turn.state, "ally"))
    candidates = [(cell not in prefer, max(0, distance_ft(cell, dest) - reach), cost, cell)
                  for cell, cost in costs.items()
                  if cell != origin and cell != dest and cell not in no_stop
                  and (cell in prefer or distance_ft(cell, dest) < distance_ft(origin, dest)
                       or distance_ft(cell, dest) <= reach and not turn.grid.has_clear_path(origin, dest)
                       and turn.grid.has_clear_path(cell, dest))]
    path = []
    if candidates:
        cell = min(candidates)[-1]
        while cell != origin:
            path.append(list(cell))
            cell = previous[cell]
    return path[::-1]


def follow_path(turn, prior, *, saw_ally=False, remaining=()):
    from .kernel import actor_visible

    state = turn.state
    player = state["player_id"]
    ally = encounter.companion(state)
    if ally is None or not turn.speed("ally") or ally.get("pos") is None:
        return []
    goal = turn.actors[player]["pos"]
    if turn.grid.lighting_enabled and ally["pos"] == goal:
        return []  # The player is midway through a friendly square.
    if not actor_visible(state, turn.grid, player, "ally"):
        # A corner can break sight during the very step the companion is
        # following. Only complete that same step into the vacated safe cell.
        if (not saw_ally or turn.grid.has_clear_path(ally["pos"], goal)
                or distance_ft(ally["pos"], prior) != 5):
            return []
        path = _companion_route(turn, goal, turn.speed("ally"), prefer=(position(prior),), avoid=remaining)
        return path if path == [list(prior)] else []
    meta = state.get("meta")
    anchors = meta.get("companion_follow_anchors", {}) if isinstance(meta, dict) else {}
    if isinstance(anchors, list):
        anchor = next((row["ally"] for row in anchors if row["pc"] == goal), None)
        # A return trip must not send the companion past the player and
        # straight into the next landing cell on the far side of the door.
        if (anchor and distance_ft(prior, anchor) > distance_ft(goal, anchor)
                and not any(prior in edge["cells"] for edge in state["grid"].get("edges", ()))):
            anchor = None
    else:
        anchor_for = {(6, 5): "side_door", (7, 5): "side_room", (5, 7): "north_door", (5, 8): "final_room"}
        anchor = anchors.get(anchor_for.get(position(goal)))
    preferred = [position(anchor)] if anchor is not None else []
    standing = position(ally["pos"])
    if (standing in preferred or (not preferred and distance_ft(standing, goal) == 5
                                  and turn.grid.step_cost_ft(standing, goal) is not None)):
        return []
    # Do not cross the player to trade one adjacent tile for another
    # when a doorway's recommended anchor has not been checked yet.
    if distance_ft(standing, goal) > 5 or not turn.grid.has_clear_path(standing, goal):
        preferred.append(position(prior))
    return _companion_route(turn, goal, turn.speed("ally"), prefer=preferred, avoid=remaining)


def _support_cast(turn, actor, target, spell_ids, **args):
    from .kernel import spell_available, support_target_refusal

    for spell_id in spell_ids:
        spell = turn.rules.spells.get(spell_id)
        if not spell or not spell.executable or support_target_refusal(
            turn.state, turn.grid, actor, target, spell_id, spell
        ):
            continue
        for slot in range(spell.level, 10):
            if spell_available(turn.state, actor, spell_id, spell, slot):
                return Command("cast_spell", actor, {"spell_id": spell_id, "slot_level": slot, "target": target, **args})
    return None


def rescue_command(turn, actor, patient):
    from .kernel import _NO_ACTION, party_target_refusal, stabilize_refusal

    target = turn.actors[patient]
    if (turn.conditions(actor) & _NO_ACTION or target["hp"] > 0
            or party_target_refusal(turn.state, turn.grid, actor, patient)):
        return None
    if command := _support_cast(turn, actor, patient, ("healing_word", "cure_wounds")):
        return command
    if target.get("stable") or not turn.actors[actor]["resources"]["action"]:
        return None
    if stabilize_refusal(turn.state, turn.grid, actor, patient) is None:
        return Command("stabilize", actor, {"target": patient})
    if turn.speed(actor):
        allowance = turn.actors[actor]["resources"]["movement_ft"] if turn.combat() else turn.speed(actor)
        if path := _companion_route(turn, target["pos"], allowance):
            return Command("move", actor, {"path": path})
    return None


def _door_aid(turn, actor, patient):
    """An open threshold may be the only place to reach a fallen teammate.
    Reserve both steps and leave the door clear if movement is still possible.
    """
    row, target = turn.actors[actor], turn.actors[patient]
    if (not turn.combat() or target["hp"] or not row["hp"] or not turn.speed(actor)
            or not target.get("pos") or "dead" in turn.conditions(patient)):
        return None
    origin, goal = position(row["pos"]), position(target["pos"])
    doors = {position(cell) for edge in turn.state["grid"].get("edges", ())
             if edge.get("kind") == "door" and not edge.get("closed") for cell in edge["cells"]}
    trail = _safe_party_cells(turn) - {goal}
    remaining = row["resources"]["movement_ft"]
    grid = _movement_grid(turn, actor)
    if origin in doors and row.get("moved_turn") == turn.state["turn_id"]:
        for cell in sorted(trail - doors):
            cost = turn.step_cost(actor, origin, cell, grid=grid)
            if cost and cost <= remaining:
                return Command("move", actor, {"path": [list(cell)]})
    elif (row["resources"]["action"] and row.get("moved_turn") != turn.state["turn_id"]
          and origin in trail - doors and distance_ft(origin, goal) > 5):
        for cell in sorted(doors & trail):
            if distance_ft(cell, goal) != 5 or not turn.grid.has_clear_path(cell, goal):
                continue
            there = turn.step_cost(actor, origin, cell, grid=grid)
            back = turn.step_cost(actor, cell, origin, grid=grid)
            if there and back and there + back <= remaining:
                return Command("move", actor, {"path": [list(cell)]})
    return None


def _wake_teammate(turn, actor):
    from .kernel import _NO_ACTION, actor_visible, m25_enabled, shake_awake_refusal

    state = turn.state
    row = turn.actors[actor]
    if (not m25_enabled(state) or not row.get("pos") or not row["resources"]["action"]
            or turn.conditions(actor) & _NO_ACTION):
        return None
    origin = position(row["pos"])
    party = row.get("team") == "party"
    targets = sorted((other for other in state["encounter"]["order"]
                      if other != actor and turn.actors[other].get("team") == row.get("team")
                      and encounter.in_play(turn.actors[other]) and turn.effect_on(other, "hypnotic_pattern")
                      and (not party or turn.visible(other)) and actor_visible(state, turn.grid, actor, other)),
                     key=lambda other: (distance_ft(origin, turn.actors[other]["pos"]), other))
    for target in targets:
        if shake_awake_refusal(state, turn.grid, actor, target) is None:
            return Command("shake_awake", actor, {"target": target})
    allowance = row["resources"]["movement_ft"] if turn.speed(actor) else 0
    if allowance and targets:
        goal = turn.actors[targets[0]]["pos"]
        if party:
            path = _companion_route(turn, goal, allowance)
        else:
            path = _approach(turn, actor, origin, position(goal), 5, allowance, _known_occupants(turn, actor))
        if path:
            return Command("move", actor, {"path": [list(cell) for cell in path]})
    return None


def _hasted_companion_command(turn, actor, player):
    from .kernel import actor_visible, haste_action_available

    state = turn.state
    if not haste_action_available(state, actor):
        return None
    row = turn.actors[actor]
    origin = row["pos"]
    targets = sorted((other for other in encounter.living_hostiles(state, state["encounter"]["order"])
                      if _can_target(turn, actor, other) and turn.visible(other)
                      and actor_visible(state, turn.grid, actor, other)),
                     key=lambda other: (distance_ft(origin, turn.actors[other]["pos"]), other))
    weapons = turn.attack_profiles(actor)
    for target in targets:
        dest = turn.actors[target]["pos"]
        if not turn.grid.has_clear_path(origin, dest):
            continue
        for key in sorted(weapons, key=lambda key: (key == "unarmed", "reach_ft" not in weapons[key], key)):
            profile = weapons[key]
            if distance_ft(origin, dest) <= profile.get("reach_ft", profile.get("range_ft", 0)):
                return Command("attack", actor, {"target": target, "weapon_id": key, "action_source": "haste"})
    goal = turn.actors[player]["pos"] if state.get("companion_stance") == "guard" else (
        turn.actors[targets[0]]["pos"] if targets else None)
    speed = turn.speed(actor)
    if goal is not None and speed:
        allowance = row["resources"]["movement_ft"]
        if path := _companion_route(turn, goal, allowance):
            return Command("move", actor, {"path": path})
        if _companion_route(turn, goal, allowance + speed):
            return Command("combat_maneuver", actor, {"maneuver": "dash", "action_source": "haste"})
    return None


def companion_command(turn, actor):
    from .kernel import (
        _NO_ACTION, actor_visible, help_refusal, m24_enabled, m25_enabled, spell_available, vicious_mockery_target_refusal,
    )

    state = turn.state
    player = state["player_id"]
    row = turn.actors[actor]
    end = Command("end_turn", actor)
    if turn.conditions(actor) & _NO_ACTION or not turn.visible(actor):
        return end
    if m25_enabled(state) and turn.speed(actor):
        origin = position(row["pos"])
        friends = turn.friendly_cells(actor)
        # Revivify can also bring a companion back under a hostile. Never
        # disclose an unseen occupant by changing the companion's route.
        shared = any(key != actor and other.get("pos") == row["pos"] and not other.get("dead")
                     and turn.visible(key) and actor_visible(state, turn.grid, actor, key)
                     for key, other in turn.actors.items())
        if origin in friends or shared:
            grid = _movement_grid(turn, actor)
            exits = [(cost, cell) for cell in _safe_party_cells(turn) - friends
                     if (cost := turn.step_cost(actor, origin, cell, grid=grid)) is not None
                     and cost <= row["resources"]["movement_ft"]]
            if exits:
                return Command("move", actor, {"path": [list(min(exits)[1])]})
    if command := rescue_command(turn, actor, player):
        return command
    if command := _wake_teammate(turn, actor):
        return command
    if (m24_enabled(state) and turn.actors[player]["hp"] > 0 and "paralyzed" in turn.conditions(player)
            and actor_visible(state, turn.grid, actor, player)):
        if command := _support_cast(turn, actor, player, ("lesser_restoration",), condition="paralyzed"):
            return command
    if turn.stand_cost(actor) is not None:
        return Command("combat_maneuver", actor, {"maneuver": "stand"})
    if row["resources"]["action"]:
        for effect in ("grapple", "web", "entangle"):
            if turn.effect_on(actor, effect):
                return Command(f"escape_{effect}", actor)
    if row["resources"]["bonus"] and row.get("features", {}).get("second_wind", {}).get("uses", 0):
        if row["hp"] * 2 <= row["max_hp"]:
            return Command("use_feature", actor, {"feature_id": "second_wind"})
    if (row.get("class_id") == "cleric" and turn.actors[player]["hp"] * 2 <= turn.actors[player]["max_hp"]
            and not turn.effect_on(player, "shield_of_faith") and not row.get("concentration")):
        if command := _support_cast(turn, actor, player, ("shield_of_faith",)):
            return command
    if not row["resources"]["action"]:
        return _door_aid(turn, actor, player) or _hasted_companion_command(turn, actor, player) or end
    if turn.actors[player]["hp"] == 0 and not turn.actors[player].get("stable"):
        if command := _door_aid(turn, actor, player):
            return command
    stance = state.get("companion_stance", "balanced")
    origin = row["pos"]
    targets = sorted((other for other in encounter.living_hostiles(state, state["encounter"]["order"])
                      if _can_target(turn, actor, other) and "dead" not in turn.conditions(other)
                      and turn.visible(other) and actor_visible(state, turn.grid, actor, other)),
                     key=lambda other: (turn.actors[other]["hp"] if stance == "aggressive" else 0,
                                        distance_ft(origin, turn.actors[other]["pos"]), other))
    if stance == "guard":
        if turn.speed(actor) and distance_ft(origin, turn.actors[player]["pos"]) > 5:
            if path := _companion_route(turn, turn.actors[player]["pos"], row["resources"]["movement_ft"]):
                return Command("move", actor, {"path": path})
        for target in targets:
            if not turn.effect_on(target, "helped") and help_refusal(state, turn.grid, actor, target) is None:
                return Command("help", actor, {"target": target})
    for target in targets:
        dest = turn.actors[target]["pos"]
        reach = distance_ft(origin, dest)
        if not turn.grid.has_clear_path(origin, dest):
            continue
        if row.get("class_id") == "cleric":
            spell = turn.rules.spells["sacred_flame"]
            if reach <= spell.range_ft and spell_available(state, actor, "sacred_flame", spell, 0):
                return Command("cast_spell", actor, {"spell_id": "sacred_flame", "target": target})
        if row.get("class_id") == "bard":
            spell = turn.rules.spells["vicious_mockery"]
            if (spell_available(state, actor, "vicious_mockery", spell, 0)
                    and vicious_mockery_target_refusal(state, turn.grid, actor, target, spell) is None):
                return Command("cast_spell", actor, {"spell_id": "vicious_mockery", "target": target})
        if (stance == "balanced" and row.get("class_id") == "fighter" and not turn.effect_on(target, "helped")
                and turn.actors[player]["hp"] > 0 and turn.actors[player].get("class_id") == "rogue"
                and help_refusal(state, turn.grid, actor, target) is None):
            return Command("help", actor, {"target": target})
        weapons = turn.attack_profiles(actor)
        for key in sorted(weapons, key=lambda key: (key == "unarmed", "reach_ft" not in weapons[key], key)):
            profile = weapons[key]
            if reach <= profile.get("reach_ft", profile.get("range_ft", 0)):
                return Command("attack", actor, {"target": target, "weapon_id": key})
    if targets and turn.speed(actor):
        if path := _companion_route(turn, turn.actors[targets[0]]["pos"], row["resources"]["movement_ft"]):
            return Command("move", actor, {"path": path})
    return _door_aid(turn, actor, player) or end


def _can_target(turn, actor, target):
    from .kernel import charmed_by

    return "charmed" not in turn.conditions(actor) or not charmed_by(turn.state, actor, target)


def _flee(turn, actor, caster):
    row = turn.actors[actor]
    if encounter.companion(turn.state) is not None:
        from .kernel import actor_visible

        caster_pos = (turn.actors[caster].get("pos") if actor_visible(turn.state, turn.grid, actor, caster)
                      else row.get("ai_last_seen_party", {}).get(caster))
    elif not turn.effect_on(caster, "hidden"):
        caster_pos = turn.actors[caster].get("pos")
    elif caster == turn.state.get("player_id"):
        caster_pos = row.get("ai_last_seen")
    else:
        caster_pos = None
    if row.get("pos") is None or caster_pos is None or not turn.speed(actor):
        return None

    origin, source = position(row["pos"]), position(caster_pos)
    occupied = _known_occupants(turn, actor)
    grid = _movement_grid(turn, actor)
    spikes = _known_spikes(turn, actor)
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
                if dest in occupied or dest in spikes or distance_ft(dest, source) < distance:
                    continue
                step = turn.step_cost(actor, cell, dest, grid=grid)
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
    from .kernel import visible_cell

    allowed = ({cell for cell in turn.grid.cells if visible_cell(turn.state, turn.grid, actor, cell)}
               if turn.grid.lighting_enabled else None)
    grid = _movement_grid(turn, actor)
    avoid = _known_spikes(turn, actor)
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
        path = grid.path(origin, cell, occupied=occupied | avoid, allowed=allowed)
        if not path:
            continue
        length = 0
        prefix = []
        for src, dest in zip([origin, *path], path):
            length += turn.step_cost(actor, src, dest, grid=grid)
            if length > allowance:
                break
            prefix.append(dest)
        if prefix and distance_ft(prefix[-1], target) < distance_ft(origin, target):
            paths.append((distance_ft(prefix[-1], target), len(prefix), prefix))
    return min(paths)[2] if paths else []


def _retreat(turn, actor, origin, target, reach, allowance, occupied):
    from .kernel import visible_cell

    allowed = ({cell for cell in turn.grid.cells if visible_cell(turn.state, turn.grid, actor, cell)}
               if turn.grid.lighting_enabled else None)
    grid = _movement_grid(turn, actor)
    avoid = _known_spikes(turn, actor)
    options = []
    for cell in grid.cells:
        if distance_ft(cell, target) <= reach or distance_ft(origin, cell) > allowance:
            continue
        path = grid.path(origin, cell, occupied=occupied | avoid, allowed=allowed)
        if path:
            cost = sum(turn.step_cost(actor, a, b, grid=grid) for a, b in zip([origin, *path], path))
            if cost <= allowance:
                options.append((cost, cell, path))
    return min(options)[2] if options else []
