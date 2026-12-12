"""Private observation ledger and per-viewer projections for open adventures."""


def install_initial_knowledge(world):
    """Also upgrade old snapshots without renumbering any existing observation."""
    facts = world.seed["facts"]
    existing = set()
    provenance = {}
    last_speech = None
    for note in world.state["observations"]:
        key = note["fact"]
        if note["source"] == "开场前已知" and key in facts:
            note["text"] = facts[key]["text"]
            note["audience"] = [a for a in note["audience"] if a in facts[key]["knowers"]]
            existing.update((key, a) for a in note["audience"])
        elif note["kind"] == "speech":
            last_speech = note
        elif note["kind"] == "claim":
            # v1 copied the entire fact into testimony, even if it was never said.
            note["fact"] = None
            if last_speech and last_speech["audience"] == note["audience"]:
                speaker = last_speech.get("speaker")
                origin, basis = provenance.get((speaker, key), (last_speech["id"], last_speech["id"]))
                note.update(text=last_speech["text"], speaker=speaker, origin_id=origin, basis_id=basis,
                            private=last_speech.get("private", False))
                note["audience"] = [a for a in note["audience"] if a != speaker]
                last_speech.setdefault("origins", []).append(origin)
                for viewer in note["audience"]:
                    provenance.setdefault((viewer, key), (origin, note["id"]))
            else:
                note["audience"] = []
        if note["kind"] == "observation" and key:
            for viewer in note["audience"]:
                provenance[viewer, key] = (note["id"], note["id"])
    for key, fact in facts.items():
        for viewer in fact["knowers"]:
            if (key, viewer) not in existing:
                world.record(fact["text"], "开场前已知", [viewer], fact=key, at=world.seed["clock"])
    world.state["observation_version"] = 2


def project(world, row, viewer):
    """A pronoun belongs to a viewer, never to the persisted description."""
    note = dict(row)
    if "action" in row:
        def subject(entity):
            return "你" if entity == viewer else world.known_name(viewer, entity)

        verb, suffix = row["action"]
        target = subject(row["target"]) if row.get("target") else ""
        note["text"] = subject(row["actor"]) + verb + target + suffix
    if row["kind"] in ("speech", "claim") and row.get("speaker"):
        source = world.known_name(viewer, row["speaker"])
        note["source"] = source + ("的说法" if row["kind"] == "claim" else "")
    return note


def evidence(known, facts, references):
    """Resolve citations exclusively inside the speaker's own window."""
    direct = {n["fact"]: n for n in known if n["fact"] and n["kind"] == "observation"}
    by_id = {n["id"]: n for n in known}
    cited = {}
    for keys, available in ((facts, direct), (references, by_id)):
        if keys is None:
            continue
        if not isinstance(keys, list) or len(keys) > 8:
            return None
        for key in keys:
            if not isinstance(key, str) or key not in available:
                return None
            note = available[key]
            for origin in note.get("origins") or [note.get("origin_id", note["id"])]:
                cited[origin] = note["id"]
    return cited


def beliefs(known):
    """One current report per independent source. A retelling is never a new witness."""
    reports = {}
    for note in known:
        if note["kind"] == "claim":
            reports[note.get("origin_id", note["id"])] = {
                "ref": note["id"], "source": note["source"], "text": note["text"], "status": "未核实",
            }
    return list(reports.values())[-8:]
