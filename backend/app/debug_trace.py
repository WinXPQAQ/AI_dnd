"""The director drawer's v1 read model, separate from the saved trace format."""


_VISIBLE_RULE_INTENTS = {"dm_adjudicate", "gibberish", "open_trpg"}


def _events(dm, diff):
    events = []
    intent = dm.get("intent_source")
    steps = dm.get("proposed_steps")
    if steps or intent in _VISIBLE_RULE_INTENTS:
        event = {"kind": "dm_steps", "steps": " → ".join(steps or (intent,)),
                 "intent_source": intent}
        if dm.get("adjudication_kind"):
            event["adjudication_kind"] = dm["adjudication_kind"]
        events.append(event)
    if diff.get("time_delta_min", 0) or diff.get("time_from") != diff.get("time_to"):
        events.append({"kind": "world_clock_advanced", "from": diff["time_from"], "to": diff["time_to"],
                       "delta_min": diff.get("time_delta_min", 0)})
    if diff.get("location_from") != diff.get("location_to"):
        events.append({"kind": "location_changed", "from": diff["location_from"], "to": diff["location_to"]})
    for field, kind, value_key, extra in (
        ("items_added", "item_transferred", "item", {"op": "add"}),
        ("items_removed", "item_transferred", "item", {"op": "remove"}),
        ("clues_added", "fact_witnessed", "clue", {}),
        ("npcs_entered", "npc_entered", "actor_id", {}),
        ("npcs_left", "npc_left", "actor_id", {}),
        ("committed_facts", "fact_committed", "text", {}),
        ("rejected_actions", "action_rejected", "detail", {}),
    ):
        events.extend({"kind": kind, value_key: value, **extra} for value in diff.get(field, ()))
    return events


def _cue(cue):
    result = {field: cue[field] for field in ("npc_id", "npc_name", "pacing", "focus_fact_ids", "blocked_fact_ids")
              if field in cue}
    if cue["gate_status"] == "accepted":
        result["decision"] = "accepted"
    else:
        reason = cue.get("gate_reason", "")
        result.update(decision="rejected", reason="actor_unavailable")
        if cue.get("blocked_fact_ids"):
            result["reason"] = "fact_unavailable"
        elif "不支持" in reason or "议程" in reason:
            result["reason"] = "unsupported_cue"
    return result


def _model_call(role, entry, **details):
    return {"role": role, "model": entry.get("model") or "deterministic", "duration_ms": round(entry.get("latency_ms", 0)),
            "first_text_ms": entry.get("first_text_ms"), "allowed_fact_ids": [], **details}


def trace_with_model_windows(trace):
    if "npcs" not in trace:
        return trace
    return {**trace, "npcs": [npc for npc in trace["npcs"] if npc.get("source") != "authored_testimony"]}


def director_trace(session_id, trace):
    dm = trace["dm"]
    narrator = trace["narrator"]
    calls = []
    intent = dm.get("intent_source")
    if intent in _VISIBLE_RULE_INTENTS or (dm.get("model") and intent != "rule"):
        provenance = {key: dm[key] for key in ("adjudication_kind", "adjudication_source",
                                               "adjudication_attempts", "adjudication_rejections") if key in dm}
        calls.append(_model_call("dm", dm, intent_source=intent, **provenance))
    for npc in trace["npcs"]:
        if not npc.get("model"):
            continue
        context, guardrail = npc["context_summary"], npc["guardrail"]
        calls.append(_model_call("npc", npc, actor_id=npc["npc_id"], actor_name=npc["npc_name"],
                                 allowed_fact_ids=context["allowed_facts"], memory_count=context["memory_count"],
                                 guardrail_status=guardrail["status"], guardrail_reason=guardrail.get("reason")))
    if narrator.get("model"):
        calls.append(_model_call("narrator", narrator))
    events = _events(dm, trace["world_diff"])
    if trace.get("orientation"):
        events.append({"kind": "orientation", "trigger": trace["orientation"]})
    if "tool_calls" in dm:
        events.extend({"kind": "dm_tool_call", **call} for call in dm["tool_calls"])
    if "npc_actions" in trace:
        events.extend({"kind": "npc_autonomous_action", "actor_id": action["npc_id"], **action}
                      for action in trace["npc_actions"])
    result = {"session_id": session_id, "turn_counter": trace["turn"], "player_text": trace["player_text"],
              "events": events, "cues": [_cue(cue) for cue in dm["director_cues"]],
              "model_calls": calls}
    if "tool_calls" in dm:
        result["dm"] = {"tool_calls": dm["tool_calls"]}
        result["tool_calls"] = dm["tool_calls"]
    for key in ("npc_actions", "clock_delta", "budget"):
        if key in trace:
            result[key] = trace[key]
    if trace.get("request_id"):
        result["request_id"] = trace["request_id"]
    return result
