#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations
import json
import os
import time
import logging
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from agents import DMAgent, NPCBuilderAgent, NPCSpeakAgent, NPCSpeakWillingAgent
from world_state import WorldState, NPCProfile
from dialogue_platform import DialoguePlatform
from llm_client import LLMClient
from agent_conf import AgentLLMRegistry

# 临时开场白配置
USE_FIXED_OPENING = True
FIXED_OPENING_TEXT = (
    "黄昏时分，细雨落在余烬村的屋顶与石板路上。被山谷与黑松林包围的村庄显得安静而昏暗，"
    "只剩几盏油灯在风雨中摇曳。明天就是灰烬灯节，村民们正准备点亮象征冬季庇护的仪式之灯。\n\n"
    "两个月来，村长多次向王都求援，提到一些可能影响仪式的异常情况。因此，星辉学院派来了奥术师赛伦·弧光，"
    "他的任务是观察、记录并在必要时提供帮助。\n\n"
    "赛伦抵达村口时，雨水顺着斗篷滑落。一盏灯光从雨幕中靠近，是老村长奥尔德·灰杉。"
    "他把一枚刻有灰烬灯图案的铜徽记交给赛伦，引他前往避雨处。沿途，他简单介绍了村庄的主要地点："
    "中央广场、铁匠铺、礼拜堂，以及外围阴沉的黑松林。语气平稳，却隐约带着担忧。\n\n"
    "最终，两人来到广场边的遮雨棚下。雨声在外，棚内暂时安稳。\n\n"
    "“先熟悉一下环境吧，”村长说道，“你可以先想想，接下来想见谁，或先去哪里看看。”"
)

# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class NPCSpeechTask:
    task_id: str
    profile: NPCProfile
    shared_scene: Dict[str, Any]
    player_text: str
    recent_dialogue: List[Dict[str, str]]
    private_memory: List[str]


class NPCSpeechManager:
    def __init__(
        self,
        llm: LLMClient,
        log_callback: Callable[..., None],
        *,
        fast_model: str,
        max_workers: int = 4
    ):
        self.llm = llm
        self._log_callback = log_callback
        self.fast_model = fast_model
        self.max_workers = max_workers
        self._agents: Dict[str, NPCSpeakWillingAgent] = {}

    def _get_agent(self, profile: NPCProfile) -> NPCSpeakWillingAgent:
        agent = self._agents.get(profile.npc_id)
        if agent:
            agent.profile = profile
            return agent
        agent = NPCSpeakWillingAgent(self.llm, profile)
        self._agents[profile.npc_id] = agent
        return agent

    def evaluate_batch(self, tasks: List[NPCSpeechTask]) -> Dict[str, bool]:
        if not tasks:
            return {}
        results: Dict[str, bool] = {}
        worker_count = min(self.max_workers, len(tasks))
        with ThreadPoolExecutor(max_workers=worker_count) as executor:
            futures = [executor.submit(self._run_task, task) for task in tasks]
            for future in futures:
                task_id, decision = future.result()
                results[task_id] = decision
        return results

    def _run_task(self, task: NPCSpeechTask) -> tuple[str, bool]:
        agent = self._get_agent(task.profile)
        response, system_prompt, user_payload = agent.decide(
            shared_scene=task.shared_scene,
            player_input=task.player_text,
            recent_dialogue=task.recent_dialogue,
            private_memory=task.private_memory,
            model=self.fast_model
        )
        self._log_callback(
            "npc",
            task.profile.npc_id,
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=response,
            model=self.fast_model,
            filename_suffix="_willing"
        )
        decision = self._parse_bool(response)
        return task.task_id, decision

    @staticmethod
    def _parse_bool(text: str) -> bool:
        cleaned = (text or "").strip()
        lowered = cleaned.lower()
        if lowered in {"true", "false"}:
            return lowered == "true"
        try:
            payload = json.loads(cleaned)
            if isinstance(payload, bool):
                return payload
        except json.JSONDecodeError:
            pass
        return False


# ---------------------------------------------------------------------------
# DM 引擎
# ---------------------------------------------------------------------------

class GameEngine:
    def __init__(
        self,
        story_dir: str,
        *,
        seed_filename: str = "story_seed.json",
        conversation_id: Optional[str] = None,
    ):
        self.story_dir = Path(story_dir)
        if not self.story_dir.exists():
            raise ValueError(f"故事目录不存在: {self.story_dir}")
        if not self.story_dir.is_dir():
            raise ValueError(f"story_dir 必须是目录: {self.story_dir}")
        self.story_seed_path = self.story_dir / seed_filename
        if not self.story_seed_path.exists():
            raise ValueError(f"未找到剧本种子: {self.story_seed_path}")
        story_seed = WorldState.load_seed(self.story_seed_path)
        player_cards = self._load_players()
        npc_catalog = self._build_npc_catalog(story_seed)
        self.world_state = WorldState.from_seed(
            story_seed,
            npc_catalog,
            player_cards
        )
        player_ids = [card.get("player_id") or card.get("character_id") or card.get("name", "") for card in self.world_state.players]
        self.dialogue_platform = DialoguePlatform(
            self.world_state,
            player_ids=player_ids,
            npc_loader=self._load_persisted_npc_state
        )
        self.turn_counter = 0

        campaign_id = self.world_state.world_meta.get("campaign_id", self.story_dir.name)
        self.campaign_id = campaign_id
        self.conversation_id = conversation_id or datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        # session_id 沿用旧字段名，便于外部引用
        self.session_id = self.conversation_id

        self.conversation_root = self.story_dir / self.conversation_id
        self.log_root = self.conversation_root / "logs"
        self.dm_log_root = self.log_root / "dm"
        self.dm_log_dir = self.dm_log_root / "main"
        self.npc_log_root = self.log_root / "npc"
        self.npc_runtime_dir = self.conversation_root / "npcs"
        for path in [self.dm_log_dir, self.npc_log_root, self.npc_runtime_dir]:
            path.mkdir(parents=True, exist_ok=True)
        self.app_log_path = self.conversation_root / "app.log"

        self.agent_llm_registry = AgentLLMRegistry()
        self.dm_llm, self.dm_model = self.agent_llm_registry.get_agent_runtime("dm_agent")
        self.npc_speak_llm, self.npc_speak_model = self.agent_llm_registry.get_agent_runtime("npc_speak")
        self.npc_willing_llm, self.npc_willing_model = self.agent_llm_registry.get_agent_runtime("npc_willing")
        self.npc_create_llm, self.npc_create_model = self.agent_llm_registry.get_agent_runtime("npc_create")

        self.dm_agent = DMAgent(self.dm_llm)
        self.npc_builder_agent = NPCBuilderAgent(self.npc_create_llm)
        self.npc_speech_manager = NPCSpeechManager(
            self.npc_willing_llm,
            self._write_agent_log,
            fast_model=self.npc_willing_model
        )
        self._speech_task_counter = 0
        self._setup_app_logger()
        self._dump_initial_world_state()

        # 属性说明: 
        # - self.story_dir / story_seed_path: 当前剧本目录与种子文件路径。
        # - self.world_state: WorldState 实例，记录上帝视角真相。
        # - self.dialogue_platform: 对话平台，负责当前场景的活跃列表与台词记录。
        # - self.turn_counter: 当前回合数。
        # - self.conversation_root/log_root/...: 日志与 NPC 运行时数据的目录。
        # - self.agent_llm_registry: 统一管理不同 agent 使用的 LLM client。
        # - self.dm_model / npc_*_model: 各 agent 当前使用的模型名。
        # - self.dm_agent / npc_builder_agent: 对应 prompt 的调用封装。

    def _initialize_scene(
        self,
        world_state: Optional[WorldState] = None,
        *,
        opening_text: Optional[str] = None,
        time_text: Optional[str] = None,
        location: Optional[str] = None,
        active_npcs: Optional[List[Any]] = None,
        note: Optional[str] = None
    ) -> Optional[str]:
        ws = world_state or self.world_state
        if time_text:
            ws.time = time_text
        if location:
            ws.set_current_location(location)
            try:
                self.dialogue_platform.set_location(location)
            except Exception:
                pass
        normalized_active: List[tuple[str, Optional[str]]] = []
        npc_bootstrap: Optional[List[Any]] = active_npcs
        if npc_bootstrap is None:
            opening_conf = (ws.world_meta or {}).get("opening", {})
            if isinstance(opening_conf, dict):
                npc_bootstrap = opening_conf.get("npcs")
        if npc_bootstrap is None:
            npc_bootstrap = list(ws.active_npcs)
        if isinstance(npc_bootstrap, list):
            for entry in npc_bootstrap:
                npc_id: str = ""
                stage_hint: Optional[str] = None
                if isinstance(entry, dict):
                    npc_id = (entry.get("npc_id") or entry.get("id") or "").strip()
                    stage_hint = entry.get("note") or entry.get("description") or entry.get("text")
                else:
                    npc_id = str(entry or "").strip()
                if npc_id:
                    normalized_active.append((npc_id, stage_hint))
        if normalized_active:
            ws.active_npcs = []
            for npc_id, stage_hint in normalized_active:
                try:
                    profile, _ = self.dialogue_platform.enter_npc(npc_id=npc_id)
                except Exception as exc:
                    self._log_app_event(f"初始化场景时激活 {npc_id} 失败：{exc}", level="warning")
                    continue
                stage_text = stage_hint if stage_hint is not None else (note or "")
                self.dialogue_platform.record_stage_direction(profile.npc_id, stage_text, action="enter")
                self._log_world_event({"type": "npc_enter", "who": profile.npc_id, "timestamp": time.time()})
        intro_text = (opening_text or "").strip()
        if intro_text:
            self._log_world_event({"type": "dm_intro", "text": intro_text, "timestamp": time.time()})
            self.dialogue_platform.record_narration_line(intro_text)
            if note:
                self._log_app_event(f"场景初始化备注：{note}")
            return intro_text
        if note:
            self._log_app_event(f"场景初始化备注：{note}")
        return None

    # ------------------------------------------------------------------
    # 数据加载
    def _load_players(self) -> List[Dict[str, Any]]:
        cards: List[Dict[str, Any]] = []
        for path in sorted(self.story_dir.glob("pc_*.json")):
            cards.append(json.loads(path.read_text(encoding="utf-8")))
        return cards

    @property
    def player_display_name(self) -> str:
        players = self.world_state.players
        if players:
            return players[0].get("name") or "玩家"
        return "玩家"

    @property
    def current_location(self) -> str:
        return self.world_state.current_location_id

    @property
    def active_npc_ids(self) -> List[str]:
        return list(self.world_state.active_npcs)

    def get_world_view(self) -> Dict[str, Any]:
        view = self.world_state.get_dm_data()
        view["current_location"] = {
            "id": self.dialogue_platform.current_location,
            "detail": self.dialogue_platform.get_location_detail()
        }
        view["active_npcs"] = self.dialogue_platform.get_active_npcs_snapshot()
        view["recent_dialogue"] = [
            {
                "action": entry.get("action"),
                "name": entry.get("name"),
                "text": entry.get("text"),
                "speaker_id": entry.get("speaker_id"),
            }
            for entry in self.world_state.dialogue_log[-20:]
        ]
        return view

    def _build_npc_catalog(self, story_seed: Dict[str, Any]) -> Dict[str, NPCProfile]:
        catalog: Dict[str, NPCProfile] = {}
        if "npcs" in story_seed:
            for npc_id, payload in story_seed["npcs"].items():
                catalog[npc_id] = NPCProfile(
                    npc_id=npc_id,
                    name=payload["name"],
                    first_impression=payload.get("first_impression", ""),
                    roleplay_notes=payload.get("roleplay_notes", ""),
                    daily_routine=payload.get("daily_routine", ""),
                    source="seed_npc",
                    dm_instruction=payload.get("dm_instruction", "") or "",
                    key_information=payload.get("key_information", []) or []
                )
        else:
            for section, source in (("primary_npcs", "seed_primary"), ("supporting_npcs", "seed_supporting")):
                for npc_id, payload in story_seed.get(section, {}).items():
                    catalog[npc_id] = NPCProfile(
                        npc_id=npc_id,
                        name=payload["name"],
                        first_impression=payload.get("first_impression", ""),
                        roleplay_notes=payload.get("roleplay_notes", ""),
                        daily_routine=payload.get("daily_routine", ""),
                        source=source,
                        key_information=payload.get("key_information", []) or []
                    )
        return catalog

    def _get_npc_descriptor_path(self, npc_id: str) -> Path:
        return self.npc_runtime_dir / f"{npc_id}.json"

    def _get_npc_state_path(self, npc_id: str) -> Path:
        return self.npc_runtime_dir / f"{npc_id}.state.json"

    def _write_npc_descriptor_file(self, profile: NPCProfile) -> None:
        descriptor = {
            "name": profile.name,
            "first_impression": profile.first_impression,
            "roleplay_notes": profile.roleplay_notes,
            "daily_routine": profile.daily_routine,
            "dm_instruction": profile.dm_instruction,
            "key_information": profile.key_information,
        }
        path = self._get_npc_descriptor_path(profile.npc_id)
        path.write_text(json.dumps(descriptor, ensure_ascii=False, indent=2), encoding="utf-8")

    def _get_dm_world_meta(self) -> Dict[str, Any]:
        meta = deepcopy(self.world_state.world_meta or {})
        meta.pop("opening", None)
        meta.pop("opening_text", None)
        return meta

    def _get_active_npc_brief(self) -> List[Dict[str, str]]:
        brief: List[Dict[str, str]] = []
        for npc_id in self.world_state.active_npcs:
            profile = self.world_state.npc_profiles.get(npc_id)
            if not profile:
                continue
            brief.append({"npc_id": npc_id, "name": profile.name})
        return brief

    def _next_speech_task_id(self) -> str:
        self._speech_task_counter += 1
        return f"speak_task_{self._speech_task_counter}"

    def _setup_app_logger(self) -> None:
        logger_name = f"GameEngine.{self.session_id}"
        self.app_logger = logging.getLogger(logger_name)
        self.app_logger.setLevel(logging.INFO)
        self.app_logger.propagate = False
        # 清理旧 handler，避免重复写入
        for handler in list(self.app_logger.handlers):
            handler.close()
            self.app_logger.removeHandler(handler)
        handler = logging.FileHandler(self.app_log_path, encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
        self.app_logger.addHandler(handler)
        self._log_app_event("GameEngine 初始化完成。")

    def _log_app_event(self, message: str, level: str = "info") -> None:
        logger = getattr(self, "app_logger", None)
        if not logger:
            return
        log_func = getattr(logger, level.lower(), logger.info)
        log_func(message)

    def _dump_initial_world_state(self) -> None:
        """把初始 world_state 快照写入日志目录，方便调试。"""
        dump_path = self.log_root / "initial_world_state.json"
        try:
            snapshot = self.world_state.dump_full_state()
        except AttributeError:
            snapshot = self.world_state.to_dict()
        try:
            dump_path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError as exc:
            self._log_app_event(f"写入初始 world_state 失败：{exc}", level="warning")

    # ------------------------------------------------------------------
    # 日志工具
    def _write_agent_log(
        self,
        agent_type: str,
        agent_id: str,
        *,
        system_prompt: str,
        user_payload: Any,
        response: str,
        model: str,
        filename_suffix: str = ""
    ) -> None:
        timestamp = datetime.utcnow().strftime("%H%M%S_%f")
        if agent_type == "dm":
            directory = self.dm_log_dir if agent_id == "main" else (self.dm_log_root / agent_id)
        else:
            directory = self.npc_log_root / agent_id
        directory.mkdir(parents=True, exist_ok=True)
        if filename_suffix and not filename_suffix.startswith("_"):
            filename_suffix = f"_{filename_suffix}"
        log_path = directory / f"{timestamp}{filename_suffix}.json"
        record = {
            "model": model,
            "system": system_prompt,
            "user": user_payload,
            "response": response
        }
        log_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    def _log_world_event(self, entry: Dict[str, Any]) -> None:
        event_type = entry.get("type")
        self._log_app_event(f"world_event[{event_type}]: {entry}")

    def play_opening_scene(self) -> Optional[str]:
        """
        启动时的开场旁白: 
        - 优先使用固定文本。
        - 否则直接拼接 world_meta.opening_text 中的段落，不再调用额外的旁白 AI。
        - 将场景初始化（地点、时间、初始 active NPC）与旁白输出集中在 _initialize_scene。
        """
        opening_text: Optional[str] = None
        if USE_FIXED_OPENING and FIXED_OPENING_TEXT:
            opening_text = FIXED_OPENING_TEXT
        else:
            world_meta = self.world_state.world_meta or {}
            opening = world_meta.get("opening_text")
            if opening:
                if isinstance(opening, str):
                    segments = [opening]
                else:
                    segments = [str(item) for item in opening if item]
                paragraphs = [segment.strip() for segment in segments if isinstance(segment, str) and segment.strip()]
                opening_text = "\n\n".join(paragraphs)
        result = self._initialize_scene(
            opening_text=opening_text,
            time_text=self.world_state.time,
            location=self.world_state.current_location_id,
            note=None
        )
        return result

    # ------------------------------------------------------------------
    # NPC 管理
    def _load_persisted_npc_state(self, npc_id: str) -> Optional[Dict[str, Any]]:
        state_path = self._get_npc_state_path(npc_id)
        if state_path.exists():
            try:
                return json.loads(state_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                return None
        legacy_path = self._get_npc_descriptor_path(npc_id)
        if legacy_path.exists():
            try:
                data = json.loads(legacy_path.read_text(encoding="utf-8"))
                if "current_dialogue" in data or "memory" in data:
                    return data
            except json.JSONDecodeError:
                return None
        return None


    def _persist_npc_profile(self, npc_id: str, summary: str = "") -> None:
        profile = self.world_state.npc_profiles.get(npc_id)
        if not profile:
            return
        runtime_path = self._get_npc_state_path(npc_id)
        payload = {
            "npc_id": npc_id,
            "name": profile.name,
            "first_impression": profile.first_impression,
            "roleplay_notes": profile.roleplay_notes,
            "daily_routine": profile.daily_routine,
            "memory": profile.memory,
            "current_dialogue": [{"name": line.name, "text": line.text, "action": line.action} for line in profile.current_dialogue],
            "dialogue_history": [{"name": line.name, "text": line.text, "action": line.action} for line in profile.dialogue_history],
            "last_summary": summary,
            "updated_at": datetime.utcnow().isoformat()
        }
        runtime_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------
    # 回合处理
    def process_turn(self, player_text: str) -> Dict[str, Any]:
        self._log_app_event(f"收到玩家输入：{player_text}")
        primary_player = self.world_state.players[0] if self.world_state.players else {"player_id": "player", "name": self.player_display_name}
        player_id = primary_player.get("player_id", "player")
        player_name = primary_player.get("name", self.player_display_name)
        self.dialogue_platform.record_player_line(player_id, player_name, player_text)
        self._log_world_event(
            {
                "type": "player",
                "who": player_id,
                "text": player_text,
                "timestamp": time.time()
            }
        )

        world_meta = self._get_dm_world_meta()
        location_block = self.dialogue_platform.get_location_detail()
        active_npcs_info = self._get_active_npc_brief()
        npc_catalog = self.dialogue_platform.get_npc_catalog()

        shared_scene = {
            "location": location_block,
            "time_and_weather": self.world_state.get_time_and_weather()
        }
        dm_response: str = "[]"
        system_prompt: str = ""
        user_payload: Dict[str, Any] = {}
        dm_succeeded = False
        willing_map: Dict[str, bool] = {}

        with ThreadPoolExecutor(max_workers=2) as executor:
            dm_future = executor.submit(
                self.dm_agent.decide,
                model=self.dm_model,
                turn_index=self.turn_counter,
                world_meta=world_meta,
                players=self.world_state.players,
                current_location={"id": self.dialogue_platform.current_location, "detail": location_block},
                npc_catalog=npc_catalog,
                active_npcs=active_npcs_info,
                dialogue_log=[
                    {
                        "action": entry.get("action"),
                        "name": entry.get("name"),
                        "text": entry.get("text"),
                        "speaker_id": entry.get("speaker_id")
                    }
                    for entry in self.world_state.dialogue_log[-20:]
                ],
                player_input=player_text
            )
            willing_future = executor.submit(self._evaluate_active_npc_willingness, shared_scene, player_text)
            try:
                dm_response, system_prompt, user_payload = dm_future.result()
                dm_succeeded = True
            except Exception as exc:
                self._log_app_event(f"DM 调用失败：{exc}", level="error")
            try:
                willing_map = willing_future.result()
            except Exception as exc:
                self._log_app_event(f"NPC willing 调用失败：{exc}", level="error")
                willing_map = {npc_id: False for npc_id in self.world_state.active_npcs}

        if dm_succeeded:
            self._write_agent_log(
                "dm",
                "main",
                system_prompt=system_prompt,
                user_payload=user_payload,
                response=dm_response,
                model=self.dm_model
            )
        else:
            debug_events = [
                {"type": "dm_error", "text": "DM 调用失败，本轮跳过。"}
            ]
            self.turn_counter += 1
            return {
                "narration": "",
                "npc_lines": [],
                "debug_events": debug_events,
                "world_view": self.get_world_view()
            }

        instructions = self._safe_parse_json(dm_response, scope="dm")
        narration_segments, npc_outputs, debug_events, remaining_willing = self._execute_dm_instructions(
            instructions,
            player_text,
            shared_scene,
            willing_map
        )
        self._run_willing_speeches(shared_scene, player_text, npc_outputs, debug_events, remaining_willing)
        narration = "\n\n".join([segment for segment in narration_segments if segment]).strip()
        self.turn_counter += 1

        return {
            "narration": narration,
            "npc_lines": npc_outputs,
            "debug_events": debug_events,
            "world_view": self.get_world_view()
        }

    def _generate_npc_descriptor(self, description: str, player_text: str) -> Dict[str, Any]:
        context = {
            "player_input": player_text,
            "current_location": self.dialogue_platform.current_location,
            "world_time": self.world_state.time,
            "world_weather": self.world_state.weather
        }
        response, system_prompt, user_payload = self.npc_builder_agent.build_descriptor(
            description=description,
            context=context,
            model=self.npc_create_model
        )
        self._write_agent_log(
            "dm",
            "npc_builder",
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=response,
            model=self.npc_create_model
        )
        descriptor = self._safe_parse_json(response, scope="npc_builder")
        return descriptor

    def _execute_dm_instructions(
        self,
        instructions: Any,
        player_text: str,
        shared_scene: Dict[str, Any],
        willing_flags: Dict[str, bool]
    ) -> tuple[List[str], List[Dict[str, str]], List[Dict[str, str]], Dict[str, bool]]:
        if not isinstance(instructions, list):
            raise RuntimeError("DM 输出必须是 JSON 数组。")
        self._log_app_event(f"DM 指令数量：{len(instructions)}")
        active_willing = dict(willing_flags)
        narrations: List[str] = []
        narration_buffer: List[str] = []
        outputs: List[Dict[str, str]] = []
        debug_events: List[Dict[str, str]] = []

        def add_narration_piece(text: str) -> None:
            if text:
                narration_buffer.append(text.strip())

        def log_narration_entry(text: str, app_log_msg: Optional[str] = None) -> None:
            if not text:
                return
            self._log_world_event({"type": "narration", "text": text, "timestamp": time.time()})
            self._log_app_event(app_log_msg or f"DM 旁白：{text}")
            self.dialogue_platform.record_narration_line(text)

        def flush_narration_buffer(app_log_msg: Optional[str] = None) -> None:
            if not narration_buffer:
                return
            combined = "\n".join([segment for segment in narration_buffer if segment]).strip()
            narrations.append(combined)
            log_narration_entry(combined, app_log_msg)
            narration_buffer.clear()

        for entry in instructions:
            if not isinstance(entry, dict):
                self._log_world_event({"type": "dm_instruction_invalid", "payload": entry, "timestamp": time.time()})
                continue
            action = (entry.get("action") or "").strip().lower()
            npc_id = entry.get("npc_id")
            description = (entry.get("description") or "").strip()
            roleplay_note = (entry.get("roleplay_note") or "").strip()
            if action not in {"narration", "enter", "exit"}:
                flush_narration_buffer()

            if action == "narration":
                if description:
                    add_narration_piece(description)
                continue

            if action == "create":
                profile = self._handle_create_instruction(npc_id, description, player_text, debug_events)
                continue

            if action == "enter":
                if not npc_id:
                    self._log_world_event({"type": "npc_action_missing_target", "action": action, "payload": entry, "timestamp": time.time()})
                    continue
                profile, added = self.dialogue_platform.enter_npc(npc_id=npc_id)
                if added:
                    debug_events.append({"type": "npc_enter", "text": f"NPC 进入：{profile.name} ({profile.npc_id})"})
                if description:
                    add_narration_piece(description)
                    flush_narration_buffer(f"DM 描述入场：{profile.name} -> {description}")
                    self.dialogue_platform.record_stage_direction(profile.npc_id, description, action="enter")
                else:
                    flush_narration_buffer()
                    self.dialogue_platform.record_stage_direction(profile.npc_id, "", action="enter")
                self._log_world_event({"type": "npc_enter", "who": profile.npc_id, "timestamp": time.time()})
                self._npc_speak_line(profile, description, roleplay_note, shared_scene, player_text, outputs, debug_events, event_type="npc_enter")
                active_willing.pop(profile.npc_id, None)
                continue

            if action == "speak":
                name = self._resolve_npc_display_name(npc_id)
                self._log_app_event(f"忽略 DM speak 指令：{name} ({npc_id})")
                debug_events.append(
                    {
                        "type": "npc_speak_ignored",
                        "text": f"DM 仍输出 speak 指令，已忽略：{name} ({npc_id})"
                    }
                )
                continue

            if action == "exit":
                if not npc_id:
                    self._log_world_event({"type": "npc_action_missing_target", "action": action, "payload": entry, "timestamp": time.time()})
                    continue
                profile = self.dialogue_platform.ensure_profile(npc_id, None)
                if description:
                    add_narration_piece(description)
                    flush_narration_buffer(f"DM 描述退场：{profile.name} -> {description}")
                    self.dialogue_platform.record_stage_direction(profile.npc_id, description, action="exit")
                else:
                    flush_narration_buffer()
                    self.dialogue_platform.record_stage_direction(profile.npc_id, "", action="exit")
                summary = description or "DM 指示该角色暂时退场。"
                self._npc_speak_line(profile, description, roleplay_note, shared_scene, player_text, outputs, debug_events, event_type="npc_exit")
                self.dialogue_platform.exit_npc(npc_id)
                self._persist_npc_profile(npc_id, summary=summary)
                name = self._resolve_npc_display_name(npc_id)
                debug_events.append({"type": "npc_exit", "text": f"NPC 退场：{name} ({npc_id})"})
                self._log_world_event({"type": "npc_exit", "who": profile.npc_id, "timestamp": time.time()})
                active_willing.pop(profile.npc_id, None)
                continue

            self._log_world_event({"type": "npc_action_invalid", "action": action, "payload": entry, "timestamp": time.time()})

        flush_narration_buffer()
        return narrations, outputs, debug_events, active_willing

    def _evaluate_active_npc_willingness(
        self,
        shared_scene: Dict[str, Any],
        player_text: str
    ) -> Dict[str, bool]:
        active_ids = list(self.world_state.active_npcs)
        if not active_ids:
            self._log_app_event("无活跃 NPC 需要评估发言。")
            return {}
        self._log_app_event(f"并行触发发言意愿评估，活跃 NPC 数量：{len(active_ids)}")
        tasks: List[NPCSpeechTask] = []
        for npc_id in active_ids:
            profile = self.dialogue_platform.ensure_profile(npc_id, None)
            if not profile:
                continue
            recent_dialogue = [{"name": line.name, "text": line.text, "action": line.action} for line in profile.current_dialogue]
            task = NPCSpeechTask(
                task_id=self._next_speech_task_id(),
                profile=profile,
                shared_scene=shared_scene,
                player_text=player_text,
                recent_dialogue=recent_dialogue,
                private_memory=[]
            )
            tasks.append(task)
        if not tasks:
            return {}
        results = self.npc_speech_manager.evaluate_batch(tasks)
        return {task.profile.npc_id: bool(results.get(task.task_id)) for task in tasks}

    def _run_willing_speeches(
        self,
        shared_scene: Dict[str, Any],
        player_text: str,
        outputs: List[Dict[str, str]],
        debug_events: List[Dict[str, str]],
        willing_flags: Dict[str, bool]
    ) -> None:
        if not willing_flags:
            self._log_app_event("本轮无需自动发言。")
            return
        active_candidates = [npc_id for npc_id in self.world_state.active_npcs if npc_id in willing_flags]
        if not active_candidates:
            self._log_app_event("发言意愿结果与当前活跃角色不匹配，跳过自动发言。")
            return
        chosen_ids = [npc_id for npc_id in active_candidates if willing_flags.get(npc_id)]
        success_count = len(chosen_ids)
        total_candidates = len(active_candidates)
        if not chosen_ids:
            fallback_id = active_candidates[0]
            chosen_ids = [fallback_id]
            success_count = 1
            name = self._resolve_npc_display_name(fallback_id)
            self._log_app_event(f"所有 NPC 拒绝发言，强制 {name} ({fallback_id}) 发言。", level="warning")
            debug_events.append(
                {
                    "type": "npc_speech_fallback",
                    "text": f"所有 NPC 拒绝发言，强制 {name} ({fallback_id}) 开口。"
                }
            )
        self._log_app_event(f"NPC 发言意愿统计：{success_count}/{total_candidates}")
        debug_events.append(
            {
                "type": "npc_speech_willing_stats",
                "text": f"发言意愿：{success_count}/{total_candidates}"
            }
        )
        for npc_id in chosen_ids:
            profile = self.dialogue_platform.ensure_profile(npc_id, None)
            if not profile:
                continue
            self._npc_speak_line(
                profile,
                "",
                "",
                shared_scene,
                player_text,
                outputs,
                debug_events,
                event_type="npc_speak"
            )

    def _handle_create_instruction(
        self,
        npc_id: Optional[str],
        description: str,
        player_text: str,
        debug_events: List[Dict[str, str]]
    ) -> Optional[NPCProfile]:
        descriptor = self._generate_npc_descriptor(description, player_text)
        if npc_id:
            descriptor["npc_id"] = npc_id
        profile = self.dialogue_platform.create_npc(descriptor)
        self._write_npc_descriptor_file(profile)
        self._log_world_event({"type": "npc_create", "who": profile.npc_id, "descriptor": descriptor, "timestamp": time.time()})
        self._log_app_event(f"创建 NPC：{profile.name} ({profile.npc_id})")
        debug_events.append({"type": "npc_create", "text": f"NPC 创建：{profile.name} ({profile.npc_id})"})
        return profile

    def _npc_speak_line(
        self,
        profile: NPCProfile,
        instruction: str,
        roleplay_note: str,
        shared_scene: Dict[str, Any],
        player_text: str,
        outputs: List[Dict[str, str]],
        debug_events: List[Dict[str, str]],
        event_type: str = "npc_speak"
    ) -> bool:
        npc_agent = NPCSpeakAgent(self.npc_speak_llm, profile)
        recent_dialogue = [{"name": line.name, "text": line.text, "action": line.action} for line in profile.current_dialogue]
        try:
            utterance, system_prompt, user_payload = npc_agent.speak(
                shared_scene=shared_scene,
                player_input=player_text,
                instruction=instruction,
                recent_dialogue=recent_dialogue,
                private_memory=[],
                roleplay_note=roleplay_note,
                model=self.npc_speak_model
            )
        except Exception as exc:
            message = f"{profile.name} ({profile.npc_id}) 发言调用失败：{exc}"
            self._log_app_event(message, level="error")
            debug_events.append({"type": "npc_error", "text": message})
            return False
        self._write_agent_log(
            "npc",
            profile.npc_id,
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=utterance,
            model=self.npc_speak_model
        )
        utterance = utterance.strip()
        if utterance:
            outputs.append({"speaker": profile.name, "text": utterance})
            self.dialogue_platform.record_npc_line(profile.npc_id, utterance)
            self._log_app_event(f"{profile.name} 发言：{utterance}")
            self._log_world_event({"type": event_type, "who": profile.npc_id, "text": utterance, "timestamp": time.time()})
        return False

    # ------------------------------------------------------------------
    # 工具方法
    def _safe_parse_json(self, text: str, scope: str) -> Any:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            # 去掉 ```json 或 ``` 包裹
            lines = cleaned.splitlines()
            if len(lines) >= 2 and lines[0].startswith("```"):
                lines = lines[1:]
                while lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                cleaned = "\n".join(lines).strip()
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            raise RuntimeError(f"{scope} 输出非 JSON: {text}")

    def _resolve_npc_display_name(self, npc_id: Optional[str]) -> str:
        if not npc_id:
            return "未知角色"
        profile = self.world_state.npc_profiles.get(npc_id)
        if profile:
            return profile.name
        return npc_id

    def get_transcript_entries(self) -> List[Dict[str, Any]]:
        entries: List[Dict[str, Any]] = []
        for record in self.world_state.dialogue_log:
            action = (record.get("action") or "").strip()
            text = (record.get("text") or "").strip()
            name = record.get("name") or ""
            speaker_id = record.get("speaker_id")
            timestamp = time.time()
            if action == "player" and text:
                speaker = name or self.player_display_name
                entries.append({"kind": "player", "speaker": speaker, "text": text, "timestamp": timestamp})
            elif action == "narration" and text:
                entries.append({"kind": "dm", "speaker": "DM", "text": text, "timestamp": timestamp})
            elif action == "line" and text:
                speaker = name or self._resolve_npc_display_name(speaker_id)
                entries.append({"kind": "npc", "speaker": speaker, "text": text, "timestamp": timestamp})
        return entries

    # ------------------------------------------------------------------
    # CLI 演示
    def run_cli(self) -> None:
        print("DM 引擎启动。输入 exit 退出。")
        intro_text = self.play_opening_scene()
        if intro_text:
            print(f"\nDM: {intro_text}")
        try:
            while True:
                player_text = input("\n玩家> ").strip()
                if not player_text:
                    continue
                if player_text.lower() in {"exit", "quit"}:
                    break
                result = self.process_turn(player_text)
                print(f"\nDM: {result['narration']}")
                for line in result["npc_lines"]:
                    print(line)
        except KeyboardInterrupt:
            pass
