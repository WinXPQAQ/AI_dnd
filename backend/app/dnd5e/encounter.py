"""Read and upgrade the persisted encounter independently of the combat clock."""


def status(state):
    current = state.get("encounter")
    if not current:
        return None
    return current.get("status", "active" if state["mode"] == "turn_based" else "paused")


def identifier(state):
    current = state.get("encounter")
    return current.get("encounter_id", "enc_1_legacy") if current else None


def upgrade(state):
    """Preserve an M2 save's order, position, and any outstanding continuation."""
    if current := state.get("encounter"):
        state["encounter_seq"] = max(1, state.get("encounter_seq", 0))
        current.setdefault("encounter_id", identifier(state))
        current.setdefault("status", status(state))
        current.setdefault("roster", list(current["order"]))
        if "template_id" not in current:
            for key, template in state.get("encounters", {}).items():
                if template.get("default") and set(template["roster"]) == set(current["roster"]):
                    current.update(template_id=key, label=template["label"])
                    break


def add_participant(state, actor, score):
    current = state.get("encounter")
    if current is None or actor in current["order"]:
        return
    active = current["order"][current["index"]]
    if actor not in current["roster"]:
        current["roster"].append(actor)
    current["scores"][actor] = score
    current["order"] = sorted((*current["order"], actor), key=lambda person: (-current["scores"][person], person))
    current["index"] = current["order"].index(active)


def next_identifier(state):
    state["encounter_seq"] = state.get("encounter_seq", 0) + 1
    return f"enc_{state['encounter_seq']}"


def cleared(state, template_id):
    return any(row.get("template_id") == template_id and row["outcome"] == "cleared"
               for row in state.get("completed_encounters", ()))


def hostile_roster(state, roster):
    return [actor for actor in roster if actor in state["actors"]
            and state["actors"][actor].get("team", state["actors"][actor].get("faction")) == "hostile"]


def in_play(row):
    return row["hp"] > 0 and not row.get("dead")


def living_hostiles(state, roster):
    return [actor for actor in hostile_roster(state, roster) if in_play(state["actors"][actor])]


def undefeated_hostiles(state, roster):
    if companion(state) is None:
        return living_hostiles(state, roster)
    return [actor for actor in hostile_roster(state, roster) if not state["actors"][actor].get("dead")
            and (state["actors"][actor]["hp"] > 0 or state["actors"][actor].get("death_saves"))]


def companion(state):
    return state["actors"].get("ally") if state.get("companion_id") else None


def participant(state, actor):
    row = state["actors"][actor]
    return in_play(row) or (companion(state) is not None
                            and (actor in (state.get("player_id"), "ally") or row.get("death_saves"))
                            and not row.get("dead"))


def solo_player(state, actor):
    if (ally := companion(state)) is not None and not ally.get("dead"):
        return False
    return actor == state.get("player_id") and all(
        other == actor or row.get("team") != "party" or not in_play(row)
        for other, row in state["actors"].items()
    )


def zone_template(state, actor):
    zone = state["actors"][actor].get("zone")
    return next((key for key, row in state.get("encounters", {}).items()
                 if row.get("trigger_on_enter_zone") and row["trigger_on_enter_zone"] == zone
                 and not cleared(state, key)), None)


def local_template(state, actor, targets=(), *, include_default=True):
    zone = state["actors"][actor].get("zone")
    templates = state.get("encounters", {})
    available = {key: row for key, row in templates.items() if not cleared(state, key)}
    if targets:
        return next((key for key, row in available.items() if set(targets).intersection(row["roster"])), None)
    return (zone_template(state, actor)
            or next((key for key, row in available.items() if zone in row.get("trigger_zones", ())), None)
            or next((key for key, row in available.items()
                     if row.get("default") and (include_default
                         or not (row.get("trigger_zones") or row.get("trigger_on_enter_zone")))), None))
