"""An adventure turn is published only after all of its text and facts are durable."""
from __future__ import annotations

import ast
import json
import logging
import os
import re
import tempfile
import time
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from itertools import groupby
from pathlib import Path
from typing import Iterator, Optional
from uuid import uuid4

from action_options import ActionOptions
from agent_conf import AgentLLMRegistry
from agents import DMAgent
from dm_adjudication import adjudicate, interface_question, is_gibberish, missing_equipment, needs_rule_adjudication
from dialogue_platform import DialoguePlatform, NPCStageDirection, private_audience
from llm_client import AdventureError
from narrator import Narrator
from open_world import OpenWorld
from orientation import orientation_text, player_orientation, scene_stalled
from world_state import WorldState
from scenario_world import ScenarioWorld
from turn_trace import player_changes, visible_trace, world_diff
import adventure_combat
import receipt_signature
import note_relay
import exhibit_review
import companion_offer
import pickup_receipt
import vehicle_encounter
import evidence_journey
import desk_visit
import social_probe
import open_trpg
from intent import convoy_invitation
from intent import separate_addressed_question
from intent import via_route, handover_then_request, addressed_actor, addressed_lending, loan_with_trial, object_record, request_at_counter, question_to_focus, after_travel, ordered_stages, immediate_question, direct_trip


logger = logging.getLogger(__name__)


class TurnConflict(ValueError):
    """The supplied turn number or request ID no longer matches this adventure."""


@contextmanager
def _archive_lock(directory: Path):
    # Separate engine instances (and separate web workers) can open the same save.
    with (directory / ".turn.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            if lock.seek(0, 2) == 0:
                lock.write(b"0")
                lock.flush()
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)


def _read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def _entry(kind: str, speaker: str, text: str, **extra) -> dict:
    return dict(kind=kind, speaker=speaker, text=text, timestamp=time.time(), **extra)


def _uses_authored_narration(trace):
    return (_uses_improvised_response(trace)
            or trace["dm"].get("intent_source") == "open_trpg"
            or any(trace.get(key) for key in ("orientation", "combat_turn", "deadline_choice", "authored_speech")))


def _uses_improvised_response(trace):
    return trace["dm"].get("intent_source") in ("dm_adjudicate", "gibberish")


def _entry_events(entries):
    for e in entries:
        if e["kind"] == "dm":
            yield {"type": "narration", "text": e["text"]}
        elif e["kind"] == "npc":
            yield {"type": "npc_line", "npc_id": e["npc_id"], "name": e["speaker"], "text": e["text"],
                   **({"whisper": True} if e.get("whisper") else {})}


class GameEngine:
    snapshot_filename = "adventure.json"

    def __init__(self, story_dir: str, *, seed_filename: str = "story_seed.json",
                 conversation_id: Optional[str] = None, llm=None, action_secret=None):
        self.story_dir = Path(story_dir)
        self.seed = _read_json(self.story_dir / seed_filename)
        if self.seed.get("engine") == "open_trpg":
            self.world_type = OpenWorld
        else:
            self.world_type = ScenarioWorld if "scenario" in self.seed else WorldState
        player_path = next(iter(sorted(self.story_dir.glob("pc_*.json"))), None)
        self.pc = _read_json(player_path) if player_path else {"name": "赛伦·弧光"}
        self.player_display_name = self.pc["name"]
        self.session_id = conversation_id or (datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                                               + "_" + uuid4().hex[:8])
        if not re.fullmatch(r"[\w-]+", self.session_id):
            raise ValueError("存档名称无效。")
        self.actions = (ActionOptions(action_secret, str(self.story_dir.resolve()), self.session_id)
                        if action_secret and self.world_type is not OpenWorld else None)
        self.conversation_id = self.session_id
        self.conversation_root = self.story_dir / self.session_id
        self.conversation_root.mkdir(exist_ok=True)
        self.snapshot_path = self.conversation_root / self.snapshot_filename
        self.registry = AgentLLMRegistry(llm)
        self._opening = None
        with _archive_lock(self.conversation_root):
            if self.snapshot_path.exists():
                self._load()
            else:
                state, entries = self._initial_state()
                self._store(state, entries, sum(e["kind"] == "player" for e in entries))

    def _initial_state(self):
        initial = self.conversation_root / "logs" / "initial_world_state.json"
        if initial.is_file():
            legacy = _read_json(initial)
            state = self.world_type.from_dict(legacy, self.seed, self.pc)
            for path in sorted((self.conversation_root / "npcs").glob("*.state.json")):
                packet = _read_json(path)
                npc_id = packet.get("npc_id") or path.name[:-len(".state.json")]
                state.import_legacy_memory(npc_id, packet)
            return state, self._old_transcript(legacy)
        state = self.world_type.new(self.seed, self.pc)
        opening = self.seed["world_meta"]["opening"].get("scene_text") or (
            "雨点敲着学院的封蜡信。村长把赛伦领到广场，石台上还空着一个灯座。"
            "“明晚点灯，今晚就得交灯芯。”铁匠的围裙上沾着锁箱里的黑绒，“钢没了。”")
        self._opening = opening
        state.state["initial_public"] = state.player_view()
        return state, [_entry("dm", "DM", opening)]

    def _old_transcript(self, legacy: dict) -> list:
        log = self.conversation_root / "app.log"
        entries = []
        names = {key: p.get("name", key) for key, p in self.seed["npcs"].items()}
        if log.is_file():
            for line in log.read_text(encoding="utf-8", errors="replace").splitlines():
                _, marker, payload = line.partition("world_event[")
                if not marker or "]: " not in payload:
                    continue
                try:
                    event = ast.literal_eval(payload.split("]: ", 1)[1])
                except (ValueError, SyntaxError):
                    continue
                if not isinstance(event, dict) or not event.get("text"):
                    continue
                typ, who = event.get("type"), event.get("who", "")
                if typ == "player":
                    entry = _entry("player", self.player_display_name, event["text"])
                elif typ in ("dm_intro", "narration"):
                    entry = _entry("dm", "DM", event["text"])
                elif typ in ("npc_enter", "npc_exit", "npc_speak") and who in names:
                    entry = _entry("npc", names[who], event["text"], npc_id=who)
                else:
                    continue
                entry["timestamp"] = event.get("timestamp", entry["timestamp"])
                entries.append(entry)
        if not entries:
            for row in legacy.get("current_scene", {}).get("dialogue_log", []):
                kind = {"player": "player", "line": "npc", "narration": "dm", "scene_intro": "dm"}.get(row.get("action"))
                if kind and row.get("text"):
                    entries.append(_entry(kind, row.get("name") or "DM", row["text"]))
        return entries

    def _snapshot(self):
        snapshot = _read_json(self.snapshot_path)
        if snapshot.get("version") != 1:
            raise AdventureError("这个存档的版本无法读取。原档已保留。")
        return snapshot

    def _load(self):
        snapshot = self._snapshot()
        state = self.world_type.from_dict(snapshot["world"], self.seed, self.pc)
        return state, snapshot["entries"], snapshot["turn"]

    def _store(self, state: WorldState, entries: list, turn: int, records=None):
        data = {"version": 1, "turn": turn, "world": state.to_dict(), "entries": entries}
        if records is not None:
            data["turn_records"] = records
        filename = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", dir=self.conversation_root, prefix=".save-",
                                             suffix=".tmp", encoding="utf-8", delete=False) as tmp:
                filename = tmp.name
                json.dump(data, tmp, ensure_ascii=False, separators=(",", ":"))
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(filename, self.snapshot_path)
        finally:
            if filename and os.path.exists(filename):
                os.unlink(filename)

    @property
    def turn_counter(self) -> int:
        return self._load()[2]

    @property
    def world_state(self) -> WorldState:
        return self._load()[0]

    def play_opening_scene(self) -> Optional[str]:
        text, self._opening = self._opening, None
        return text

    def get_world_view(self) -> dict:
        world, _, turn = self._load()
        return self._player_view(world, turn)

    def _player_view(self, world, turn):
        view = world.player_view()
        if self.actions is not None:
            view["action_options"] = [option.public_view() for option in self.actions.available(view, turn, world=world)]
        return view

    def get_transcript_entries(self) -> list:
        return self._load()[1]

    def session_payload(self) -> dict:
        world, entries, turn = self._load()
        return {"initialized": True, "session_id": self.session_id, "turn_counter": turn,
                "player_name": self.player_display_name, "world_view": self._player_view(world, turn), "entries": entries}

    def _complete(self, state, entries, turn, record, include_details):
        result = {"type": "complete", "session_id": self.session_id, "turn_counter": turn,
                  "player_name": self.player_display_name, "world_view": self._player_view(state, turn),
                  "narration": "\n\n".join(e["text"] for e in entries if e["kind"] == "dm"),
                  "npc_lines": [e for e in entries if e["kind"] == "npc"], "turn_entries": entries,
                  "changes": record.get("changes", [])}
        trace = record.get("trace")
        if trace is not None:
            result["trace"] = visible_trace(trace, include_details)
            if hint := trace.get("hint"):
                result["hint"] = hint
        return result

    def history_traces(self, *, include_details=False):
        records = self._snapshot().get("turn_records", {})
        return [visible_trace(records[key]["trace"], include_details) for key in sorted(records, key=int)]

    @contextmanager
    def _turn_runtime(self, runtime):
        registry = runtime.registry(self.registry) if runtime is not None else self.registry
        try:
            yield registry, runtime.narrator_mode if runtime is not None else "template"
        finally:
            if registry is not self.registry:
                registry.close()

    def stream_turn(self, player_text: Optional[str] = None, *, action_id: Optional[str] = None,
                    request_id: Optional[str] = None,
                    expected_turn: Optional[int] = None, runtime=None,
                    include_details=False) -> Iterator[dict]:
        if action_id is None:
            if not isinstance(player_text, str):
                raise ValueError("请先写下你的行动。")
            text = player_text.strip()
        else:
            if (player_text is not None or not isinstance(action_id, str) or not action_id.strip()
                    or not isinstance(request_id, str) or not request_id.strip()
                    or type(expected_turn) is not int or expected_turn < 0):
                raise ValueError("快捷行动请求格式无效。")
            text = None
        with _archive_lock(self.conversation_root):
            snapshot = self._snapshot()
            state = self.world_type.from_dict(snapshot["world"], self.seed, self.pc)
            history, turn = snapshot["entries"], snapshot["turn"]
            records = snapshot.get("turn_records", {})
            prior = next((i for i, e in enumerate(history) if request_id and e.get("request_id") == request_id), None)
            if prior is not None:
                record = records.get(str(turn), {})
                if any(e["kind"] == "player" for e in history[prior+1:]):
                    raise TurnConflict("存档已有后续进度，请重新同步。")
                if (record.get("action_id") != action_id
                        or (action_id is None and history[prior]["text"] != text)
                        or (action_id is not None and expected_turn != turn - 1)):
                    raise TurnConflict("此请求标记已用于其他行动。请重新同步。")
                yield from _entry_events(history[prior+1:])
                if hint := record.get("trace", {}).get("hint"):
                    yield {"type": "hint", "text": hint}
                complete = self._complete(state, history[prior:], turn, record, include_details)
            else:
                if expected_turn is not None and expected_turn != turn:
                    raise TurnConflict("存档已改变，请同步后再行动。")
                view = state.player_view()
                if view["finished"]:
                    raise TurnConflict("这场冒险已结束。可以另开一局。")
                bound_action = None
                if action_id is not None:
                    offer = next((option for option in self.actions.available(view, turn, world=state)
                                  if option.id == action_id), None) if self.actions else None
                    if offer is None:
                        raise TurnConflict("这个快捷行动已不可用，请重新同步。")
                    text, bound_action = offer.text, offer.proposal
                turn += 1
                previous_trace = records.get(str(turn - 1), {}).get("trace", {})
                # The legacy audit log is never consulted by rules when adjudicating a new turn.
                before = deepcopy({name: value for name, value in state.state.items() if name != "turn_log"})
                with self._turn_runtime(runtime) as (registry, mode):
                    entries, trace, changes = yield from self._run_turn(
                        state, history, text, turn, request_id, registry, bound_action=bound_action,
                        previous_trace=previous_trace,
                    )
                    record = {"world_before": before, "entry_count": len(history), "trace": trace, "changes": changes}
                    if action_id is not None:
                        record.update(action_id=action_id, bound_action=bound_action)
                    records[str(turn)] = record
                    self._store(state, history + entries, turn, records)
                    if self.world_type is OpenWorld:
                        yield from _entry_events(entries)
                    if mode == "llm" and not _uses_authored_narration(trace):
                        narration = self._save_narration(state, trace, history, entries, turn, records, registry)
                        if narration:
                            yield {"type": "narration", "text": narration}
                    complete = self._complete(state, entries, turn, record, include_details)
        yield complete

    def replay_turn(self, turn, *, player_text=None, runtime=None, include_details=False):
        if type(turn) is not int or turn < 1:
            raise ValueError("回合编号无效。")
        snapshot = self._snapshot()
        records = snapshot.get("turn_records", {})
        record = records.get(str(turn))
        if record is None:
            raise ValueError("该回合没有可重放的起点快照。")
        bound_action = None
        if player_text is None:
            player_text = record["trace"]["player_text"]
            bound_action = record.get("bound_action")
        if not isinstance(player_text, str):
            raise ValueError("请先写下你的行动。")
        state = self.world_type.from_dict(record["world_before"], self.seed, self.pc)
        history = snapshot["entries"][:record["entry_count"]]
        previous_trace = records.get(str(turn - 1), {}).get("trace", {})
        with self._turn_runtime(runtime) as (registry, mode):
            runner = self._run_turn(state, history, player_text.strip(), turn, None, registry, bound_action=bound_action,
                                    previous_trace=previous_trace)
            entries, trace, _ = _consume_turn(runner)
            if mode == "llm" and not _uses_authored_narration(trace):
                self._narrate(state, trace, entries, registry)
        return {"dry_run": True, "turn": turn, "entries": entries,
                **({"hint": trace["hint"]} if "hint" in trace else {}),
                "trace": visible_trace(trace, include_details)}

    def _run_turn(self, state, history, text, turn, request_id, registry, *, bound_action=None, previous_trace=None):
        if self.world_type is OpenWorld:
            if not text:
                raise AdventureError("请写下想说的话或想做的事。")
            return open_trpg.run(state, text, turn, request_id, registry, _entry)
        entries = [_entry("player", self.player_display_name, text, request_id=request_id)]
        before, clock = state.player_view(), state.clock
        log_count = len(state.state.get("turn_log", ()))
        trace = {"turn": turn, "player_text": text,
                 "dm": {"proposed_steps": [], "director_cues": []},
                 "npcs": [], "world_diff": {"committed_facts": [], "rejected_actions": []}}
        if request_id:
            trace["request_id"] = request_id
        gibberish = bound_action is None and is_gibberish(text)
        proposal = bound_action
        probe_result = None
        if not gibberish and proposal is None and before.get("probe") and not interface_question(text):
            probe_result = social_probe.judge(state, text, registry)
            proposal = {"action": "answer_probe"}
        elif (not gibberish and proposal is None and isinstance(state, ScenarioWorld)
                and needs_rule_adjudication(state, before, text)):
            proposal = {"action": "dm_adjudicate"}
        combat = before.get("combat")
        engaged = combat is not None and combat["encounter"] is not None
        crossing = None
        if not gibberish and proposal is None and combat is not None:
            proposal = adventure_combat.explicit_intent(state, text)
            if proposal is None:
                if engaged:
                    proposal = {"action": "dm_adjudicate"}
                else:
                    crossing = adventure_combat.crossing_intent(state, text)
                    proposal = crossing
        combat_turn = engaged or (proposal is not None and proposal["action"].startswith("combat_"))
        if combat_turn:
            trace["combat_turn"] = True
        if not gibberish and proposal is None and isinstance(state, ScenarioWorld):
            proposal = state.deadline_proposal(text) or state.spoken_proposal(text)
        public_setup = self.seed["world_meta"].get("orientation", {})
        recap = None if gibberish or proposal is not None else player_orientation(text, self.player_display_name, before, public_setup)
        if gibberish:
            message = "刚才那串字符没听明白。换个说法，我接着听。"
            entries.append(_entry("system", "", message))
            trace["dm"].update(model="", latency_ms=0, intent_source="gibberish")
        elif recap:
            entries.append(_entry("dm", "DM", recap))
            trace["dm"].update(model="", latency_ms=0, intent_source="rule", proposed_steps=["orientation"])
            trace["orientation"] = "requested"
            yield {"type": "narration", "text": recap}
        elif proposal is None:
            yield from self._resolve(state, history, text, entries, turn, registry, trace)
        else:
            dialogue = DialoguePlatform(registry)
            yield from self._settle_step(state, history, entries, proposal, text, text, turn, dialogue, trace,
                                         typed=bound_action is not None, probe_result=probe_result)
            if probe_result is not None:
                trace["dm"].update(intent_source="probe", model=probe_result["model"],
                                   latency_ms=probe_result["latency_ms"], probe=probe_result["probe"],
                                   probe_outcome=probe_result["outcome"])
            elif not _uses_improvised_response(trace):
                trace["dm"].update(model="", latency_ms=0, intent_source="rule")
        after = state.player_view()
        if before.get("deadline_choice") or after.get("deadline_choice"):
            trace["deadline_choice"] = True
        if len(state.state.get("turn_log", ())) > log_count:
            state.state["turn_log"][-1]["public_view"] = after
        facts, rejected = trace["world_diff"]["committed_facts"], trace["world_diff"]["rejected_actions"]
        trace["world_diff"] = world_diff(before, after, state.clock - clock, facts, rejected)
        changes = player_changes(before, after, state.clock - clock)
        trace["stalled"] = bool(public_setup and not recap and not combat_turn and not crossing and not trace.get("deadline_choice")
                                and not _uses_improvised_response(trace)
                                and scene_stalled(before, after, changes, trace))
        if trace["stalled"] and previous_trace and previous_trace.get("stalled") and not previous_trace.get("orientation"):
            recap = orientation_text(self.player_display_name, after, public_setup, include_stakes=True)
            trace["orientation"] = "two_stalled_turns"
            entries.append(_entry("dm", "DM", recap))
            yield {"type": "narration", "text": recap}
        trace["narrator"] = Narrator(registry).render(after, trace["world_diff"]["committed_facts"], "template")
        if recap:
            trace["narrator"]["output_text"] = "\n\n".join(
                entry["text"] for entry in entries if entry["kind"] == "dm"
            )
        return entries, trace, changes

    def _narrate(self, state, trace, entries, registry):
        trace["narrator"] = Narrator(registry).render(
            state.player_view(), trace["world_diff"]["committed_facts"], "llm",
            protected_facts=state.unrevealed_narration_facts(),
        )
        output = trace["narrator"]["output_text"]
        if output:
            entries.append(_entry("dm", "旁白", output))
        return output

    def _save_narration(self, state, trace, history, entries, turn, records, registry):
        template = trace["narrator"]
        narration = self._narrate(state, trace, entries, registry)
        try:
            self._store(state, history + entries, turn, records)
        except OSError:
            logger.warning("The committed turn could not save optional narration", exc_info=True)
            trace["narrator"] = template
            if narration:
                entries.pop()
            return None
        return narration

    def _resolve(self, state, history, text, entries, turn, registry, trace):
        client, model = registry.get_agent_runtime("dm_agent")
        dm = DMAgent(client, model)
        dialogue = DialoguePlatform(registry)
        recent = history[-8:]
        world = state.dm_view()
        followup = separate_addressed_question(world,text)
        if followup:
            text,question = followup
        bound_steps = (companion_offer.reply(world,history,text) or pickup_receipt.sequence(world,text) or note_relay.request(world,text) or vehicle_encounter.sequence(world,text) or desk_visit.sequence(world,text) or evidence_journey.resolve(world,text)
                       or receipt_signature.intent(world,text) or exhibit_review.request(world,text) or convoy_invitation(world,text)
                       or object_record(world,text) or request_at_counter(world,text)
                       or loan_with_trial(world,text) or handover_then_request(world,text) or via_route(world,text))
        ordered = None if bound_steps else ordered_stages(text,world)
        first = ordered[0] if ordered else immediate_question(text)
        first_stop = direct_trip(first,world) if ordered else None
        proposal = bound_steps or ({"action":"move","destination":first_stop} if first_stop else dm.propose(world,recent,first))
        steps = proposal["steps"] if proposal["action"] == "sequence" else [(first,proposal)]
        if ordered:
            steps.append((ordered[1],None))
        if len(steps) == 1 and steps[0][1]["action"] == "move" and after_travel(text):
            steps.append((after_travel(text), None))
        if followup:
            steps.append(question)
        focus = None
        for index,(words,part) in enumerate(steps):
            world = state.dm_view()
            authorization = part.get("_clause_source",words) if part else words
            bound = None
            if focus:
                bound = addressed_lending(world,words,recipient=focus) or question_to_focus(words,focus)
            if bound:
                part = bound
            elif part is None:
                recent = (history+entries)[-6:]
                part = dm.propose(world,recent,words)
            while part["action"] == "sequence" or part.get("_model_hint"):
                if part.get("_model_hint"):
                    authorization = part["_clause_source"]
                    part = dm.ground_step(world,words,part)
                else:
                    steps[index:index+1] = part["steps"]
                    words,part = steps[index]
            focus = addressed_actor(world,words)
            if part["action"] in ("lend","deposit_note","deliver_note"):
                focus = part["target"]
            assistance = world.get("rules",{}).get(part.get("rule"),{}).get("assist")
            if part["action"]=="story_rule" and assistance:
                focus = assistance["person"]
            if private_audience(words):
                part = {**part,"private":True}
            ruling = yield from self._settle_step(state, history, entries, part, words, authorization, turn, dialogue, trace)
            if ruling["finished"]:
                break
            if ruling.get("interrupted") or ruling["outcome"] in ("blocked","missed","setback"):
                following = steps[index+1][1] if index+1<len(steps) else None
                if not ruling.get("interrupted") and following and following.get("_separate_question"):
                    continue
                if index+1 < len(steps):
                    next_part = steps[index+1][1] or {}
                    dest = next_part.get("destination")
                    if dest in self.seed["locations"] and dest != state.location:
                        pending = "去"+self.seed["locations"][dest]["name"]+"的那一趟还没动身。"
                    else:
                        pending = "你原打算接着做的事还没开始：“" + steps[index+1][0].rstrip("。！？") + "”。"
                    entries.append(_entry("dm","DM",pending))
                    yield {"type":"narration","text":pending}
                break

        if _uses_improvised_response(trace):
            trace["dm"]["latency_ms"] += dm.model_latency_ms
            if dm.model_calls and not trace["dm"]["model"]:
                trace["dm"]["model"] = model
            return
        if dm.used_dialogue_fallback:
            source = "dialogue_fallback"
        elif dm.model_calls == 0:
            source = "rule"
        elif len(trace["dm"]["proposed_steps"]) > dm.model_calls:
            source = "hybrid"
        else:
            source = "llm"
        trace["dm"].update(model=model, latency_ms=dm.model_latency_ms, intent_source=source)

    def _settle_step(self, state, history, entries, proposal, words, authorization, turn, dialogue, trace, *,
                     typed=False, probe_result=None):
        before = state.visible_changes()
        if (probe_result is None and not typed and proposal["action"] != "dm_adjudicate" and isinstance(state, ScenarioWorld)
                and missing_equipment(state, state.player_view(), words)):
            proposal = {"action": "dm_adjudicate"}
        action = {key: value for key, value in proposal.items() if key != "director_cues"}
        spoken = action.get("utterance", words) if typed else words
        options = {"probe_result": probe_result} if probe_result is not None else {}
        ruling = state.apply({**action, "_rule_text": authorization}, spoken, typed=typed, **options)
        trace["dm"]["proposed_steps"].append(action["action"])
        if action["action"] == "story_rule" and ruling["outcome"] == "success":
            trace["dm"]["completed_story_rule"] = True
        if ruling.get("shortcut_reply"):
            trace["dm"]["published_shortcut_reply"] = True
        if ruling.get("authored_speech"):
            trace["authored_speech"] = True
        trace["world_diff"]["committed_facts"].extend(
            beat for beat in ruling["beats"] if isinstance(beat, str) and beat
        )
        if ruling["outcome"] in ("blocked", "missed", "setback", "unconfirmed"):
            trace["world_diff"]["rejected_actions"].append(f"{action['action']} ({ruling['outcome']})")
        yield from self._publish(state, entries, proposal, ruling, words, dialogue, trace, typed=typed)
        if window := ruling.get("adjudication"):
            result = adjudicate(state, words, dialogue.registry,
                                stage=window if window != "scene" else None)
            narration = result["text"]
            dm = trace["dm"]
            dm.update(intent_source="dm_adjudicate", adjudication_kind=result["kind"],
                      adjudication_source=result["source"], adjudication_attempts=result["attempts"],
                      adjudication_rejections=result["rejections"],
                      model=result["model"] or dm.get("model", ""),
                      latency_ms=dm.get("latency_ms", 0) + result["latency_ms"])
            if result.get("entry_kind") == "system":
                entries.append(_entry("system", "", narration))
            else:
                entries.append(_entry("dm", "DM", narration))
                yield {"type": "narration", "text": narration}
        if ruling.get("hint") and "hint" not in trace:
            trace["hint"] = ruling["hint"]
            yield {"type": "hint", "text": ruling["hint"]}
        state.trace_turn(turn, before, action, ruling)
        return ruling

    def _publish(self, state, entries, proposal, ruling, text, dialogue, trace, *, typed=False):
        scene = state.player_view()
        ending = scene.get("ending") if ruling["finished"] else None
        # The ceremony is an authored settlement of the player's actual choices.
        # Present it verbatim; a shortened model retelling would erase some outcomes.
        beats = [beat for beat in ruling["beats"] if beat and (not ending or beat != ending["text"])]
        for narration_group, group in groupby(beats, key=lambda beat: isinstance(beat, str)):
            if narration_group:
                narration = "\n\n".join(dict.fromkeys(group))
                entries.append(_entry("dm", "DM", narration))
                yield {"type": "narration", "text": narration}
                continue
            trace["authored_speech"] = True
            for beat in group:
                npc_id, line = beat["npc"], beat["text"]
                name = state.name(npc_id)
                whisper = beat.get("whisper", False)
                style = {"whisper": True} if whisper else {}
                entries.append(_entry("npc", name, line, npc_id=npc_id, **style))
                witnesses = [npc_id] if whisper else [person["id"] for person in scene["npcs"]]
                state.record_dialogue(npc_id, line, witnesses, private=whisper)
                yield {"type": "npc_chunk", "npc_id": npc_id, "name": name, "text": line, **style}
                yield {"type": "npc_line_end", "npc_id": npc_id, "name": name, **style}
        prior_windows = len(trace["npcs"])
        for npc_id, name, stream in dialogue.answers(
            state, proposal, ruling, text, typed=typed,
            cue_traces=trace["dm"]["director_cues"], npc_traces=trace["npcs"]
        ):
            chunks = []
            for token in stream:
                if isinstance(token, NPCStageDirection):
                    direction = str(token)
                    entries.append(_entry("dm", "DM", direction))
                    yield {"type": "narration", "text": direction}
                    continue
                chunks.append(token)
                yield {"type": "npc_chunk", "npc_id": npc_id, "name": name, "text": token}
            line = "".join(chunks).strip()
            if not line:
                continue
            entries.append(_entry("npc", name, line, npc_id=npc_id))
            private = proposal.get("private") or proposal.get("technique") == "message"
            witnesses = ruling["audience"] if private else [p["id"] for p in scene["npcs"]]
            state.record_dialogue(npc_id, line, list(set(witnesses) | {npc_id}), private=bool(private))
            yield {"type": "npc_line_end", "npc_id": npc_id, "name": name}
        trace["world_diff"]["committed_facts"].extend(
            window["committed_text"] for window in trace["npcs"][prior_windows:] if window.get("committed_text")
        )
        if ending:
            trace["world_diff"]["committed_facts"].append(ending["text"])
            entries.append(_entry("dm", "DM", ending["text"]))
            yield {"type": "narration", "text": ending["text"]}

    def process_turn(self, player_text: Optional[str] = None, *, action_id: Optional[str] = None,
                     request_id: Optional[str] = None,
                     expected_turn: Optional[int] = None, runtime=None, include_details=False) -> dict:
        for event in self.stream_turn(player_text, action_id=action_id, request_id=request_id, expected_turn=expected_turn,
                                      runtime=runtime, include_details=include_details):
            if event["type"] == "complete":
                return {k: v for k, v in event.items() if k != "type"}
        raise AdventureError("本回合没有结束，请重试。")


def _consume_turn(events):
    """Drain provisional stream events and use the generator's final entries and trace."""
    try:
        while True:
            next(events)
    except StopIteration as done:
        return done.value
