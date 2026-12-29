"""Session engine adapter bridging the D&D 5e SRD 5.2.1 kernel into AIDND HTTP/SSE."""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import secrets
import threading
import time
from copy import deepcopy
from pathlib import Path
from typing import Any, Iterator

from game_engine import TurnConflict
from llm_client import LLMClient
from model_runtime import dnd_registry

from . import companion_voice, compendium, kernel, narrator
from .dice import SeededRng
from .types import Command, Resolution

try:
    from . import projection as _projection
except ImportError:  # pragma: no cover - wired in M2
    _projection = None

try:
    from . import turn_runner as _turn_runner
except ImportError:  # pragma: no cover - wired in M2
    _turn_runner = None


def _entry(kind: str, speaker: str, text: str, *, request_id: str | None = None,
           rolls: list[dict[str, Any]] | None = None,
           unexecuted_clause: str | None = None) -> dict[str, Any]:
    row: dict[str, Any] = {"kind": kind, "speaker": speaker, "text": text, "timestamp": time.time()}
    if request_id:
        row["request_id"] = request_id
    if rolls:
        row["rolls"] = rolls
    if isinstance(unexecuted_clause, str) and unexecuted_clause.strip():
        row["unexecuted_clause"] = unexecuted_clause.strip()
    return row


def _extract_unexecuted_clause(trace: dict[str, Any] | None) -> str | None:
    """Whitelist-extract ONLY the public unexecuted_clause hint from Resolution.trace."""
    if not isinstance(trace, dict):
        return None
    raw = trace.get("unexecuted_clause")
    if isinstance(raw, str):
        cleaned = raw.strip()
        return cleaned or None
    return None


def _derive_public_objective(state: dict[str, Any]) -> dict[str, str] | None:
    """Fallback public objective derived strictly from committed facts (no hidden-seed leaks)."""
    spec = (state.get("meta") or {}).get("objective_spec") or {}
    door_id = spec.get("door_id") or "vault_door"
    sanctum_zone = spec.get("sanctum_zone") or "altar_vault"
    first_enc = spec.get("first_encounter_id") or "cellar_scouts"
    second_enc = spec.get("second_encounter_id") or "altar_guardian"
    guardian_ids = tuple(spec.get("guardian_ids") or ("vault_skeleton",))
    relic_id = spec.get("relic_id") or (state.get("victory") or {}).get("relic_object_id") or "sealed_scroll"
    stages = spec.get("stages") or {}
    base_meta = {"door_id": door_id, "sanctum_zone": sanctum_zone, "relic_id": relic_id}

    ending = state.get("ending")
    if ending:
        if isinstance(ending, dict) and ending.get("outcome") == "defeat":
            return {
                "id": "defeat",
                "kind": "defeat",
                "label": ending.get("title") or "冒险者重伤阵亡，本次探索失败",
                "status": "failed",
                **base_meta,
            }
        return {
            "id": "victory",
            "kind": "victory",
            "label": spec.get("victory_label") or "已取得封印羊皮纸，遗迹地窖通关",
            "status": "completed",
            **base_meta,
        }
    enc = state.get("encounter") or {}
    actors = state.get("actors") or {}
    guardian_alive = any(
        isinstance(actors.get(gid), dict)
        and actors[gid].get("hp", 0) > 0
        and not actors[gid].get("dead")
        for gid in guardian_ids
    )
    if enc.get("template_id") == second_enc or guardian_alive:
        st = stages.get("defeat_guardian") or {}
        return {
            "id": st.get("id") or "defeat_altar_guardian",
            "kind": "defeat_guardian",
            "label": st.get("label") or "击败祭坛骸骨守卫",
            "status": "active",
            **base_meta,
        }
    door = next(
        (e for e in (state.get("grid") or {}).get("edges", ()) if isinstance(e, dict) and e.get("id") == door_id),
        None,
    )
    if not door:
        return None
    pc_zone = (actors.get("pc") or {}).get("zone")
    if (not door.get("locked") and not door.get("closed")) or pc_zone == sanctum_zone:
        st = stages.get("claim_relic") or {}
        return {
            "id": st.get("id") or "claim_sealed_scroll",
            "kind": "claim_relic",
            "label": st.get("label") or "进入祭坛密室取走封印羊皮纸",
            "status": "active",
            **base_meta,
        }
    if not door.get("locked") and door.get("closed"):
        st = stages.get("open_door") or {}
        return {
            "id": st.get("id") or "open_vault_door",
            "kind": "open_door",
            "label": st.get("label") or "祭坛石门已解锁，推开石门进入密室",
            "status": "active",
            **base_meta,
        }
    completed_ids = {
        row.get("template_id") for row in (state.get("completed_encounters") or ()) if isinstance(row, dict)
    }
    first_roster = [
        aid for aid in ((state.get("encounters") or {}).get(first_enc) or {}).get("roster", ("goblin_1", "goblin_2"))
        if aid != "pc"
    ]
    first_cleared = first_enc in completed_ids or (
        bool(first_roster)
        and all(
            isinstance(actors.get(aid), dict) and (actors[aid].get("hp", 0) <= 0 or actors[aid].get("dead"))
            for aid in first_roster
        )
    )
    has_tools = any(
        isinstance(obj, dict) and oid == "thieves_tools" and obj.get("holder") == "pc" and not obj.get("spent")
        for oid, obj in (state.get("objects") or {}).items()
    )
    if first_cleared:
        st = (stages.get("unlock_door_thieves") if has_tools else None) or stages.get("unlock_door") or {}
        default_label = (
            "斥候已清场，拨动铁栏拉杆、用铜钥匙或盗贼工具解锁祭坛石门"
            if has_tools
            else "斥候已清场，拨动铁栏拉杆或用铜钥匙解锁祭坛石门"
        )
        return {
            "id": st.get("id") or "unlock_vault_door",
            "kind": "unlock_door",
            "label": st.get("label") or default_label,
            "status": "active",
            **base_meta,
        }
    st = stages.get("initial") or {}
    return {
        "id": st.get("id") or "clear_or_bypass_scouts",
        "kind": "initial",
        "label": st.get("label") or "应对地窖斥候，寻找开启北侧祭坛石门的机关或钥匙",
        "status": "active",
        **base_meta,
    }


def _fallback_tactical_map(state: dict[str, Any]) -> dict[str, Any]:
    """Fog-of-war safe fallback tactical_map projection matching M4 contract v1."""
    from .grid import TacticalGrid

    grid_data = state.get("grid") or {}
    objects = state.get("objects") or {}
    actors = state.get("actors") or {}
    pc = actors.get("pc") or {}
    pc_pos_raw = pc.get("pos")
    if not pc_pos_raw or len(pc_pos_raw) != 2:
        return {"cell_ft": int(grid_data.get("cell_ft", 5)), "cells": [], "barriers": [], "tokens": [], "areas": []}
    pc_pos = (int(pc_pos_raw[0]), int(pc_pos_raw[1]))
    tgrid = TacticalGrid(grid_data, objects=objects)
    blinded = "blinded" in kernel.conditions_for(state, "pc")
    visible_set = {pc_pos} if blinded else {
        c for c in tgrid.cells if c == pc_pos or tgrid.can_see(pc_pos, c)
    }

    # Collect difficult cells from visible grease effects
    grease_cells: set[tuple[int, int]] = set()
    areas: list[dict[str, Any]] = []
    clock = int(state.get("clock_sec", 0))
    for eff in (state.get("effects") or {}).values():
        if not isinstance(eff, dict):
            continue
        kind = eff.get("kind")
        if kind not in ("grease", "oil", "burning_oil", "web", "burning_web", "fog_cloud", "spirit_guardians"):
            continue
        raw_cells = eff.get("cells") or ([eff["pos"]] if eff.get("pos") else [])
        clipped = sorted({
            (int(p[0]), int(p[1]))
            for p in raw_cells
            if isinstance(p, (list, tuple)) and len(p) == 2 and (int(p[0]), int(p[1])) in visible_set
        })
        if not clipped:
            continue
        if kind in ("grease", "web"):
            grease_cells.update(clipped)
        area_row: dict[str, Any] = {"kind": kind, "cells": [[x, y] for x, y in clipped]}
        if isinstance(eff.get("expires_at_sec"), int):
            area_row["remaining_sec"] = max(0, int(eff["expires_at_sec"]) - clock)
        areas.append(area_row)

    cover_by_cell = {
        (int(row["pos"][0]), int(row["pos"][1])): int(row["bonus"])
        for row in (grid_data.get("cover") or ())
        if isinstance(row, dict) and isinstance(row.get("pos"), (list, tuple)) and len(row["pos"]) == 2
    }
    hazard_by_cell = {
        (int(row["pos"][0]), int(row["pos"][1])): str(row.get("kind") or "ember")
        for row in (grid_data.get("hazards") or ())
        if isinstance(row, dict) and isinstance(row.get("pos"), (list, tuple)) and len(row["pos"]) == 2
    }
    cells = []
    for x, y in sorted(visible_set):
        cell_row: dict[str, Any] = {"pos": [x, y], "visibility": "visible", "difficult": (x, y) in grease_cells}
        if (x, y) in cover_by_cell:
            cell_row["cover_bonus"] = cover_by_cell[(x, y)]
        if (x, y) in hazard_by_cell:
            cell_row["hazard"] = hazard_by_cell[(x, y)]
        cells.append(cell_row)

    # Map edges (doors / grates) and explicit walls strictly on visible cell sides
    dir_map = {(0, 1): "n", (0, -1): "s", (1, 0): "e", (-1, 0): "w"}
    edge_by_cell: dict[tuple[int, int], dict[str, Any]] = {}
    for edge in grid_data.get("edges") or ():
        if not isinstance(edge, dict) or edge.get("hidden"):
            continue
        for c in edge.get("cells") or ():
            edge_by_cell[(int(c[0]), int(c[1]))] = edge

    barriers: list[dict[str, Any]] = []
    seen_barriers: set[tuple[int, int, str]] = set()
    wall_pairs = {
        tuple(sorted(((int(a[0]), int(a[1])), (int(b[0]), int(b[1])))))
        for a, b in (grid_data.get("walls") or ())
    }
    for cx, cy in sorted(visible_set):
        for (dx, dy), side in dir_map.items():
            nb = (cx + dx, cy + dy)
            edge = edge_by_cell.get(nb) or edge_by_cell.get((cx, cy))
            if edge and nb in edge_by_cell:
                bkey = (cx, cy, side)
                if bkey in seen_barriers:
                    continue
                seen_barriers.add(bkey)
                ekind = edge.get("kind", "door")
                if ekind == "grate":
                    estate = "open"
                else:
                    obj_override = objects.get(edge.get("id", "")) or {}
                    locked = obj_override.get("locked", edge.get("locked", False))
                    closed = obj_override.get("closed", edge.get("closed", False))
                    estate = "locked" if locked else ("closed" if closed else "open")
                barriers.append({
                    "pos": [cx, cy],
                    "side": side,
                    "kind": ekind,
                    "state": estate,
                    "id": edge.get("id"),
                    "name": edge.get("name"),
                })
                continue
            pair = tuple(sorted(((cx, cy), nb)))
            if pair in wall_pairs or (nb not in tgrid.cells and nb not in edge_by_cell):
                bkey = (cx, cy, side)
                if bkey not in seen_barriers:
                    seen_barriers.add(bkey)
                    barriers.append({"pos": [cx, cy], "side": side, "kind": "wall", "state": "solid"})

    # Visible tokens only
    tokens: list[dict[str, Any]] = []
    for aid, actor in actors.items():
        if not isinstance(actor, dict) or not actor.get("pos"):
            continue
        if aid != "pc" and (actor.get("hp", 0) <= 0 or actor.get("dead")):
            continue
        if not kernel.actor_visible(state, tgrid, "pc", aid):
            continue
        conds = kernel.conditions_for(state, aid)
        tokens.append({
            "id": aid,
            "pos": [int(actor["pos"][0]), int(actor["pos"][1])],
            "kind": "pc" if aid == "pc" else ("hostile" if actor.get("faction") == "hostile" else "ally"),
            "label": str(actor.get("name") or aid),
            "hp": int(actor.get("hp", 0)),
            "max_hp": int(actor.get("max_hp", 0)),
            "prone": "prone" in conds,
        })
    for oid, obj in objects.items():
        if not isinstance(obj, dict) or obj.get("hidden") or obj.get("spent"):
            continue
        if obj.get("holder") != obj.get("zone") or not obj.get("pos"):
            continue
        opos = (int(obj["pos"][0]), int(obj["pos"][1]))
        if opos in visible_set:
            tokens.append({
                "id": oid,
                "pos": [opos[0], opos[1]],
                "kind": "object",
                "label": str(obj.get("name") or oid),
            })
    for tid, trap in (state.get("traps") or {}).items():
        if not isinstance(trap, dict) or not trap.get("discovered") or not trap.get("pos"):
            continue
        tpos = (int(trap["pos"][0]), int(trap["pos"][1]))
        if tpos in visible_set:
            tokens.append({
                "id": tid,
                "pos": [tpos[0], tpos[1]],
                "kind": "trap",
                "label": str(trap.get("name") or tid),
                "armed": bool(trap.get("armed", True)),
            })
    for sid, sdata in (state.get("summons") or {}).items():
        if not isinstance(sdata, dict) or sdata.get("owner") != "pc" or not sdata.get("pos"):
            continue
        spos = (int(sdata["pos"][0]), int(sdata["pos"][1]))
        if spos in visible_set:
            tokens.append({
                "id": sid,
                "pos": [spos[0], spos[1]],
                "kind": "summon",
                "label": str(sdata.get("name") or "法师之手"),
            })

    return {
        "cell_ft": int(grid_data.get("cell_ft", 5)),
        "cells": cells,
        "barriers": barriers,
        "tokens": tokens,
        "areas": areas,
    }


def _fallback_encounter_meta(state: dict[str, Any]) -> dict[str, Any]:
    """Compute M3 encounter lifecycle & feature projection defaults when kernel projection omits them."""
    enc = state.get("encounter")
    completed = [row for row in (state.get("completed_encounters") or ()) if isinstance(row, dict)]
    if isinstance(enc, dict):
        encounter_id = enc.get("encounter_id") or "enc_1_legacy"
        status = enc.get("status") or ("active" if state.get("mode") == "turn_based" else "paused")
        label = enc.get("label") or None
    elif completed:
        encounter_id = None
        status = "ended"
        label = completed[-1].get("label")
    else:
        encounter_id = None
        status = None
        label = None
    pc = (state.get("actors") or {}).get("pc") or {}
    features = []
    for fid, feat in (pc.get("features") or {}).items():
        if isinstance(feat, dict):
            features.append({
                "id": fid,
                "name": str(feat.get("name") or fid),
                "uses": int(feat.get("uses", 0)),
                "max_uses": int(feat.get("max_uses", feat.get("uses", 0))),
            })
    return {
        "encounter_id": encounter_id,
        "encounter_status": status,
        "encounter_label": label,
        "completed_encounters_count": len(completed),
        "objective": _derive_public_objective(state),
        "features": features,
        "tactical_map": _fallback_tactical_map(state),
    }


def _fallback_dnd_view(state: dict[str, Any]) -> dict[str, Any]:
    """Minimal safe projection used before dnd5e.projection lands in M2."""
    actors = state.get("actors", {})
    pc = actors.get("pc", {})
    slots = pc.get("slots", {})
    max_slots = pc.get("max_slots", slots)
    res = pc.get("resources", {})
    pending = state.get("pending")
    safe_pending = None
    if isinstance(pending, dict):
        safe_pending = {
            "pending_id": pending.get("pending_id", ""),
            "kind": pending.get("kind", "reaction"),
            "responder_id": pending.get("responder_id", "pc"),
            "prompt": pending.get("prompt", "请响应当前中断窗口。"),
            "options": [
                {
                    "option_id": opt.get("option_id", ""),
                    "label": opt.get("label", opt.get("option_id", "")),
                    "command_kind": opt.get("command_kind", "respond"),
                }
                for opt in pending.get("options", ())
            ],
        }
    enc = state.get("encounter") or {}
    order = enc.get("order") or []
    active_idx = enc.get("index", 0)
    scores = enc.get("scores") or {}
    init_entries = []
    for idx, aid in enumerate(order):
        actor = actors.get(aid, {})
        init_entries.append({
            "id": aid,
            "name": actor.get("name", aid),
            "faction": actor.get("faction", "neutral"),
            "initiative": scores.get(aid, 0),
            "active": idx == active_idx,
            "hp": actor.get("hp"),
            "max_hp": actor.get("max_hp"),
            "conditions": list(actor.get("conditions", ())),
        })
    summons = []
    for sid, sdata in (state.get("summons") or {}).items():
        if sdata.get("owner") != "pc":
            continue
        rem_sec = sdata.get("expires_at_sec")
        rem_rounds = max(0, (rem_sec - state.get("clock_sec", 0) + 5) // 6) if isinstance(rem_sec, int) else None
        holding = next(
            (obj.get("name") for obj in (state.get("objects") or {}).values() if obj.get("holder") == sid),
            None,
        )
        summons.append({
            "id": sid,
            "name": sdata.get("name", "法师之手"),
            "remaining_rounds": rem_rounds,
            "holding": holding,
        })
    conc_id = pc.get("concentration")
    conc_eff = (state.get("effects") or {}).get(conc_id) if conc_id else None
    return {
        "ruleset_id": state.get("ruleset_id", "srd-5.2.1"),
        "variant_id": state.get("variant_id", "pure"),
        "clock_sec": state.get("clock_sec", 0),
        "mode": state.get("mode", "exploration"),
        "round": enc.get("round") if state.get("mode") == "turn_based" else None,
        "actor": {
            "id": "pc",
            "name": pc.get("name", "冒险者"),
            "class_name": pc.get("class_name", ""),
            "level": pc.get("level", 1),
            "hp": pc.get("hp", 0),
            "max_hp": pc.get("max_hp", 0),
            "temp_hp": pc.get("temp_hp", 0),
            "ac": pc.get("ac", 10),
            "spell_save_dc": (pc.get("spellcasting") or {}).get("save_dc"),
            "spell_attack_bonus": (pc.get("spellcasting") or {}).get("attack_bonus"),
            "proficiency_bonus": pc.get("proficiency_bonus", 2),
            "abilities": pc.get("abilities"),
            "cantrips": list((pc.get("spellcasting") or {}).get("cantrips", ())),
            "prepared": list((pc.get("spellcasting") or {}).get("prepared", ())),
            "weapons": list(pc.get("weapons", ())),
        },
        "economy": {
            "action": bool(res.get("action", True)),
            "bonus_action": bool(res.get("bonus", True)),
            "reaction": bool(res.get("reaction", True)),
            "movement_remaining_ft": int(res.get("movement_ft", pc.get("speed_ft", 30))),
            "movement_max_ft": int(pc.get("speed_ft", 30)),
            "leveled_slot_used_this_turn": bool(res.get("slot_spell_used", False)),
        },
        "spell_slots": {
            str(lvl): {"current": int(slots.get(str(lvl), 0)), "max": int(max_slots.get(str(lvl), 0))}
            for lvl in max_slots
        },
        "concentration": (
            {"spell_id": conc_eff.get("spell_id", conc_id), "spell_name": conc_eff.get("name", conc_id)}
            if isinstance(conc_eff, dict) else None
        ),
        "conditions": [{"id": cid, "name": cid} for cid in pc.get("conditions", ())],
        "summons": summons,
        "initiative_order": init_entries,
        "pending": safe_pending,
        **_fallback_encounter_meta(state),
    }


def _sanitize_public_pending(pending: dict[str, Any] | None) -> dict[str, Any] | None:
    """Strip private continuation/rolls from non-detail trace pending snapshots."""
    if not isinstance(pending, dict) or pending.get("responder_id") != "pc":
        return None
    return {
        "pending_id": pending.get("pending_id"),
        "kind": pending.get("kind"),
        "responder_id": pending.get("responder_id"),
        "prompt": pending.get("prompt"),
        "options": [
            {key: opt.get(key) for key in ("option_id", "label", "command_kind")}
            for opt in (pending.get("options") or ())
            if isinstance(opt, dict)
        ],
    }


def _sanitize_public_trace(trace: dict[str, Any]) -> None:
    """Sanitize a copied trace. Roll cursors also count private saves."""
    trace["events"] = [event for event in trace.get("events", ()) if event.get("public") is True
                       and type(event.get("payload", {}).get("event_id")) is int and event["payload"]["event_id"] >= 0]
    for event in trace["events"]:
        for field in ("target_ac", "hp_after"):
            event["payload"].pop(field, None)
        for roll in event.get("rolls", ()):
            roll.pop("cursor_start", None)
            roll.pop("cursor_end", None)
    if "pending" in trace:
        trace["pending"] = _sanitize_public_pending(trace["pending"])


def _match_pending_option(state: dict[str, Any], action_id: str | None) -> tuple[str, str, str] | None:
    """Match raw option IDs exactly. Strict windows also require the current pending ID."""
    pending = state.get("pending")
    if not isinstance(pending, dict) or not isinstance(action_id, str) or not action_id:
        return None
    options = [opt for opt in (pending.get("options") or ()) if isinstance(opt, dict)]
    meta = state.get("meta") or {}
    strict_meta = meta.get("m26_rules") is True or meta.get("m27_rules") is True
    is_cleave = any(
        str(opt.get("command_kind", "")) == "cleave"
        or str(opt.get("option_id", "")) == "pass_cleave"
        or str(opt.get("option_id", "")).startswith(("cleave", "pass_cleave"))
        for opt in options
    )
    raw_pid = pending.get("pending_id")
    raw_resp = pending.get("responder_id")
    if (strict_meta or is_cleave) and (
        type(raw_pid) is not str or not raw_pid.strip() or raw_resp != "pc"
    ):
        return None
    pid = raw_pid if type(raw_pid) is str else str(raw_pid or "")
    lighting_enabled = bool(((state.get("grid") or {}).get("lighting") or {}).get("enabled"))
    strict_window = strict_meta or is_cleave or bool(state.get("companion_id")) or lighting_enabled or any(
        str(opt.get("command_kind", "")) in (
            "use_ready", "divine_smite", "hellish_rebuke", "deflect_attacks", "deflect_redirect",
            "cutting_words", "cutting_words_attack", "cutting_words_damage", "alert_initiative_swap",
            "stunning_strike", "uncanny_dodge", "counterspell", "cunning_strike", "cleave",
        )
        or str(opt.get("option_id", "")) in (
            "pass_ready", "pass_rebuke", "pass_deflect", "pass_redirect",
            "pass_cutting_words_attack", "pass_cutting_words_damage",
            "swap_initiative", "keep_initiative",
            "stunning_strike", "pass_stunning_strike",
            "uncanny_dodge", "pass_uncanny_dodge",
            "counterspell", "pass_counterspell", "pass_cleave",
        )
        or str(opt.get("option_id", "")).startswith((
            "hellish_rebuke", "deflect_attacks", "deflect_redirect",
            "cutting_words", "pass_cutting_words", "swap_initiative", "keep_initiative",
            "stunning_strike", "pass_stunning_strike", "uncanny_dodge", "pass_uncanny_dodge",
            "counterspell", "pass_counterspell", "cunning_strike", "cleave", "pass_cleave",
        ))
        for opt in options
    )
    for opt in options:
        raw_oid = opt.get("option_id")
        if strict_meta or is_cleave:
            if type(raw_oid) is not str or not raw_oid.strip():
                continue
            oid = raw_oid
        else:
            oid = str(raw_oid or "")
        if action_id == f"dnd5e_pending:{pid}:{oid}":
            return pid, oid, str(opt.get("label") or oid)
        if not strict_window and action_id == oid:
            return pid, oid, str(opt.get("label") or oid)
    return None


class Dnd5eEngine:
    """Persistent session engine for engine='dnd5e' stories."""

    def __init__(self, story_dir: str, *, conversation_id: str, llm: LLMClient | None = None,
                 action_secret: bytes | str = b"dnd5e", class_id: str | None = None,
                 companion_id: str | None = None):
        self.story_dir = Path(story_dir).resolve()
        self.session_id = conversation_id
        self.class_id = class_id.strip() if isinstance(class_id, str) and class_id.strip() else None
        self.companion_id = companion_id.strip() if isinstance(companion_id, str) and companion_id.strip() else None
        self.session_dir = self.story_dir / conversation_id
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.snapshot_path = self.session_dir / "adventure.json"
        self._rng_seed_path = self.session_dir / ".rng-seed"
        self._lock = threading.Lock()
        self.seed_data = json.loads((self.story_dir / "story_seed.json").read_text(encoding="utf-8"))
        self.world_meta = self.seed_data.get("world_meta") or {}
        self.dnd_seed = self.seed_data.get("dnd5e") or self.seed_data
        self.rules = kernel.DEFAULT_RULES
        self.registry = dnd_registry(llm)

        self.turn_counter = 0
        self.state: dict[str, Any] = {}
        self.entries: list[dict[str, Any]] = []
        self.turn_records: dict[str, dict[str, Any]] = {}
        self.request_cache: dict[str, dict[str, Any]] = {}
        self._load_or_init()

    def _server_rng(self) -> SeededRng:
        if not self._rng_seed_path.exists():
            seed_hex = secrets.token_hex(16)
            fd = os.open(self._rng_seed_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(seed_hex)
        seed_hex = self._rng_seed_path.read_text(encoding="utf-8").strip()
        return SeededRng(hashlib.sha256(seed_hex.encode()).digest())

    def _sync_static_map_walls(self) -> None:
        """Backfill static wall edges added to the story seed into older saves."""
        seed_walls = (self.dnd_seed.get("grid") or {}).get("walls") or []
        if not seed_walls:
            return
        grid = self.state.setdefault("grid", {})
        existing = list(grid.get("walls") or [])
        seen = {
            tuple(sorted(((int(a[0]), int(a[1])), (int(b[0]), int(b[1])))))
            for a, b in existing
        }
        changed = False
        for a, b in seed_walls:
            key = tuple(sorted(((int(a[0]), int(a[1])), (int(b[0]), int(b[1])))))
            if key not in seen:
                existing.append([[int(a[0]), int(a[1])], [int(b[0]), int(b[1])]])
                seen.add(key)
                changed = True
        if changed:
            grid["walls"] = existing

    _LEGACY_VICTORY_TEXT = {
        "vault_relic_secured": "祭坛骸骨守卫轰然散作满地枯骨，你从尘封石坛上取走封印羊皮纸，暴雨夜的遗迹地窖之行圆满收官。",
        "belfry_relic_secured": "腐朽敲钟人终于彻底散落进冷水里，你从断裂钟架下取走裂纹青铜镇钟铃，沉水钟楼中的亡灵余响随之平息。",
    }
    _LEGACY_ZONE_SCENES = {
        "guard_alcove": "倾倒的木箱边摆着一张矮桌，桌上放着一枚铜钥匙和一只玻璃灯油瓶。",
        "bell_vestry": "干燥的石砖小屋内灯火微弱，木案上放着一枚值房黄铜钥匙与一只值房灯油壶。",
    }

    def _sync_seed_metadata(self) -> None:
        """Backfill static walls & M3/M6/M7/M8/M9 seed metadata safely."""
        # The first legacy load supplies encounters/victory below. Preserve the
        # original eligibility across saves, outside the authoritative state.
        if not self.state.get("encounters") or not self.state.get("victory"):
            self._legacy_adventure = True
        self._sync_static_map_walls()
        seed_edges = {
            edge.get("id"): edge
            for edge in (self.dnd_seed.get("grid") or {}).get("edges", ())
            if isinstance(edge, dict) and edge.get("id")
        }
        for edge in (self.state.get("grid") or {}).get("edges", ()):
            if isinstance(edge, dict) and edge.get("id") in seed_edges:
                seed_edge = seed_edges[edge["id"]]
                if "lockpick_dc" in seed_edge and "lockpick_dc" not in edge:
                    edge["lockpick_dc"] = seed_edge["lockpick_dc"]
                if "aliases" in seed_edge and "aliases" not in edge:
                    edge["aliases"] = deepcopy(seed_edge["aliases"])
        seed_meta = self.dnd_seed.get("meta") or {}
        if "objective_spec" in seed_meta and "objective_spec" not in (self.state.get("meta") or {}):
            if self.state.get("meta") is None:
                self.state["meta"] = {}
            self.state["meta"]["objective_spec"] = deepcopy(seed_meta["objective_spec"])
        if self.dnd_seed.get("encounters") and not self.state.get("encounters"):
            self.state["encounters"] = deepcopy(self.dnd_seed["encounters"])
        if self.dnd_seed.get("victory") and not self.state.get("victory"):
            self.state["victory"] = deepcopy(self.dnd_seed["victory"])
        seed_objects = self.dnd_seed.get("objects") or {}
        seed_victory = self.dnd_seed.get("victory") or {}
        relic_id = seed_victory.get("relic_object_id") or "sealed_scroll"
        door_id = (seed_meta.get("objective_spec") or {}).get("door_id") or "vault_door"
        has_door = any(
            isinstance(edge, dict) and edge.get("id") == door_id
            for edge in (self.state.get("grid") or {}).get("edges", ())
        )
        if relic_id in seed_objects and relic_id not in (self.state.get("objects") or {}) and has_door:
            self.state.setdefault("objects", {})[relic_id] = deepcopy(seed_objects[relic_id])
        seed_pc_features = ((self.dnd_seed.get("actors") or {}).get("pc") or {}).get("features")
        pc = (self.state.get("actors") or {}).get("pc")
        if (
            isinstance(pc, dict)
            and pc.get("class_id", "wizard") == "wizard"
            and isinstance(seed_pc_features, dict)
            and not pc.get("features")
        ):
            pc["features"] = deepcopy(seed_pc_features)

        # M7->M8/M9/M10 safe idempotent backfill for unfinished official saves (preserves M2 legacy migration).
        if self._legacy_adventure or not has_door or self.state.get("ending"):
            return
        victory = self.state.get("victory")
        victory_id = victory.get("id") if isinstance(victory, dict) else None
        if not (victory_id and victory_id == seed_victory.get("id")):
            return
        legacy_copy = self._LEGACY_VICTORY_TEXT.get(victory_id)
        if legacy_copy and victory.get("text") == legacy_copy and seed_victory.get("text"):
            victory["text"] = seed_victory["text"]
        if "healing_potion" in seed_objects and "healing_potion" not in (self.state.get("objects") or {}):
            self.state.setdefault("objects", {})["healing_potion"] = deepcopy(seed_objects["healing_potion"])
        # M22-M27 zero-regression invariant: NEVER backfill meta.m22_rules..meta.m27_rules,
        # milestone_encounter_id, level5_door_id, first_dawn_sec, dawn_interval_sec,
        # alignment/ancestry/base_shield, died_at_sec, revivify_diamond, mastered_weapon_ids,
        # starting glaive/quarterstaff, or M22-M27 magic loot (greater_healing_potion /
        # cloak_of_protection / stone_of_good_luck / mace_plus_1 / shield_plus_1 / ring_of_protection /
        # wand_of_magic_missiles / longsword_plus_1 / longbow_plus_1) onto existing saves.
        seed_traps = self.dnd_seed.get("traps") or {}
        if seed_traps:
            existing_traps = self.state.setdefault("traps", {})
            for tid, tdata in seed_traps.items():
                if tid not in existing_traps:
                    existing_traps[tid] = deepcopy(tdata)
        zones = self.state.get("zones") or {}
        seed_zones = self.dnd_seed.get("zones") or {}
        for zid, old_scene in self._LEGACY_ZONE_SCENES.items():
            if (
                isinstance(zones.get(zid), dict)
                and zones[zid].get("scene") == old_scene
                and isinstance(seed_zones.get(zid), dict)
                and seed_zones[zid].get("scene")
            ):
                if zid == "bell_vestry" and "wand_of_magic_missiles" not in (self.state.get("objects") or {}):
                    zones[zid]["scene"] = "干燥的石砖小屋内灯火微弱，木案上放着一枚值房黄铜钥匙、一只值房灯油壶与一瓶治疗药水。"
                elif zid == "guard_alcove" and "longsword_plus_1" not in (self.state.get("objects") or {}):
                    zones[zid]["scene"] = "倾倒的木箱边摆着一张矮桌，桌上放着一枚铜钥匙、一只玻璃灯油瓶与一瓶治疗药水。"
                else:
                    zones[zid]["scene"] = seed_zones[zid]["scene"]
        if isinstance(pc, dict):
            class_id = pc.get("class_id")
            class_name = pc.get("class_name")
            if class_id == "wizard" or (not class_id and class_name == "法师"):
                seed_prepared = (
                    ((self.dnd_seed.get("actors") or {}).get("pc") or {}).get("spellcasting", {}).get("prepared", ())
                )
                for sid_spell in ("scorching_ray", "web", "fog_cloud", "longstrider"):
                    if sid_spell in seed_prepared and sid_spell not in (pc.get("spells") or ()):
                        pc.setdefault("spells", []).append(sid_spell)
            elif class_id == "cleric" or class_name == "牧师":
                seed_prepared = (
                    (((self.dnd_seed.get("character_presets") or {}).get("cleric") or {}).get("actor") or {})
                    .get("spellcasting", {})
                    .get("prepared", ())
                )
                for sid_spell in ("spiritual_weapon", "shield_of_faith", "lesser_restoration"):
                    if sid_spell in seed_prepared and sid_spell not in (pc.get("spells") or ()):
                        pc.setdefault("spells", []).append(sid_spell)
            elif class_id == "rogue" or class_name == "游荡者":
                seed_traits = (
                    (((self.dnd_seed.get("character_presets") or {}).get("rogue") or {}).get("actor") or {})
                    .get("traits", ())
                )
                if "steady_aim" in seed_traits and "steady_aim" not in (pc.get("traits") or ()):
                    pc.setdefault("traits", []).append("steady_aim")

    def _effective_seed_and_opening(self) -> tuple[dict[str, Any], str | None]:
        seed = self.dnd_seed
        opening = (self.world_meta.get("opening") or {}).get("scene_text")
        presets = self.dnd_seed.get("character_presets")
        if self.class_id and isinstance(presets, dict):
            preset = presets.get(self.class_id)
            if isinstance(preset, dict):
                if isinstance(preset.get("actor"), dict) or isinstance(preset.get("starting_objects"), dict):
                    seed = deepcopy(self.dnd_seed)
                    if isinstance(preset.get("actor"), dict):
                        seed.setdefault("actors", {})["pc"] = deepcopy(preset["actor"])
                    if isinstance(preset.get("starting_objects"), dict):
                        seed.setdefault("objects", {}).update(deepcopy(preset["starting_objects"]))
                if isinstance(preset.get("opening_scene"), str) and preset["opening_scene"].strip():
                    opening = preset["opening_scene"]
        companions = self.dnd_seed.get("companion_presets")
        if self.companion_id and isinstance(companions, dict):
            comp = companions.get(self.companion_id)
            if isinstance(comp, dict) and isinstance(comp.get("actor"), dict):
                if seed is self.dnd_seed:
                    seed = deepcopy(self.dnd_seed)
                ally_actor = deepcopy(comp["actor"])
                pc_zone = ((seed.get("actors") or {}).get("pc") or {}).get("zone") or ally_actor.get("zone")
                ally_actor["id"] = "ally"
                ally_actor["faction"] = "party"
                if pc_zone:
                    ally_actor["zone"] = pc_zone
                ally_actor["pos"] = list(ally_actor.get("pos") or [1, 4])
                seed.setdefault("actors", {})["ally"] = ally_actor
                if isinstance(comp.get("starting_objects"), dict):
                    seed.setdefault("objects", {}).update(deepcopy(comp["starting_objects"]))
                for enc in (seed.get("encounters") or {}).values():
                    if isinstance(enc, dict) and isinstance(enc.get("roster"), list) and "ally" not in enc["roster"]:
                        idx = enc["roster"].index("pc") + 1 if "pc" in enc["roster"] else 0
                        enc["roster"].insert(idx, "ally")
                seed["companion_id"] = self.companion_id
                duo_overrides = (seed.get("meta") or {}).get("duo_overrides")
                if isinstance(duo_overrides, dict):
                    replace_actors = duo_overrides.get("replace_actors")
                    if isinstance(replace_actors, dict):
                        actors_map = seed.setdefault("actors", {})
                        for old_aid, new_actor in replace_actors.items():
                            if not isinstance(new_actor, dict) or not new_actor.get("id"):
                                continue
                            new_aid = str(new_actor["id"])
                            actors_map.pop(old_aid, None)
                            actors_map[new_aid] = deepcopy(new_actor)
                            for enc in (seed.get("encounters") or {}).values():
                                if isinstance(enc, dict) and isinstance(enc.get("roster"), list):
                                    enc["roster"] = [new_aid if x == old_aid else x for x in enc["roster"]]
                    sanctum_extras = duo_overrides.get("sanctum_extra_actors")
                    obj_spec = (seed.get("meta") or {}).get("objective_spec")
                    second_enc_id = obj_spec.get("second_encounter_id") if isinstance(obj_spec, dict) else None
                    if isinstance(sanctum_extras, dict) and second_enc_id:
                        second_enc = (seed.get("encounters") or {}).get(second_enc_id)
                        if isinstance(second_enc, dict):
                            spawns = second_enc.setdefault("spawn_actors", {})
                            roster = second_enc.setdefault("roster", [])
                            for extra_aid, extra_actor in sanctum_extras.items():
                                if isinstance(extra_actor, dict):
                                    spawns[extra_aid] = deepcopy(extra_actor)
                                    if extra_aid not in roster:
                                        roster.append(extra_aid)
                    extra_guards = duo_overrides.get("extra_guardian_ids")
                    if isinstance(obj_spec, dict) and isinstance(extra_guards, list):
                        guards = list(obj_spec.get("guardian_ids") or [])
                        for gid in extra_guards:
                            if gid not in guards:
                                guards.append(gid)
                        obj_spec["guardian_ids"] = guards
                    duo_label = duo_overrides.get("duo_defeat_guardian_label")
                    if isinstance(obj_spec, dict) and isinstance(duo_label, str) and duo_label.strip():
                        stages = obj_spec.setdefault("stages", {})
                        if isinstance(stages.get("defeat_guardian"), dict):
                            stages["defeat_guardian"]["label"] = duo_label.strip()
                if isinstance(opening, str) and opening.strip():
                    role_txt = comp.get("role_label") or ally_actor.get("class_name") or "战友"
                    opening = (
                        f"{opening}\n\n同行战友「{ally_actor['name']}」（{role_txt}）正守在你身侧，随时准备与你并肩作战。"
                    )
        if isinstance((seed.get("meta") or {}).get("duo_overrides"), dict):
            if seed is self.dnd_seed:
                seed = deepcopy(self.dnd_seed)
            seed["meta"].pop("duo_overrides", None)
        return seed, opening

    def _load_or_init(self) -> None:
        self._legacy_adventure = False
        if self.snapshot_path.exists():
            saved = json.loads(self.snapshot_path.read_text(encoding="utf-8"))
            self.turn_counter = int(saved.get("turn", 0))
            self._legacy_adventure = saved.get("legacy_adventure") is True
            self.state = saved["state"]
            self._sync_seed_metadata()
            self.entries = list(saved.get("entries", []))
            self.turn_records = dict(saved.get("turn_records", {}))
            self.request_cache = dict(saved.get("request_cache", {}))
            return
        effective_seed, opening = self._effective_seed_and_opening()
        self.state = kernel.from_seed(effective_seed, self.rules)
        if self.companion_id and "companion_id" not in self.state:
            self.state["companion_id"] = self.companion_id
        self._sync_seed_metadata()
        if not opening:
            zone_id = (self.state.get("actors", {}).get("pc") or {}).get("zone", "")
            opening = (self.state.get("zones", {}).get(zone_id) or {}).get("scene", "冒险开始。")
        self.entries = [_entry("dm", "DM", narrator.clean(opening))]
        self._save()

    def _save(self) -> None:
        payload = {
            "version": 1,
            "engine": "dnd5e",
            "turn": self.turn_counter,
            "state": self.state,
            "entries": self.entries,
            "turn_records": self.turn_records,
            "request_cache": self.request_cache,
        }
        if self._legacy_adventure:
            payload["legacy_adventure"] = True
        tmp = self.session_dir / ".adventure.json.tmp"
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.snapshot_path)

    def _project_dnd_view(self) -> dict[str, Any]:
        if _projection is not None and hasattr(_projection, "project_view"):
            view = _projection.project_view(self.state, player_id="pc", rules=self.rules)
            required_keys = (
                "encounter_id",
                "encounter_status",
                "encounter_label",
                "completed_encounters_count",
                "objective",
                "features",
                "tactical_map",
            )
            if any(key not in view for key in required_keys):
                fallback = _fallback_encounter_meta(self.state)
                for key, value in fallback.items():
                    view.setdefault(key, value)
            return view
        return _fallback_dnd_view(self.state)

    def get_world_view(self) -> dict[str, Any]:
        dnd_view = self._project_dnd_view()
        pc = self.state.get("actors", {}).get("pc", {})
        zone_id = pc.get("zone", "")
        zones = self.state.get("zones", {})
        zone_name = (zones.get(zone_id) or {}).get("name", zone_id)
        # Sharing a zone does not imply line of sight through fog or walls.
        visible_npc_ids = {
            token["id"] for token in dnd_view["tactical_map"]["tokens"]
            if token["kind"] in ("hostile", "ally")
        }
        npcs = [
            {
                "id": aid,
                "name": actor.get("name", aid),
                "role": (
                    "敌对"
                    if actor.get("faction") == "hostile" or actor.get("team") == "hostile"
                    else ("战友" if aid == "ally" or actor.get("team") == "party" or actor.get("faction") == "party" else "同场")
                ),
                "status": (
                    ("濒死（稳定）" if actor.get("stable") else f"濒死（0/{actor.get('max_hp', 0)}）")
                    if actor.get("hp", 0) <= 0
                    else (
                        f"HP {actor.get('hp', 0)}/{actor.get('max_hp', 0)}（上限-{int(actor.get('max_hp_reduction') or 0)}）"
                        if int(actor.get("max_hp_reduction") or 0) > 0
                        else f"HP {actor.get('hp', 0)}/{actor.get('max_hp', 0)}"
                    )
                ),
            }
            for aid, actor in self.state.get("actors", {}).items()
            if aid in visible_npc_ids and actor.get("zone") == zone_id
            and not actor.get("dead")
            and (actor.get("hp", 1) > 0 or aid == "ally" or actor.get("team") == "party")
        ]
        def _item_state(oid: str, obj: dict[str, Any]) -> str:
            if obj.get("requires_attunement"):
                if obj.get("attuned_to") == "pc":
                    if obj.get("wearable") and obj.get("worn_by") == "pc":
                        return "已同调·穿戴"
                    return "已同调"
                return "需同调"
            if obj.get("magical") and obj.get("weapon_id") and obj.get("attack_bonus_mod"):
                return f"魔法 +{obj['attack_bonus_mod']}"
            if obj.get("magical") and obj.get("shield"):
                return "已装备·AC+3" if obj.get("worn_by") == "pc" else "魔法盾牌·未装备"
            if kernel.wand_instance(self.state, "pc", oid) is not None:
                return f"充能 {obj['charges']}/{obj['max_charges']}"
            if obj.get("equipment_id") == "revivify_diamond":
                return "300gp 耗材"
            return f"{obj['weight_lb']} lb" if obj.get("weight_lb") else ""

        inventory = [
            {"id": oid, "name": obj.get("name", oid), "state": _item_state(oid, obj)}
            for oid, obj in (self.state.get("objects") or {}).items()
            if obj.get("holder") == "pc" and not obj.get("spent")
        ]
        # Project routes around visible occupants only. Hidden blockers are resolved on movement.
        # Friendly allies can be passed through (SRD p.14), though not ended on.
        lighting_enabled = bool(((self.state.get("grid") or {}).get("lighting") or {}).get("enabled"))
        connections = []
        pc_pos = pc.get("pos")
        if lighting_enabled and _projection is not None and hasattr(_projection, "public_connections"):
            connections = _projection.public_connections(self.state, player_id="pc", rules=self.rules)
        elif pc_pos is not None:
            from .grid import TacticalGrid
            tgrid = TacticalGrid(self.state.get("grid") or {}, objects=self.state.get("objects") or {})
            if lighting_enabled:
                visible_walkable = {
                    (int(cell["pos"][0]), int(cell["pos"][1]))
                    for cell in (dnd_view.get("tactical_map") or {}).get("cells", ())
                    if cell.get("visibility") == "visible" and not cell.get("obscured")
                }
                visible_walkable.add((int(pc_pos[0]), int(pc_pos[1])))
                tgrid.cells = tgrid.cells & visible_walkable
            pass_occupied = {
                tuple(row["pos"])
                for aid, row in self.state.get("actors", {}).items()
                if aid in visible_npc_ids and row.get("pos") and row.get("hp", 1) > 0 and not row.get("dead")
                and aid != "ally" and row.get("team") != "party" and row.get("faction") != "party"
            }
            end_occupied = {
                tuple(row["pos"])
                for aid, row in self.state.get("actors", {}).items()
                if aid in visible_npc_ids and row.get("pos") and not row.get("dead")
                and (row.get("hp", 1) > 0 or aid == "ally" or row.get("team") == "party")
            }
            for zid, z in zones.items():
                if zid == zone_id:
                    continue
                bounds = z.get("bounds")
                if not bounds or len(bounds) != 2:
                    continue
                (x0, y0), (x1, y1) = bounds
                if any(
                    x0 <= c[0] <= x1 and y0 <= c[1] <= y1 and c not in end_occupied
                    and tgrid.path(pc_pos, c, occupied=pass_occupied) is not None
                    for c in sorted(tgrid.cells)
                ):
                    connections.append({"id": zid, "name": z.get("name", zid)})
        clock_sec = int(self.state.get("clock_sec", 0))
        mins, secs = divmod(clock_sec, 60)
        return {
            "title": self.world_meta.get("title") or (self.dnd_seed.get("meta") or {}).get("title", "D&D 5e"),
            "mode": "dnd5e",
            "phase": "回合制" if self.state.get("mode") == "turn_based" else "探索",
            "day": 1,
            "minute": mins,
            "time": f"{mins:02d}:{secs:02d}",
            "weather": "",
            "location": {
                "id": zone_id,
                "name": zone_name,
                "connections": connections,
            },
            "npcs": npcs,
            "inventory": inventory,
            "clues": [],
            "ending": self.state.get("ending"),
            "finished": bool(self.state.get("ending")),
            "dnd5e": dnd_view,
        }

    def session_payload(self) -> dict[str, Any]:
        pc = self.state.get("actors", {}).get("pc", {})
        return {
            "initialized": True,
            "session_id": self.session_id,
            "turn_counter": self.turn_counter,
            "player_name": pc.get("name", "冒险者"),
            "world_view": self.get_world_view(),
            "entries": list(self.entries),
        }

    def play_opening_scene(self) -> str:
        if self.entries and self.entries[0].get("kind") == "dm":
            return str(self.entries[0].get("text") or "")
        return ""

    def history_traces(self, *, include_details: bool = False) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for key in sorted(self.turn_records, key=lambda item: int(item) if str(item).isdigit() else 0):
            record = self.turn_records.get(key)
            if not isinstance(record, dict) or not isinstance(record.get("trace"), dict):
                continue
            trace = deepcopy(record["trace"])
            if not include_details:
                _sanitize_public_trace(trace)
            out.append(trace)
        return out

    def get_turn_trace(self, turn: int) -> dict[str, Any] | None:
        record = self.turn_records.get(str(turn))
        return deepcopy(record.get("trace")) if isinstance(record, dict) else None

    def replay_turn(
        self,
        turn: int,
        *,
        player_text: str | None = None,
        runtime=None,
        include_details: bool = False,
    ) -> dict[str, Any]:
        record = self.turn_records.get(str(turn))
        if not record:
            raise ValueError("未找到对应回合记录。")
        trace = deepcopy(record.get("trace") or {})
        if not include_details:
            _sanitize_public_trace(trace)
        return {"turn": turn, "dry_run": True, "trace": trace}

    def _combat_changes(self, resolution: Resolution) -> list[dict[str, str]]:
        outcomes = {"died": "阵亡", "downed": "倒下"}
        events = [ev for ev in narrator.public_events(resolution) if ev.kind in outcomes]
        if not events:
            return []
        # A public event alone does not authorize naming someone behind fog or a wall.
        facts = narrator.public_facts(resolution, self.rules)
        visible = {actor["id"]: actor["name"] for actor in facts.get("visible_actors", ())}
        changes = []
        for event in events:
            actor_id = event.actor_id or event.target_id
            if name := visible.get(actor_id):
                changes.append({"kind": "combat", "op": "update", "label": name + outcomes[event.kind],
                                "target_id": actor_id, "target_name": name})
        return changes

    def _rolls_from_events(self, events) -> list[dict[str, Any]]:
        if _projection is not None and hasattr(_projection, "project_rolls"):
            events = tuple(e for e in events if e.public is True and type(e.payload.get("event_id")) is int
                           and e.payload["event_id"] >= 0)
            return _projection.project_rolls(events, player_id="pc")
        out = []
        for ev in events:
            if not getattr(ev, "public", True):
                continue
            for roll in getattr(ev, "rolls", ()):
                out.append(roll.to_dict())
        return out

    def process_turn(
        self,
        player_text: str | None = None,
        *,
        expected_turn: int | None = None,
        request_id: str | None = None,
        action_id: str | None = None,
        runtime=None,
        include_details: bool = False,
    ) -> dict[str, Any]:
        with self._lock:
            if request_id and request_id in self.request_cache:
                cached = deepcopy(self.request_cache[request_id])
                cached.pop("trace", None)
                cached["world_view"] = self.get_world_view()
                cached["turn_counter"] = self.turn_counter
                if include_details:
                    cached["trace"] = self.get_turn_trace(int(cached.get("cached_turn", self.turn_counter)))
                cached.pop("cached_turn", None)
                return cached
            if expected_turn is not None and expected_turn != self.turn_counter:
                raise TurnConflict("当前存档已经推进到新回合，请刷新后重试。")

            rng = self._server_rng()
            previous = self.state
            registry = runtime.registry(self.registry) if hasattr(runtime, "registry") else runtime or self.registry
            reg = narrator.TurnModels(registry, self.entries)
            req_id = request_id or secrets.token_hex(12)
            state_version = int(self.state.get("state_version", self.turn_counter))
            display_text = (player_text or action_id or "").strip()

            resolution: Resolution
            look_text: str | None = None
            matched_pending = _match_pending_option(self.state, action_id)
            if matched_pending is not None:
                pid, oid, opt_label = matched_pending
                if not player_text:
                    display_text = opt_label
                cmd = Command("respond", "pc", {"pending_id": pid, "option_id": oid},
                              request_id=req_id, state_version=state_version)
                resolution = kernel.resolve(self.state, cmd, self.rules, rng)
            elif action_id is not None and self.state.get("pending"):
                # An unmatched option must not re-enter the parser as normalized display text.
                resolution = Resolution("rejected", self.state, (), None, "pending_decision")
            elif action_id == "dnd5e_end_turn":
                if not player_text:
                    display_text = "结束本回合"
                cmd = Command("end_turn", "pc", {}, request_id=req_id, state_version=state_version)
                resolution = kernel.resolve(self.state, cmd, self.rules, rng)
            elif (
                not action_id
                and _turn_runner is not None
                and hasattr(_turn_runner, "describe_surroundings")
                and (look_text := _turn_runner.describe_surroundings(self.state, display_text, self.rules))
            ):
                resolution = Resolution("rejected", self.state, (), None, "read_only_look")
            elif _turn_runner is not None and hasattr(_turn_runner, "run_turn"):
                resolution = _turn_runner.run_turn(
                    self.state,
                    display_text,
                    req_id,
                    registry=reg,
                    rng=rng,
                    rules=self.rules,
                    state_version=state_version,
                )
                if (
                    resolution.status == "rejected"
                    and resolution.reason == "action_recharging"
                    and self.state.get("mode") == "exploration"
                    and not self.state.get("encounter")
                    and not self.state.get("pending")
                    and not (isinstance(resolution.trace, dict) and resolution.trace.get("no_auto_wait"))
                ):
                    wait_cmd = Command(
                        "wait",
                        "pc",
                        {"seconds": 6},
                        request_id=f"{req_id}:tick6",
                        state_version=state_version,
                    )
                    wait_res = kernel.resolve(self.state, wait_cmd, self.rules, rng)
                    if wait_res.status == "committed":
                        retry_res = _turn_runner.run_turn(
                            wait_res.state,
                            display_text,
                            req_id,
                            registry=reg,
                            rng=rng,
                            rules=self.rules,
                            state_version=int(wait_res.state.get("state_version", state_version + 1)),
                        )
                        if retry_res.status != "rejected":
                            resolution = Resolution(
                                retry_res.status,
                                retry_res.state,
                                wait_res.events + retry_res.events,
                                retry_res.pending,
                                retry_res.reason,
                                {**retry_res.trace, "auto_wait_sec": 6},
                            )
            else:
                resolution = Resolution("rejected", self.state, (), None, "D&D 5e 语义编排模块尚未接入。")

            if look_text is not None:
                dm_text = look_text
            elif _turn_runner is not None and hasattr(_turn_runner, "narrate"):
                sig = inspect.signature(_turn_runner.narrate)
                narr_kwargs: dict[str, Any] = {}
                if "structured" in sig.parameters:
                    narr_kwargs["structured"] = True
                if "registry" in sig.parameters:
                    narr_kwargs["registry"] = reg
                if "rules" in sig.parameters:
                    dm_text = _turn_runner.narrate(resolution, self.rules, **narr_kwargs)
                else:
                    dm_text = _turn_runner.narrate(resolution, **narr_kwargs)
            else:
                facts = [ev.summary for ev in resolution.events if ev.public and ev.summary]
                dm_text = " ".join(facts) if facts else (resolution.reason or "眼前暂无新的变化。")

            rolls = self._rolls_from_events(resolution.events)
            unexecuted_clause = _extract_unexecuted_clause(resolution.trace)
            pc_name = (self.state.get("actors", {}).get("pc") or {}).get("name", "冒险者")
            turn_entries = [
                _entry("player", pc_name, display_text, request_id=req_id),
                _entry("dm", "DM", dm_text, rolls=rolls, unexecuted_clause=unexecuted_clause),
            ]
            if card := resolution.trace.get("soft_ruling"):
                turn_entries[-1]["soft_ruling"] = card
            elif resolution.status == "committed":
                old = previous["actors"]["pc"].get("concentration")
                effect = previous["effects"].get(old, {})
                if effect.get("kind") == "narrative_suggestion" and old not in resolution.state["effects"]:
                    turn_entries[-1]["soft_ruling"] = {
                        "action_kind": "spell", "spell_name": "暗示术", "spell_level": 2, "ruling": "concentration_broken",
                        "player_intent": narrator.clean(display_text), "cost_summary": "未额外消耗法术位",
                        "narrative_result": "维系暗示的细线断了，那句话不再牵引对方的心思。",
                        "state_cleanup_note": "专注结束，暗示随之消散。",
                    }
            voice = companion_voice.speak(previous, resolution, self.rules, reg, self.entries)
            if voice:
                turn_entries.append({**voice, "timestamp": time.time()})
            if registry is not self.registry and hasattr(runtime, "registry"):
                registry.close()
            narrator.LOG.info("dnd turn models=%s", reg.summary())
            if resolution.status != "rejected":
                self.state = resolution.state
                self.turn_counter += 1
            self.entries.extend(turn_entries)
            trace = {
                "turn": self.turn_counter,
                "request_id": req_id,
                "status": resolution.status,
                "reason": resolution.reason,
                "events": [ev.to_dict() for ev in resolution.events],
                "pending": resolution.pending.to_dict() if resolution.pending else None,
                "ruleset_id": self.state.get("ruleset_id", "srd-5.2.1"),
                "compendium_source": compendium.SOURCE.get("version") if hasattr(compendium, "SOURCE") else "srd-5.2.1",
                **resolution.trace,
            }
            if resolution.status != "rejected":
                self.turn_records[str(self.turn_counter)] = {"trace": trace}

            public_result = {
                "session_id": self.session_id,
                "turn_counter": self.turn_counter,
                "player_name": pc_name,
                "narration": dm_text,
                "turn_entries": turn_entries,
                "world_view": self.get_world_view(),
                "changes": self._combat_changes(resolution),
            }
            if unexecuted_clause:
                public_result["unexecuted_clause"] = unexecuted_clause
            if request_id:
                self.request_cache[request_id] = {**deepcopy(public_result), "cached_turn": self.turn_counter}
            result = deepcopy(public_result)
            if include_details:
                result["trace"] = trace
            self._save()
            return result

    def stream_turn(self, player_text: str | None = None, **kwargs: Any) -> Iterator[dict[str, Any]]:
        result = self.process_turn(player_text, **kwargs)
        yield {"type": "narration", "text": result["narration"]}
        for entry in result["turn_entries"]:
            if entry["kind"] == "npc":
                yield {"type": "npc", **entry}
        yield {"type": "complete", **result}
