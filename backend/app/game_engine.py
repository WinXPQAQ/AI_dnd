#!/usr/bin/env python3
# -*- coding: utf-8 -*-

from __future__ import annotations
import json
import os
import time
import uuid
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import requests

from agents import DMAgent, NarratorAgent, NPCBuilderAgent, NPCSpeakAgent
from config import get_llm_config
from llm_client import LLMClient

# 从配置获取模型名称
_config = get_llm_config()
DM_DEFAULT_MODEL = _config.model_default
DM_FAST_MODEL = _config.model_fast
DM_REASONING_MODEL = _config.model_reasoning
DM_EVENT_TYPES = {"player", "npc_speak", "npc_enter", "npc_exit", "npc_create", "narration"}

# 临时开场白配置
USE_FIXED_OPENING = True
FIXED_OPENING_TEXT = (
    "黄昏时分，雨滴断断续续地敲打着余烬村的屋顶和石板路。北境山麓的寒风穿过黑松林，"
    "带来潮湿的松脂和泥土的气息。村庄被深谷与密林环抱，只有几盏挂在屋檐下的油灯在雨中摇曳，"
    "投下昏黄的光晕。矿脉早已沉寂，铁匠铺和木工坊也早早收了工，但村民们仍在为明天的灰烬灯节忙碌着。\n\n"
    "村中央的广场上，那座古老的石台静静伫立，雨水顺着石缝流淌。石台顶端，那盏由日耀钢打造的灯芯尚未点燃，"
    "却在雨幕中隐隐反射着灯笼的微光。按照传统，明天夜里，它将由牧师祝福，燃起如白昼般的光芒，"
    "成为村民整个寒冬的希望之火——护佑炉灶不熄，驱散暗夜中潜行的野兽。\n\n"
    "可此刻，乌云低垂，月光全无，只有雨声和偶尔从河谷传来的风声，衬得这座山村格外孤寂。\n\n"
    "黄昏时分，雨丝时缓时急地敲打着村庄的屋檐。厚重的云层吞没了月光，只有零星悬挂的灯笼在湿漉漉的街道上投下摇曳的光晕。"
    "就在这样的天气里，奥术师赛伦·弧光踏入了村庄。他是应老村长的请求而来——近两个月，村长寄往王都星辉学院的信件中，"
    "屡次提到一些细微却令人不安的异常，担心它们会干扰即将到来的古老仪式。学院因此派出赛伦，任务明确: "
    "观察仪式进程，记录当地的习俗，并在魔法相关的事务上提供必要的协助。雨声淅沥中，他的到来仿佛一束微光，"
    "悄然没入这个被忧虑与期待笼罩的节日前夜。\n\n"
    "雨丝斜织，暮色沉沉。赛伦站在余烬村饱经风霜的木牌坊下，雨水顺着斗篷的褶皱滑落，浸湿了脚下泥泞的土地。"
    "他怀揣着学院那封盖有暗红封蜡的信件，行囊简朴，风尘仆仆。牌坊的阴影里，一点昏黄的光晕由远及近，摇曳着破开雨幕——"
    "是老村长奥尔德·灰杉。他举着一盏旧油灯，微佝着背，灯玻璃上凝结的水汽让那光芒显得格外温暖。\n\n"
    "“路上辛苦了，”村长将一枚冰凉的铜质徽记塞进赛伦手中，上面刻着的灰烬灯图案在灯下泛着微光。“我们先避避雨。”\n\n"
    "老人转身引路，油灯的光圈在湿漉漉的石板路上跳动，照亮了坑洼处积聚的雨水。他们沿着村庄的主路缓缓前行，"
    "鞋底踏在石板上发出沉闷的声响。奥尔德村长不时停下，用提着灯的手指向沿途的重要地点: 被雨水冲刷得发亮的广场石板、"
    "铁匠铺里隐约传来炉火熄灭后的余温气息、礼拜堂尖顶沉默的轮廓，以及更远处，那片在暮霭与雨帘中显得愈发深邃、"
    "仿佛吞噬光线的黑松林。他语速平缓，夹杂着雨声，简要交代着明日灰烬灯节的流程，言语间却透出一丝不易察觉的沉重，"
    "暗示着村庄正面临的某种压力。\n\n"
    "最终，他们停在村庄广场边缘一处简陋却结实的遮雨棚下。雨水从棚檐成串滴落，在脚边溅起细小的水花。棚内干燥，隔绝了外面的风雨声。"
    "奥尔德村长收起油灯，指了指棚外被几盏灯笼朦胧照亮的广场和周围建筑的影子。\n\n"
    "“就在这里歇歇脚吧，”他说道，“你可以先熟悉一下环境。想想接下来，最想先见见谁，或者去哪个地方看看。”"
)


# ---------------------------------------------------------------------------
# 数据结构
# ---------------------------------------------------------------------------

@dataclass
class NPCProfile:
    npc_id: str
    name: str
    first_impression: str
    roleplay_notes: str
    daily_routine: str
    source: str  # seed_npc / seed_primary / seed_supporting / generated
    dm_instruction: str = ""
    key_information: List[str] = field(default_factory=list)
    memory: List[str] = field(default_factory=list)
    dialogue_history: List["DialogueLine"] = field(default_factory=list)
    current_dialogue: List["DialogueLine"] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "npc_id": self.npc_id,
            "name": self.name,
            "first_impression": self.first_impression,
            "roleplay_notes": self.roleplay_notes,
            "daily_routine": self.daily_routine,
            "source": self.source,
            "dm_instruction": self.dm_instruction,
            "key_information": list(self.key_information),
            "memory": list(self.memory),
            "dialogue_history": [{"name": line.name, "text": line.text} for line in self.dialogue_history],
            "current_dialogue": [{"name": line.name, "text": line.text} for line in self.current_dialogue],
        }


@dataclass
class DialogueLine:
    name: str
    text: str


@dataclass
class LocationState:
    location_id: str
    name: str
    description: str
    connections: List[str]
    npcs: List[str] = field(default_factory=list)
    players: List[str] = field(default_factory=list)


@dataclass
class WorldState:
    time: str
    weather: str
    locations: Dict[str, Dict[str, Any]]
    npc_profiles: Dict[str, NPCProfile] = field(default_factory=dict)
    players: List[Dict[str, Any]] = field(default_factory=list)
    recent_events: List[Dict[str, Any]] = field(default_factory=list)
    current_location_id: str = "village_square"
    world_meta: Dict[str, Any] = field(default_factory=dict)
    location_templates: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    active_npcs: List[str] = field(default_factory=list)

    @classmethod
    def from_seed(
        cls,
        story_seed: Dict[str, Any],
        npc_catalog: Dict[str, NPCProfile],
        players: List[Dict[str, Any]],
    ) -> "WorldState":
        world_meta = deepcopy(story_seed.get("world_meta", {}))
        opening = world_meta.get("opening", {})
        time_and_weather = opening.get("time_and_weather") or world_meta.get("time_and_weather", "")
        time_text = time_and_weather
        weather_text = ""
        if "，" in time_and_weather:
            first, rest = time_and_weather.split("，", 1)
            time_text = first
            weather_text = rest

        locations_seed = story_seed.get("locations", {})
        locations_state: Dict[str, Dict[str, Any]] = {}
        for loc_id, payload in locations_seed.items():
            locations_state[loc_id] = {
                "name": payload.get("name", loc_id),
                "description": payload.get("description", ""),
                "connections": list(payload.get("connections", [])),
                "npcs": [],
                "players": [],
            }
        location_templates = deepcopy(locations_seed)

        npc_profiles_state: Dict[str, NPCProfile] = {}
        for npc_id, profile in npc_catalog.items():
            npc_profiles_state[npc_id] = NPCProfile(
                npc_id=npc_id,
                name=profile.name,
                first_impression=profile.first_impression,
                roleplay_notes=profile.roleplay_notes,
                daily_routine=profile.daily_routine,
                source=profile.source,
                dm_instruction=profile.dm_instruction,
                key_information=list(profile.key_information)
            )

        players_state: List[Dict[str, Any]] = []
        player_ids: List[str] = []
        for card in players:
            player_id = card.get("character_id") or card.get("id") or card.get("name", "")
            player_ids.append(player_id)
            players_state.append(
                {
                    "player_id": player_id,
                    "name": card.get("name", ""),
                    "class": card.get("class", ""),
                    "alignment": card.get("alignment", ""),
                    "concept_summary": card.get("concept_summary", ""),
                }
            )

        start_location = world_meta.get("starting_location") or world_meta.get("starting_scene_id") or "village_square"
        if start_location and start_location in locations_state:
            locations_state[start_location]["players"] = [pid for pid in player_ids if pid]

        return cls(
            time=time_text,
            weather=weather_text,
            locations=locations_state,
            npc_profiles=npc_profiles_state,
            players=players_state,
            recent_events=[],
            current_location_id=start_location or "village_square",
            world_meta=world_meta,
            location_templates=location_templates
        )

    @staticmethod
    def load_seed(path: Path) -> Dict[str, Any]:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "time": self.time,
            "weather": self.weather,
            "locations": deepcopy(self.locations),
            "npc_profiles": {npc_id: profile.to_dict() for npc_id, profile in self.npc_profiles.items()},
            "players": deepcopy(self.players),
            "current_location_id": self.current_location_id,
            "recent_events": deepcopy(self.recent_events),
            "world_meta": deepcopy(self.world_meta),
            "active_npcs": list(self.active_npcs),
        }

    def get_dm_data(self) -> Dict[str, Any]:
        snapshot = self.to_dict()
        simplified_profiles: Dict[str, Dict[str, Any]] = {}
        for npc_id, profile in snapshot.get("npc_profiles", {}).items():
            simplified_profiles[npc_id] = {
                key: value
                for key, value in profile.items()
                if key not in {"roleplay_notes", "key_information"}
            }
        snapshot["npc_profiles"] = simplified_profiles
        return snapshot

    def get_time_and_weather(self) -> str:
        opening = (self.world_meta or {}).get("opening", {}) if self.world_meta else {}
        text = opening.get("time_and_weather") if opening else None
        if not text:
            text = (self.world_meta or {}).get("time_and_weather", "")
        return text or ""

    def get_npc_profile(self, npc_id: Optional[str] = None, descriptor: Optional[Dict[str, Any]] = None) -> NPCProfile:
        if npc_id and npc_id in self.npc_profiles:
            return self.npc_profiles[npc_id]
        if descriptor:
            npc_id = descriptor.get("npc_id") or f"generated_{uuid.uuid4().hex[:6]}"
            profile = NPCProfile(
                npc_id=npc_id,
                name=descriptor.get("name", npc_id),
                first_impression=descriptor.get("first_impression", "暂时描述缺失"),
                roleplay_notes=descriptor.get("roleplay_notes", "临时角色，需自行补充性格。"),
                daily_routine=descriptor.get("daily_routine", "暂无行程。"),
                source=descriptor.get("source", "generated"),
                dm_instruction=descriptor.get("dm_instruction", ""),
                key_information=descriptor.get("key_information", []) or []
            )
            self.npc_profiles[npc_id] = profile
            return profile
        raise ValueError("get_npc_profile 需要 npc_id 或 descriptor。")

    def get_npc_catalog(self) -> List[Dict[str, Any]]:
        catalog: List[Dict[str, Any]] = []
        for npc_id, profile in self.npc_profiles.items():
            catalog.append(
                {
                    "npc_id": npc_id,
                    "name": profile.name,
                    "first_impression": profile.first_impression,
                    "daily_routine": profile.daily_routine,
                    "dm_instruction": profile.dm_instruction,
                }
            )
        return catalog

    def get_active_npcs_snapshot(self, active_ids: Optional[List[str]] = None, dialogue_limit: int = 3, memory_tail: int = 6) -> List[Dict[str, Any]]:
        ids = active_ids if active_ids is not None else self.active_npcs
        snapshots: List[Dict[str, Any]] = []
        for npc_id in ids:
            profile = self.npc_profiles.get(npc_id)
            if not profile:
                continue
            snapshots.append(
                {
                    "npc_id": npc_id,
                    "name": profile.name,
                    "memory": profile.memory[-memory_tail:],
                    "recent_dialogue": [
                        {"name": line.name, "text": line.text}
                        for line in profile.current_dialogue[-dialogue_limit:]
                    ]
                }
            )
        return snapshots

    def finalize_npc_dialogue(self, npc_id: str) -> None:
        profile = self.npc_profiles.get(npc_id)
        if profile and profile.current_dialogue:
            profile.dialogue_history.extend(profile.current_dialogue)
            profile.current_dialogue = []

    def append_memory(self, npc_id: str, notes: List[str]) -> None:
        if not notes:
            return
        profile = self.npc_profiles.get(npc_id)
        if not profile:
            return
        profile.memory.extend([note for note in notes if note])

    def restore_profile_state(self, profile: NPCProfile, saved_state: Dict[str, Any]) -> None:
        profile.first_impression = saved_state.get("first_impression", profile.first_impression)
        profile.roleplay_notes = saved_state.get("roleplay_notes", profile.roleplay_notes)
        profile.daily_routine = saved_state.get("daily_routine", profile.daily_routine)
        profile.memory = saved_state.get("memory", []) or []
        profile.dialogue_history = [
            DialogueLine(**entry) if isinstance(entry, dict) else DialogueLine(name=str(entry[0]), text=str(entry[1]))
            for entry in saved_state.get("dialogue_history", [])
        ]
        profile.current_dialogue = [
            DialogueLine(**entry) if isinstance(entry, dict) else DialogueLine(name=str(entry[0]), text=str(entry[1]))
            for entry in saved_state.get("current_dialogue", [])
        ]

    def get_current_location_id(self) -> str:
        return self.current_location_id

    def set_current_location(self, location_id: str) -> None:
        if location_id:
            self.current_location_id = location_id

    def get_location_detail(self, location_id: Optional[str] = None) -> Dict[str, Any]:
        loc_id = location_id or self.current_location_id
        return deepcopy(self.location_templates.get(loc_id, {}))


class DialoguePlatform:
    def __init__(
        self,
        world_state: WorldState,
        *,
        player_ids: List[str],
        npc_loader: Optional[Callable[[str], Optional[Dict[str, Any]]]] = None
    ):
        self.world_state = world_state
        self.active_players = [pid for pid in player_ids if pid]
        self.transcript: List[DialogueLine] = []
        self._npc_loader = npc_loader
        self._loaded_ids: set[str] = set()

    @property
    def current_location(self) -> str:
        return self.world_state.current_location_id

    def set_location(self, location_id: str) -> None:
        self.world_state.set_current_location(location_id)

    # internal helpers -------------------------------------------------
    def _load_profile_if_needed(self, profile: NPCProfile) -> None:
        if profile.npc_id in self._loaded_ids or not self._npc_loader:
            return
        saved_state = self._npc_loader(profile.npc_id)
        if saved_state:
            self.world_state.restore_profile_state(profile, saved_state)
        self._loaded_ids.add(profile.npc_id)

    def _ensure_profile(self, npc_id: Optional[str], descriptor: Optional[Dict[str, Any]]) -> NPCProfile:
        profile = self.world_state.get_npc_profile(npc_id=npc_id, descriptor=descriptor)
        self._load_profile_if_needed(profile)
        return profile

    # public API -------------------------------------------------------
    def create_npc(self, descriptor: Dict[str, Any]) -> NPCProfile:
        return self._ensure_profile(None, descriptor)

    def enter_npc(self, npc_id: Optional[str] = None, descriptor: Optional[Dict[str, Any]] = None) -> tuple[NPCProfile, bool]:
        profile = self._ensure_profile(npc_id, descriptor)
        added = False
        if profile.npc_id not in self.world_state.active_npcs:
            self.world_state.active_npcs.append(profile.npc_id)
            added = True
        return profile, added

    def exit_npc(self, npc_id: str) -> Optional[NPCProfile]:
        if npc_id in self.world_state.active_npcs:
            self.world_state.active_npcs.remove(npc_id)
        self.world_state.finalize_npc_dialogue(npc_id)
        return self.world_state.npc_profiles.get(npc_id)

    def record_player_line(self, player_id: str, player_name: str, text: str) -> DialogueLine:
        line = DialogueLine(name=player_name, text=text)
        self.transcript.append(line)
        for npc_id in self.world_state.active_npcs:
            self.world_state.append_memory(npc_id, [f"{line.name}：{line.text}"])
        return line

    def record_npc_line(self, npc_id: str, text: str) -> DialogueLine:
        profile = self._ensure_profile(npc_id, None)
        line = DialogueLine(name=profile.name, text=text)
        profile.current_dialogue.append(line)
        self.transcript.append(line)
        for target in self.world_state.active_npcs:
            self.world_state.append_memory(target, [f"{line.name}：{line.text}"])
        return line

    def append_npc_memory(self, npc_id: str, notes: List[str]) -> None:
        self.world_state.append_memory(npc_id, notes)

    def finalize_npc_dialogue(self, npc_id: str) -> None:
        self.world_state.finalize_npc_dialogue(npc_id)

    def get_active_npcs_snapshot(self, dialogue_limit: int = 3, memory_tail: int = 6) -> List[Dict[str, Any]]:
        return self.world_state.get_active_npcs_snapshot(dialogue_limit=dialogue_limit, memory_tail=memory_tail)

    def get_npc_catalog(self) -> List[Dict[str, Any]]:
        return self.world_state.get_npc_catalog()

    def get_location_detail(self, location_id: Optional[str] = None) -> Dict[str, Any]:
        return self.world_state.get_location_detail(location_id)

    def ensure_profile(self, npc_id: Optional[str], descriptor: Optional[Dict[str, Any]] = None) -> NPCProfile:
        return self._ensure_profile(npc_id, descriptor)
# ---------------------------------------------------------------------------
# API 客户端
# ---------------------------------------------------------------------------

# LLMClient 已移至 llm_client.py 模块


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
        self._bootstrap_initial_state()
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

        self.llm = LLMClient()
        self.dm_model = DM_DEFAULT_MODEL
        self.narrator_model = DM_DEFAULT_MODEL
        self._transcript_cache: List[Dict[str, Any]] = []
        self.dm_agent = DMAgent(self.llm)
        self.narrator_agent = NarratorAgent(self.llm)
        self.npc_builder_agent = NPCBuilderAgent(self.llm)

        # 属性说明: 
        # - self.story_dir / story_seed_path: 当前剧本目录与种子文件路径。
        # - self.world_state: WorldState 实例，记录上帝视角真相。
        # - self.dialogue_platform: 对话平台，负责当前场景的活跃列表与台词记录。
        # - self.turn_counter: 当前回合数。
        # - self.conversation_root/log_root/...: 日志与 NPC 运行时数据的目录。
        # - self.llm: 统一的 LLM 客户端。
        # - self.dm_model / narrator_model: DM 与旁白所使用的模型名，可被 reasoning 建议切换。
        # - self._transcript_cache: 缓存需要输出的事件，供外部拉取。
        # - self.dm_agent / narrator_agent / npc_builder_agent: 对应 prompt 的调用封装。

    def _bootstrap_initial_state(self) -> None:
        npc_id = "village_head"
        profile = self.world_state.npc_profiles.get(npc_id)
        if not profile:
            return
        if npc_id not in self.world_state.active_npcs:
            self.world_state.active_npcs.append(npc_id)
        try:
            self.dialogue_platform.ensure_profile(npc_id, None)
        except Exception:
            pass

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
        meta.pop("dm_background", None)
        return meta

    def _get_active_npc_brief(self) -> List[Dict[str, str]]:
        brief: List[Dict[str, str]] = []
        for npc_id in self.world_state.active_npcs:
            profile = self.world_state.npc_profiles.get(npc_id)
            if not profile:
                continue
            brief.append({"npc_id": npc_id, "name": profile.name})
        return brief

    # ------------------------------------------------------------------
    # 日志工具
    def _write_agent_log(self, agent_type: str, agent_id: str, *, system_prompt: str, user_payload: Any, response: str, model: str) -> None:
        timestamp = datetime.utcnow().strftime("%H%M%S_%f")
        if agent_type == "dm":
            directory = self.dm_log_dir if agent_id == "main" else (self.dm_log_root / agent_id)
        else:
            directory = self.npc_log_root / agent_id
        directory.mkdir(parents=True, exist_ok=True)
        log_path = directory / f"{timestamp}.json"
        record = {
            "model": model,
            "system": system_prompt,
            "user": user_payload,
            "response": response
        }
        log_path.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

    def _log_world_event(self, entry: Dict[str, Any]) -> None:
        event_type = entry.get("type")
        if event_type in DM_EVENT_TYPES:
            self.world_state.recent_events.append(entry)
        self._transcript_cache.append(entry)

    def play_opening_scene(self) -> Optional[str]:
        """
        启动时的开场旁白: 
        - 直接调用旁白 AI，分别根据 opening_text 中的每一条生成一段描述，再拼接。
        - 这一流程只依赖 world_meta.opening_text + time_and_weather，与具体剧本内容解耦。
        """
        if USE_FIXED_OPENING and FIXED_OPENING_TEXT:
            text = FIXED_OPENING_TEXT.strip()
            if text:
                self._log_world_event({"type": "dm_intro", "text": text, "timestamp": time.time()})
                return text

        world_meta = self.world_state.world_meta or {}
        # 兼容两种格式：直接字符串 "opening_text" 或 对象 "opening": {"text": ...}
        opening = world_meta.get("opening_text")
        if not opening and "opening" in world_meta:
            opening_obj = world_meta["opening"]
            if isinstance(opening_obj, dict):
                opening = opening_obj.get("text")
        
        if not opening:
            return None
        if isinstance(opening, str):
            segments = [opening]
        else:
            segments = list(opening)

        time_and_weather = self.world_state.get_time_and_weather()

        paragraphs: list[str] = []
        for idx, snippet in enumerate(segments, start=1):
            text, raw_response, system_prompt, user_payload = self.narrator_agent.narrate_opening(
                snippet=snippet,
                snippet_index=idx,
                time_and_weather=time_and_weather,
                model=self.narrator_model
            )
            self._write_agent_log(
                "dm",
                f"intro_part_{idx}",
                system_prompt=system_prompt,
                user_payload=user_payload,
                response=raw_response,
                model=self.narrator_model
            )
            if text:
                paragraphs.append(text)

        full_intro = "\n\n".join(paragraphs)
        if full_intro:
            self._log_world_event({"type": "dm_intro", "text": full_intro, "timestamp": time.time()})
        return full_intro or None

    def _render_narration(self, description: str, player_text: str) -> str:
        if not description:
            return ""
        world_meta = self._get_dm_world_meta()
        location_block = self.world_state.get_location_detail()
        recent_events = self.world_state.recent_events[-6:]
        narrative, raw_response, system_prompt, user_payload = self.narrator_agent.narrate_scene(
            description=description,
            world_meta=world_meta,
            location_detail={"id": self.world_state.get_current_location_id(), "detail": location_block},
            recent_events=recent_events,
            player_input=player_text,
            model=self.narrator_model
        )
        self._write_agent_log(
            "dm",
            "narrator",
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=raw_response,
            model=self.narrator_model
        )
        if narrative:
            self._log_world_event({"type": "narration", "text": narrative, "timestamp": time.time()})
        return narrative

    def _render_narration_stream(self, description: str, player_text: str) -> Iterator[Dict[str, Any]]:
        """
        流式生成旁白，逐 token 返回。
        
        Yields:
            {"type": "narration_chunk", "text": str} - 每个 token
            {"type": "narration_end", "full_text": str} - 结束时返回完整文本
        """
        if not description:
            return
        
        world_meta = self._get_dm_world_meta()
        location_block = self.world_state.get_location_detail()
        recent_events = self.world_state.recent_events[-6:]
        
        full_text = ""
        system_prompt = ""
        user_payload = {}
        
        try:
            gen = self.narrator_agent.narrate_scene_stream(
                description=description,
                world_meta=world_meta,
                location_detail={"id": self.world_state.get_current_location_id(), "detail": location_block},
                recent_events=recent_events,
                player_input=player_text,
                model=self.narrator_model
            )
            
            for chunk in gen:
                full_text += chunk
                yield {"type": "narration_chunk", "text": chunk}
            
        except StopIteration as e:
            # Generator 返回值
            if e.value:
                full_text, system_prompt, user_payload = e.value
        except Exception:
            pass
        
        # 记录日志
        if full_text:
            self._write_agent_log(
                "dm", "narrator",
                system_prompt=system_prompt or "NARRATOR_RUNTIME_PROMPT",
                user_payload=user_payload or {"description": description},
                response=full_text,
                model=self.narrator_model
            )
            self._log_world_event({"type": "narration", "text": full_text, "timestamp": time.time()})
        
        yield {"type": "narration_end", "full_text": full_text}

    def _generate_npc_line_stream(
        self,
        profile: NPCProfile,
        instruction: str,
        shared_scene: Dict[str, Any],
        player_text: str,
        event_type: str
    ) -> Iterator[Dict[str, Any]]:
        """
        流式生成 NPC 对话。
        
        Yields:
            {"type": "npc_chunk", "name": str, "npc_id": str, "text": str} - 每个 token
            {"type": "npc_line_end", "name": str, "npc_id": str, "full_text": str} - 结束时
        """
        npc_agent = NPCSpeakAgent(self.llm, profile)
        recent_dialogue = [{"name": line.name, "text": line.text} for line in profile.current_dialogue[-5:]]
        private_memory = profile.memory[-10:] if profile.memory else []
        model = DM_FAST_MODEL if event_type != "npc_speak" else DM_DEFAULT_MODEL
        
        full_utterance = ""
        complete_data = None
        
        try:
            for event in npc_agent.speak_stream(
                shared_scene=shared_scene,
                player_input=player_text,
                instruction=instruction,
                recent_dialogue=recent_dialogue,
                private_memory=private_memory,
                model=model
            ):
                if event["type"] == "chunk":
                    full_utterance += event["text"]
                    yield {
                        "type": "npc_chunk",
                        "name": profile.name,
                        "npc_id": profile.npc_id,
                        "text": event["text"]
                    }
                elif event["type"] == "complete":
                    complete_data = event
        except Exception as e:
            self._log_world_event({"type": "npc_error", "who": profile.npc_id, "error": str(e), "timestamp": time.time()})
            return
        
        # 处理完成后的数据
        if complete_data:
            utterance = complete_data.get("utterance", "")
            memory_updates = complete_data.get("memory_updates", [])
            stage_directive = complete_data.get("stage_directive", "stay")
            
            # 记录日志
            self._write_agent_log(
                "npc", profile.npc_id,
                system_prompt=complete_data.get("system_prompt", ""),
                user_payload=complete_data.get("user_payload", {}),
                response=complete_data.get("raw_response", ""),
                model=model
            )
            
            # 更新 NPC 状态
            if memory_updates:
                self.dialogue_platform.append_npc_memory(profile.npc_id, memory_updates)
            
            if utterance:
                self.dialogue_platform.record_npc_line(profile.npc_id, utterance)
                self._log_world_event({"type": event_type, "who": profile.npc_id, "text": utterance, "timestamp": time.time()})
            
            yield {
                "type": "npc_line_end",
                "name": profile.name,
                "npc_id": profile.npc_id,
                "full_text": utterance,
                "stage_directive": stage_directive
            }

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
            "current_dialogue": [{"name": line.name, "text": line.text} for line in profile.current_dialogue],
            "dialogue_history": [{"name": line.name, "text": line.text} for line in profile.dialogue_history],
            "last_summary": summary,
            "updated_at": datetime.utcnow().isoformat()
        }
        runtime_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------------
    # 回合处理
    def process_turn(self, player_text: str) -> Dict[str, Any]:
        self._log_world_event({"type": "player", "text": player_text, "timestamp": time.time()})
        primary_player = self.world_state.players[0] if self.world_state.players else {"player_id": "player", "name": self.player_display_name}
        self.dialogue_platform.record_player_line(primary_player.get("player_id", "player"), primary_player.get("name", self.player_display_name), player_text)

        world_meta = self._get_dm_world_meta()
        location_block = self.dialogue_platform.get_location_detail()
        recent_events = self.world_state.recent_events
        active_npcs_info = self._get_active_npc_brief()
        npc_catalog = self.dialogue_platform.get_npc_catalog()

        dm_response, system_prompt, user_payload = self.dm_agent.decide(
            model=self.dm_model,
            turn_index=self.turn_counter,
            world_meta=world_meta,
            players=self.world_state.players,
            current_location={"id": self.dialogue_platform.current_location, "detail": location_block},
            npc_catalog=npc_catalog,
            active_npcs=active_npcs_info,
            recent_events=recent_events,
            player_input=player_text
        )
        self._write_agent_log(
            "dm",
            "main",
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=dm_response,
            model=self.dm_model
        )

        instructions = self._safe_parse_json(dm_response, scope="dm")
        narration_segments, npc_outputs, debug_events = self._execute_dm_instructions(instructions, player_text)
        narration = "\n\n".join([segment for segment in narration_segments if segment]).strip()
        self.turn_counter += 1

        return {
            "narration": narration,
            "npc_lines": npc_outputs,
            "world_notes": [],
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
            model=DM_DEFAULT_MODEL
        )
        self._write_agent_log(
            "dm",
            "npc_builder",
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=response,
            model=DM_DEFAULT_MODEL
        )
        descriptor = self._safe_parse_json(response, scope="npc_builder")
        return descriptor

    def _execute_dm_instructions(
        self,
        instructions: Any,
        player_text: str
    ) -> tuple[List[str], List[Dict[str, str]], List[Dict[str, str]]]:
        if not isinstance(instructions, list):
            raise RuntimeError("DM 输出必须是 JSON 数组。")
        shared_scene = {
            "location": self.dialogue_platform.get_location_detail(),
            "time_and_weather": self.world_state.get_time_and_weather()
        }
        narrations: List[str] = []
        outputs: List[Dict[str, str]] = []
        debug_events: List[Dict[str, str]] = []
        for entry in instructions:
            if not isinstance(entry, dict):
                self._log_world_event({"type": "dm_instruction_invalid", "payload": entry, "timestamp": time.time()})
                continue
            action = (entry.get("action") or "").strip().lower()
            npc_id = entry.get("npc_id")
            description = (entry.get("description") or "").strip()

            if action == "narration":
                text = self._render_narration(description, player_text)
                if text:
                    narrations.append(text)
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
                self._npc_speak_line(profile, description, shared_scene, player_text, outputs, debug_events, event_type="npc_enter")
                continue

            if action == "speak":
                if not npc_id:
                    self._log_world_event({"type": "npc_action_missing_target", "action": action, "payload": entry, "timestamp": time.time()})
                    continue
                profile = self.dialogue_platform.ensure_profile(npc_id, None)
                if profile.npc_id not in self.world_state.active_npcs:
                    self.dialogue_platform.enter_npc(npc_id=profile.npc_id)
                self._npc_speak_line(profile, description, shared_scene, player_text, outputs, debug_events, event_type="npc_speak")
                continue

            if action == "exit":
                if not npc_id:
                    self._log_world_event({"type": "npc_action_missing_target", "action": action, "payload": entry, "timestamp": time.time()})
                    continue
                profile = self.dialogue_platform.ensure_profile(npc_id, None)
                already_exited = self._npc_speak_line(profile, description, shared_scene, player_text, outputs, debug_events, event_type="npc_exit")
                if not already_exited:
                    summary = description or "DM 指示该角色暂时退场。"
                    self.dialogue_platform.exit_npc(npc_id)
                    self._persist_npc_profile(npc_id, summary=summary)
                    name = self._resolve_npc_display_name(npc_id)
                    debug_events.append({"type": "npc_exit", "text": f"NPC 退场：{name} ({npc_id})"})
                continue

            self._log_world_event({"type": "npc_action_invalid", "action": action, "payload": entry, "timestamp": time.time()})

        return narrations, outputs, debug_events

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
        debug_events.append({"type": "npc_create", "text": f"NPC 创建：{profile.name} ({profile.npc_id})"})
        return profile

    def _npc_speak_line(
        self,
        profile: NPCProfile,
        instruction: str,
        shared_scene: Dict[str, Any],
        player_text: str,
        outputs: List[Dict[str, str]],
        debug_events: List[Dict[str, str]],
        event_type: str = "npc_speak"
    ) -> bool:
        npc_agent = NPCSpeakAgent(self.llm, profile)
        recent_dialogue = [{"name": line.name, "text": line.text} for line in profile.current_dialogue[-3:]]
        npc_response, system_prompt, user_payload = npc_agent.speak(
            shared_scene=shared_scene,
            player_input=player_text,
            instruction=instruction,
            recent_dialogue=recent_dialogue,
            private_memory=profile.memory[-5:],
            model=DM_DEFAULT_MODEL
        )
        self._write_agent_log(
            "npc",
            profile.npc_id,
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=npc_response,
            model=DM_DEFAULT_MODEL
        )
        payload = self._safe_parse_json(npc_response, scope=f"npc:{profile.npc_id}")
        utterance = (payload.get("utterance") or "").strip()
        self.dialogue_platform.append_npc_memory(profile.npc_id, payload.get("memory_updates", []) or [])
        if utterance:
            outputs.append({"speaker": profile.name, "text": utterance})
            self.dialogue_platform.record_npc_line(profile.npc_id, utterance)
            final_event_type = event_type
            if payload.get("stage_directive") == "exit":
                final_event_type = "npc_exit"
            self._log_world_event({"type": final_event_type, "who": profile.npc_id, "text": utterance, "timestamp": time.time()})
        exited = False
        if payload.get("stage_directive") == "exit":
            self.dialogue_platform.exit_npc(profile.npc_id)
            self._persist_npc_profile(profile.npc_id, summary="NPC 主动退场。")
            debug_events.append({"type": "npc_exit", "text": f"NPC 退场：{profile.name} ({profile.npc_id})"})
            exited = True
        return exited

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
        for event in self._transcript_cache:
            kind = event.get("type")
            timestamp = float(event.get("timestamp") or time.time())
            text = (event.get("text") or "").strip()
            if kind == "player" and text:
                entries.append(
                    {
                        "kind": "player",
                        "speaker": self.player_display_name,
                        "text": text,
                        "timestamp": timestamp
                    }
                )
            elif kind in {"dm", "dm_intro", "narration"} and text:
                entries.append({"kind": "dm", "speaker": "DM", "text": text, "timestamp": timestamp})
            elif kind in {"npc", "npc_speak", "npc_enter", "npc_exit"} and text:
                npc_id = event.get("who")
                name = self._resolve_npc_display_name(npc_id)
                entries.append({"kind": "npc", "speaker": name, "text": text, "timestamp": timestamp})
        return entries

    def process_turn_stream(self, player_text: str) -> Iterator[Dict[str, Any]]:
        """
        流式处理回合：保持原始多 Agent 架构，每完成一条指令就发送事件。
        
        流程与 process_turn 完全相同：
        1. DMAgent 使用原始 JSON prompt 输出指令
        2. 解析指令，逐条执行
        3. narration 调用 NarratorAgent
        4. speak 调用 NPCSpeakAgent
        5. 每完成一条指令就 yield 事件
        """
        # 1. 记录玩家输入
        self._log_world_event({"type": "player", "text": player_text, "timestamp": time.time()})
        primary_player = self.world_state.players[0] if self.world_state.players else {"player_id": "player", "name": self.player_display_name}
        self.dialogue_platform.record_player_line(
            primary_player.get("player_id", "player"),
            primary_player.get("name", self.player_display_name),
            player_text
        )
        
        # 2. 准备上下文
        world_meta = self._get_dm_world_meta()
        location_block = self.dialogue_platform.get_location_detail()
        recent_events = self.world_state.recent_events
        active_npcs_info = self._get_active_npc_brief()
        npc_catalog = self.dialogue_platform.get_npc_catalog()
        
        # 3. 调用 DMAgent (同步，使用原始 JSON prompt)
        dm_response, system_prompt, user_payload = self.dm_agent.decide(
            model=self.dm_model,
            turn_index=self.turn_counter,
            world_meta=world_meta,
            players=self.world_state.players,
            current_location={"id": self.dialogue_platform.current_location, "detail": location_block},
            npc_catalog=npc_catalog,
            active_npcs=active_npcs_info,
            recent_events=recent_events,
            player_input=player_text
        )
        self._write_agent_log(
            "dm", "main",
            system_prompt=system_prompt,
            user_payload=user_payload,
            response=dm_response,
            model=self.dm_model
        )
        
        # 4. 解析 DM 指令
        instructions = self._safe_parse_json(dm_response, scope="dm")

        if not isinstance(instructions, list):
            yield {"type": "error", "message": "DM 输出格式错误"}
            return
        
        # 5. 准备共享场景信息
        shared_scene = {
            "location": self.dialogue_platform.get_location_detail(),
            "time_and_weather": self.world_state.get_time_and_weather()
        }
        
        # 6. 逐条执行指令，使用流式方法逐 token 输出
        for entry in instructions:
            if not isinstance(entry, dict):
                continue
            
            action = (entry.get("action") or "").strip().lower()
            npc_id = entry.get("npc_id")
            description = (entry.get("description") or "").strip()

            
            if action == "narration":
                # 使用流式旁白生成
                for event in self._render_narration_stream(description, player_text):
                    yield event
            
            elif action == "create":
                # 创建 NPC
                try:
                    self._handle_create_instruction(npc_id, description, player_text, [])
                except Exception:
                    pass
            
            elif action == "enter":
                if not npc_id:
                    continue
                profile, added = self.dialogue_platform.enter_npc(npc_id=npc_id)
                # 使用流式 NPC 对话生成
                for event in self._generate_npc_line_stream(profile, description, shared_scene, player_text, "npc_enter"):
                    yield event
            
            elif action == "speak":
                if not npc_id:
                    continue
                profile = self.dialogue_platform.ensure_profile(npc_id, None)
                if profile.npc_id not in self.world_state.active_npcs:
                    self.dialogue_platform.enter_npc(npc_id=profile.npc_id)
                # 使用流式 NPC 对话生成
                for event in self._generate_npc_line_stream(profile, description, shared_scene, player_text, "npc_speak"):
                    yield event
            
            elif action == "exit":
                if not npc_id:
                    continue
                profile = self.dialogue_platform.ensure_profile(npc_id, None)
                # 使用流式 NPC 对话生成
                for event in self._generate_npc_line_stream(profile, description, shared_scene, player_text, "npc_exit"):
                    # 检查是否是结束事件，如果是则处理退出逻辑
                    if event.get("type") == "npc_line_end":
                        self.dialogue_platform.exit_npc(npc_id)
                        self._persist_npc_profile(npc_id, summary=description or "DM 指示该角色暂时退场。")
                    yield event
        
        self.turn_counter += 1

    
    def _generate_npc_line_event(
        self,
        profile: NPCProfile,
        instruction: str,
        shared_scene: Dict[str, Any],
        player_text: str,
        event_type: str
    ) -> Optional[Dict[str, Any]]:
        """调用 NPCSpeakAgent 生成 NPC 对话，返回事件字典"""
        npc_agent = NPCSpeakAgent(self.llm, profile)
        try:
            # 获取最近对话和私人记忆
            recent_dialogue = [{"name": line.name, "text": line.text} for line in profile.current_dialogue[-5:]]
            private_memory = profile.memory[-10:] if profile.memory else []
            
            response, system_prompt, user_payload = npc_agent.speak(
                shared_scene=shared_scene,
                player_input=player_text,
                instruction=instruction,
                recent_dialogue=recent_dialogue,
                private_memory=private_memory,
                model=DM_FAST_MODEL if event_type != "npc_speak" else DM_DEFAULT_MODEL
            )
            self._write_agent_log(
                "npc", profile.npc_id,
                system_prompt=system_prompt,
                user_payload=user_payload,
                response=response,
                model=DM_FAST_MODEL if event_type != "npc_speak" else DM_DEFAULT_MODEL
            )
            # 解析 JSON 响应
            text = ""
            try:
                parsed = json.loads(response)
                text = (parsed.get("utterance") or "").strip()
            except json.JSONDecodeError:
                text = response.strip()
            
            if text:
                self.dialogue_platform.record_npc_line(profile.npc_id, text)
                self._log_world_event({"type": event_type, "who": profile.npc_id, "text": text, "timestamp": time.time()})
                return {
                    "type": "npc_line",
                    "name": profile.name,
                    "text": text,
                    "npc_id": profile.npc_id
                }
        except Exception as e:
            self._log_world_event({"type": "npc_error", "who": profile.npc_id, "error": str(e), "timestamp": time.time()})
        return None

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
