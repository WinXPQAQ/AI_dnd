"""Project an adventure turn into the player and director's read models."""
from copy import deepcopy


def player_view(world):
    view = world.player_view()
    if view["finished"]:
        return view
    actions = [
        {"label": f"去{place['name']}", "text": f"我去{place['name']}。", "kind": "move"}
        for place in view["location"]["connections"]
    ]
    actions.extend(
        {"label": f"和{npc['name']}搭话", "text": f"我想和{npc['name']}聊聊。", "kind": "talk"}
        for npc in view["npcs"]
    )
    appointment = view.get("appointment")
    if appointment and appointment.get("action"):
        actions.append({"label": appointment["label"], "text": appointment["action"], "kind": "appointment"})
    return {**view, "suggested_actions": actions}


def world_diff(before, after, minutes, facts, rejected):
    def added(field, earlier, later, label="name"):
        known = {row["id"] for row in earlier[field]}
        return [row[label] for row in later[field] if row["id"] not in known]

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
        "npcs_entered": added("npcs", before, after),
        "npcs_left": added("npcs", after, before),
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
