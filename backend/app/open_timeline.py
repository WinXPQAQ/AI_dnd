"""Ordered world events and in-flight travel. All pending work lives in the save."""
from __future__ import annotations

from hashlib import sha256
import json


def schedule(seed):
    events = {}
    for spec in seed.get("events", ()):
        # Old worlds lacked IDs. Never use actor or list position as an idempotency key.
        key = spec.get("id")
        if not key:
            fingerprint = json.dumps(spec, sort_keys=True, separators=(",", ":")).encode()
            key = "legacy_" + sha256(fingerprint).hexdigest()[:20]
        event = {**spec, "id": key}
        if key in events and events[key] != event:
            raise ValueError("时间线上有重复的事件编号。")
        events[key] = event
    return sorted(events.values(), key=lambda e: (e["at"], e["id"]))


def upgrade(world):
    state = world.state
    state.setdefault("transit", {})
    if state.get("timeline_version") == 2:
        return
    fired = state["fired_events"]
    state["fired_events"] = []
    for key in fired:
        # v1 could only have executed the first event of a given actor.
        match = next((e for e in world.events if e.get("actor") == key and e["at"] <= world.clock), None)
        state["fired_events"].append(match["id"] if match else key)
    state["timeline_version"] = 2


def depart(world, actor, route, followers):
    at = world.clock
    legs = []
    for passage, place, edge in route:
        at += edge["minutes"]
        legs.append({"passage": passage, "to": place, "at": at})
    for traveler in [actor, *followers]:
        world.state["transit"][traveler] = {"legs": list(legs), "arrives_at": at,
                                             "accompanying": actor == "player"}
    if actor != "player":
        world.people[actor].pop("following", None)


def settle_travel(world):
    trips = world.state["transit"]
    lines = []
    arrived = []
    # Commit positions as a group before evaluating sightlines or knocking.
    for actor, trip in list(trips.items()):
        player = actor == "player"
        person = world.people.get(actor)
        here = world.location if player else person["at"]
        legs = trip["legs"]
        while legs and legs[0]["at"] <= world.clock:
            leg = legs.pop(0)
            edge = world.state["passages"].get(leg["passage"])
            if (not edge or edge.get("closed") or edge.get("locked")
                    or set(edge["ends"]) != {here, leg["to"]}):
                # A barrier changed while travelling. Stay at the last reached node.
                legs.clear()
                trip.pop("knock", None)
                trip.pop("appointment", None)
                trip["blocked"] = True
                if not player:
                    person.pop("following", None)
                break
            here = leg["to"]
            world.materialize(here)
            if player:
                world.state["location"] = here
                if here not in world.state["discovered"]:
                    world.state["discovered"].append(here)
            else:
                person["at"] = here
        if not legs:
            del trips[actor]
            if not player:
                arrived.append((actor, here, trip))
    for actor, here, trip in sorted(arrived):
        if "appointment" in trip:
            world.state["npc_agenda_done"].setdefault(actor, []).append(trip["appointment"])
        if here == world.position("player") and not (trip.get("accompanying") or trip.get("blocked")):
            lines.append(f"{world.name(actor)}走到{world.place_name(here)}。")
        if trip.get("knock") and (here != world.position("player")
                                  or world.state["passages"][trip["knock"]].get("closed")):
            knock = world.apply(actor, {"tool": "knock", "args": {"passage": trip["knock"]}})
            if knock.public:
                lines.append(knock.text)
    if arrived:
        world.observe_people()
    return lines


def fire(world, event):
    actor = event.get("actor")
    if "boarding" in event:
        return world._board_police(event)
    place = event.get("place")
    en_route = actor in world.state["transit"]
    if actor and place and not en_route:
        # A scheduled appearance cannot override travel already committed to the ledger.
        world.people[actor]["at"] = place
        world.observe_people()
    for change in event.get("effects", ()):
        edge = world.state["passages"][change["passage"]]
        edge.update({k: change[k] for k in ("closed", "locked") if k in change})
        if edge.get("locked"):
            edge["closed"] = True

    signals = event.get("signals")
    audience = event.get("audience")
    recipients = {}
    for viewer in ("player", *world.people):
        here = world.position(viewer)
        if audience is not None and viewer not in audience:
            continue
        if signals is not None:
            text = signals.get(here if here is not None else "en_route")
        elif actor and place and en_route:
            # Effects and location-specific signals still settle, even if the speaker is absent.
            text = None
        elif not place or here == place or (actor and here in world.visible_places(actor)):
            text = event.get("text")
        else:
            text = None
        if text and (here is not None or viewer in world.state["transit"]):
            recipients.setdefault(text, []).append(viewer)
    lines = []
    for text, viewers in recipients.items():
        world.record(text, "现场", viewers, event_id=event["id"], actor=actor)
        if "player" in viewers:
            lines.append(text)
    return lines


def appointments(world):
    """A visit time is a desired contact time. Account for the trip to the door."""
    for actor, npc in world.people.items():
        if world.position(actor) is None or npc.get("intention") or npc.get("following"):
            continue
        profile = world.seed["npcs"].get(actor, {})
        for key, target in profile.get("agenda_visits", {}).items():
            tick = int(key)
            if tick < world.clock or tick in world.state["npc_agenda_done"].get(actor, []):
                continue
            contact = profile.get("agenda_contacts", {}).get(key)
            if contact and contact in world.here(actor):
                continue
            approach = world.approach(actor, target)
            if approach:
                _, _, duration = approach
                yield tick - duration, tick, actor, target


def next_checkpoint(world, limit):
    ticks = [e["at"] for e in world.events if e["id"] not in world.state["fired_events"]]
    ticks.extend(t for npc in world.people.values() for t in npc["agenda"])
    ticks.extend(npc["arrives_at"] for npc in world.people.values() if "arrives_at" in npc)
    ticks.extend(t["legs"][0]["at"] for t in world.state["transit"].values())
    ticks.extend(start for start, *_ in appointments(world))
    return min((tick for tick in ticks if world.clock < tick < limit), default=limit)


def advance(world, minutes):
    if type(minutes) is not int or minutes < 0:
        raise ValueError("时间只能向前推进。")
    end = world.clock + minutes
    fired = world.state["fired_events"]
    lines = []
    while True:
        # At a tie, settle external changes before deciding if an arrival is possible.
        for event in world.events:
            if event["at"] <= world.clock and event["id"] not in fired:
                lines.extend(fire(world, event))
                fired.append(event["id"])
        lines.extend(settle_travel(world))
        for start, tick, actor, target in sorted(appointments(world)):
            if start != world.clock or world.position(actor) is None:
                continue
            for result in world.visit(actor, target):
                if result.public and result.text:
                    lines.append(result.text)
            if actor in world.state["transit"]:
                world.state["transit"][actor]["appointment"] = tick
            else:
                world.state["npc_agenda_done"].setdefault(actor, []).append(tick)
        lines.extend(world.boarding_contact())
        if world.clock == end:
            return lines
        world.state["clock"] = next_checkpoint(world, end)
