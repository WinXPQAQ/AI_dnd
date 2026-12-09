"""Narrow the DM's ephemeral cue to IDs and bounded acting directions."""
import re


ID = re.compile(r"[\w:./@-]{1,120}")
PACING = ("brief", "probe", "evasive", "leave", "normal")
MOODS = ("neutral", "warm", "cautious", "impatient")
FIELDS = {"npc_id", "pacing", "mood_nudge", "focus_fact_ids", "agenda_hint"}


def cue_candidate(raw) -> dict:
    """Preserve validation failures without carrying model-written instructions."""
    if not isinstance(raw, dict):
        return {"npc_id": "", "_invalid": True}
    cue = {}
    invalid = bool(raw.keys() - FIELDS)
    for key in ("npc_id", "agenda_hint"):
        value = raw.get(key)
        if isinstance(value, str) and ID.fullmatch(value):
            cue[key] = value
        elif key in raw:
            invalid = True
    for key, allowed in (("pacing", PACING), ("mood_nudge", MOODS)):
        if raw.get(key) in allowed:
            cue[key] = raw[key]
        elif key in raw:
            invalid = True
    facts = raw.get("focus_fact_ids", [])
    if isinstance(facts, list) and len(facts) <= 6 and all(isinstance(v, str) and ID.fullmatch(v) for v in facts):
        if facts:
            cue["focus_fact_ids"] = list(dict.fromkeys(facts))
    else:
        invalid = True
    if invalid:
        cue["_invalid"] = True
    return cue
