"""Project an adventure turn into the player and director's read models."""
from copy import deepcopy


def player_changes(before, after, minutes):
    changes = []
    if minutes or before["time"] != after["time"]:
        elapsed = f"（+{minutes}分）" if minutes > 0 else ""
        changes.append({"kind": "time", "op": "update", "label": after["time"] + elapsed})
    stayed = before["location"]["id"] == after["location"]["id"]
    if not stayed:
        place = after["location"]
        changes.append({"kind": "location", "op": "update", "id": place["id"], "label": f"移步至{place['name']}"})

    for field, kind, label in (("npcs", "npc", "name"), ("inventory", "inventory", "name"),
                               ("clues", "clue", "text"), ("agreements", "agreement", "status")):
        if field == "npcs" and not stayed:
            continue
        earlier = {item["id"]: item for item in before.get(field, ())}
        later = {item["id"]: item for item in after.get(field, ())}
        for identifier, item in later.items():
            if earlier.get(identifier) == item:
                continue
            op = "update" if identifier in earlier else "add"
            changes.append(_player_change(kind, op, identifier, item[label]))
        for identifier, item in earlier.items():
            if identifier not in later:
                changes.append(_player_change(kind, "remove", identifier, item[label]))
    old_combat, combat = before.get("combat"), after.get("combat")
    if old_combat is not None and combat is not None:
        player = ("level", "hp", "max_hp", "attack", "defense", "xp")
        if any(old_combat[key] != combat[key] for key in player):
            label = (f"等级 {combat['level']} · 生命 {combat['hp']}/{combat['max_hp']} · "
                     f"攻击 {combat['attack']} · 防御 {combat['defense']} · 经验 {combat['xp']}")
            changes.append({"kind": "combat", "op": "update", "id": "player", "label": label})
    return changes


def _player_change(kind, op, identifier, label):
    if kind == "npc":
        label += {"add": "到场", "remove": "离开"}.get(op, "")
    elif kind == "agreement":
        label = "约定：" + label
    return {"kind": kind, "op": op, "id": identifier, "label": label}


def world_diff(before, after, minutes, facts, rejected):
    def added(field, earlier, later, label="name"):
        known = {row["id"] for row in earlier[field]}
        return [row[label] for row in later[field] if row["id"] not in known]

    stayed = before["location"]["id"] == after["location"]["id"]
    return {
        "time_from": before["time"],
        "time_to": after["time"],
        "time_delta_min": minutes,
        "location_from": before["location"]["name"],
        "location_to": after["location"]["name"],
        "committed_facts": list(dict.fromkeys(facts)),
        "rejected_actions": rejected,
        "items_added": added("inventory", before, after),
        "items_removed": added("inventory", after, before),
        "clues_added": added("clues", before, after, "text"),
        "npcs_entered": added("npcs", before, after) if stayed else [],
        "npcs_left": added("npcs", after, before) if stayed else [],
    }


def visible_trace(trace, include_details=False):
    if include_details:
        return trace
    view = deepcopy(trace)

    def public_cue(cue):
        if cue is None:
            return None
        redacted = {field: cue[field] for field in ("npc_id", "npc_name", "gate_status") if field in cue}
        if cue["gate_status"] != "accepted":
            redacted["gate_reason"] = "提示未通过当前场景的知情门禁。"
        return redacted

    view["dm"]["director_cues"] = [public_cue(cue) for cue in view["dm"]["director_cues"]]
    for window in view["npcs"]:
        count = window["context_summary"]["memory_count"]
        window["context_summary"] = {"memory_count": count, "memory_tail": [], "allowed_facts": []}
        window["raw_output"] = ""
        window["proposed_action"] = None
        window["received_cue"] = public_cue(window.get("received_cue"))
        window["guardrail"] = {"status": window["guardrail"]["status"]}
    return view
