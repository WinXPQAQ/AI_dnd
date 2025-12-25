from __future__ import annotations

import json
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional
import uuid


@dataclass
class DialogueLine:
    name: str
    text: str
    action: str = "line"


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
    dialogue_history: List[DialogueLine] = field(default_factory=list)
    current_dialogue: List[DialogueLine] = field(default_factory=list)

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
            "dialogue_history": [
                {"name": line.name, "text": line.text, "action": line.action}
                for line in self.dialogue_history
            ],
            "current_dialogue": [
                {"name": line.name, "text": line.text, "action": line.action}
                for line in self.current_dialogue
            ],
        }


@dataclass
class WorldState:
    world_profile: Dict[str, Any] = field(default_factory=dict)
    current_scene: Dict[str, Any] = field(default_factory=dict)
    players: List[Dict[str, Any]] = field(default_factory=list)
    npc_profiles: Dict[str, NPCProfile] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.set_world_profile(self.world_profile or {})
        self.set_players(self.players or [])
        self._assign_scene(self.current_scene or {})

    # ------------------------------------------------------------------
    # Properties
    @property
    def time(self) -> str:
        return self.current_scene.get("time", "")

    @time.setter
    def time(self, value: str) -> None:
        self.current_scene["time"] = value or ""

    @property
    def weather(self) -> str:
        return self.current_scene.get("weather", "")

    @weather.setter
    def weather(self, value: str) -> None:
        self.current_scene["weather"] = value or ""

    @property
    def active_npcs(self) -> List[str]:
        return self.current_scene.setdefault("active_npcs", [])

    @active_npcs.setter
    def active_npcs(self, value: List[str]) -> None:
        self.current_scene["active_npcs"] = list(value or [])

    @property
    def dialogue_log(self) -> List[Dict[str, Any]]:
        return self.current_scene.setdefault("dialogue_log", [])

    @dialogue_log.setter
    def dialogue_log(self, entries: List[Dict[str, Any]]) -> None:
        self.current_scene["dialogue_log"] = list(entries or [])

    # ------------------------------------------------------------------
    # Factory
    @classmethod
    def from_seed(
        cls,
        story_seed: Dict[str, Any],
        npc_catalog: Dict[str, NPCProfile],
        players: List[Dict[str, Any]],
    ) -> "WorldState":
        world_meta = deepcopy(story_seed.get("world_meta", {}) or {})
        opening = deepcopy((world_meta.get("opening") or {}))
        locations_seed = deepcopy(story_seed.get("locations", {}) or {})

        npc_profiles_snapshot: Dict[str, Dict[str, Any]] = {}
        for npc_id, profile in npc_catalog.items():
            npc_profiles_snapshot[npc_id] = {
                "npc_id": npc_id,
                "name": profile.name,
                "first_impression": profile.first_impression,
                "roleplay_notes": profile.roleplay_notes,
                "daily_routine": profile.daily_routine,
                "source": profile.source,
                "dm_instruction": profile.dm_instruction,
                "key_information": list(profile.key_information),
            }

        world_profile = {
            "title": world_meta.get("title", ""),
            "campaign_id": world_meta.get("campaign_id", ""),
            "player_party_context": world_meta.get("player_party_context", ""),
            "dm_background": world_meta.get("dm_background", []),
            "locations_profiles": locations_seed,
            "npc_profiles": npc_profiles_snapshot,
        }

        npc_profiles_state = cls._clone_npc_catalog(npc_catalog)
        instance = cls(world_profile=world_profile, npc_profiles=npc_profiles_state)
        instance.set_players(players)
        instance.set_current_scene(
            time=opening.get("time"),
            weather=opening.get("weather"),
            location_id=opening.get("location"),
            npc_ids=opening.get("npcs"),
        )
        return instance

    # ------------------------------------------------------------------
    # Setters
    def set_world_profile(self, profile: Dict[str, Any]) -> None:
        payload = deepcopy(profile or {})
        payload.setdefault("title", "")
        payload.setdefault("campaign_id", "")
        payload.setdefault("player_party_context", "")
        payload.setdefault("dm_background", [])
        payload.setdefault("locations_profiles", {})
        payload.setdefault("npc_profiles", payload.get("npc_profiles", {}))
        self.world_profile = payload

    def set_players(self, players: List[Dict[str, Any]]) -> None:
        sanitized: List[Dict[str, Any]] = []
        for card in players or []:
            player_id = card.get("character_id") or card.get("id") or card.get("name", "")
            sanitized.append(
                {
                    "player_id": player_id,
                    "name": card.get("name", ""),
                    "class": card.get("class", ""),
                    "alignment": card.get("alignment", ""),
                    "concept_summary": card.get("concept_summary", ""),
                }
            )
        self.players = sanitized

    def set_current_scene(
        self,
        *,
        time: Optional[str] = None,
        weather: Optional[str] = None,
        location_id: Optional[str] = None,
        npc_ids: Optional[List[str]] = None,
        dialogue_log: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        previous = self.current_scene or {}
        resolved_time = time if time is not None else previous.get("time", "")
        resolved_weather = weather if weather is not None else previous.get("weather", "")
        resolved_location = location_id or previous.get("location", {}).get("id")
        if not resolved_location:
            locations_profiles = self.world_profile.get("locations_profiles", {}) or {}
            resolved_location = next(iter(locations_profiles.keys()), "village_square")

        location_detail = self._compose_location_detail_static(self.world_profile, resolved_location)
        default_npc_ids = list(
            self.world_profile.get("locations_profiles", {}).get(resolved_location, {}).get("npcs", [])
        )
        fallback_npcs = previous.get("active_npcs") or default_npc_ids
        resolved_active = list(dict.fromkeys(npc_ids if npc_ids is not None else fallback_npcs))

        location_npc_ids = list(dict.fromkeys(default_npc_ids + resolved_active))
        location_npcs: List[Dict[str, Any]] = []
        for npc_id in location_npc_ids:
            profile = self.npc_profiles.get(npc_id)
            if not profile:
                continue
            location_npcs.append(self._serialize_npc_view(profile))

        log_entries = [deepcopy(entry) for entry in (dialogue_log if dialogue_log is not None else previous.get("dialogue_log", []))]

        new_scene = {
            "time": resolved_time or "",
            "weather": resolved_weather or "",
            "location": location_detail,
            "location_npcs": location_npcs,
            "active_npcs": resolved_active,
            "dialogue_log": log_entries,
        }
        self._assign_scene(new_scene)

    def set_current_location(self, location_id: str) -> None:
        location_id = location_id or self.current_location_id
        location_detail = self._compose_location_detail_static(self.world_profile, location_id)
        self.current_scene["location"] = location_detail

    # ------------------------------------------------------------------
    # Serialization helpers
    @staticmethod
    def load_seed(path: Path) -> Dict[str, Any]:
        return json.loads(Path(path).read_text(encoding="utf-8"))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "world_profile": deepcopy(self.world_profile),
            "current_scene": deepcopy(self.current_scene),
            "players": deepcopy(self.players),
        }

    def dump_full_state(self) -> Dict[str, Any]:
        return self.to_dict()

    def get_dm_data(self) -> Dict[str, Any]:
        snapshot = self.to_dict()
        npc_profiles = snapshot["world_profile"].get("npc_profiles", {})
        for payload in npc_profiles.values():
            payload.pop("roleplay_notes", None)
            payload.pop("key_information", None)
        return snapshot

    # ------------------------------------------------------------------
    # Access helpers
    @property
    def current_location_id(self) -> str:
        return self.current_scene.get("location", {}).get("id", "") or ""

    def get_current_location_id(self) -> str:
        return self.current_location_id

    def get_location_detail(self, location_id: Optional[str] = None) -> Dict[str, Any]:
        loc_id = location_id or self.current_location_id
        location = self.current_scene.get("location")
        if location and (not loc_id or location.get("id") == loc_id):
            return deepcopy(location)
        detail = self._compose_location_detail_static(self.world_profile, loc_id)
        return deepcopy(detail)

    def get_time_and_weather(self) -> str:
        segments = [segment.strip() for segment in [self.time, self.weather] if segment and segment.strip()]
        return "，".join(segments)

    def append_dialogue_entry(self, entry: Dict[str, Any]) -> None:
        if not entry:
            return
        name = str(entry.get("name") or "").strip()
        text = str(entry.get("text") or "")
        action = (entry.get("action") or "line").strip() or "line"
        record: Dict[str, Any] = {"name": name, "text": text, "action": action}
        speaker_id = entry.get("speaker_id") or entry.get("npc_id") or entry.get("who")
        if speaker_id:
            record["speaker_id"] = str(speaker_id)
        self.dialogue_log.append(record)

    # NPC helpers (unchanged)
    def get_npc_profile(self, npc_id: Optional[str] = None, descriptor: Optional[Dict[str, Any]] = None) -> NPCProfile:
        if npc_id:
            profile = self.npc_profiles.get(npc_id)
            if profile:
                return profile
            if descriptor:
                profile = NPCProfile(
                    npc_id=npc_id,
                    name=descriptor.get("name", npc_id),
                    first_impression=descriptor.get("first_impression", ""),
                    roleplay_notes=descriptor.get("roleplay_notes", ""),
                    daily_routine=descriptor.get("daily_routine", ""),
                    source=descriptor.get("source", "generated"),
                    dm_instruction=descriptor.get("dm_instruction", ""),
                    key_information=descriptor.get("key_information", []) or []
                )
                self.npc_profiles[npc_id] = profile
                return profile
            raise ValueError(f"NPC {npc_id} 不存在且未提供 descriptor。")
        if descriptor:
            npc_id = descriptor.get("npc_id")
            if not npc_id:
                npc_id = descriptor.get("name") or f"npc_{uuid.uuid4().hex[:8]}"
            profile = NPCProfile(
                npc_id=npc_id,
                name=descriptor.get("name", npc_id),
                first_impression=descriptor.get("first_impression", ""),
                roleplay_notes=descriptor.get("roleplay_notes", ""),
                daily_routine=descriptor.get("daily_routine", ""),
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

    def get_active_npcs_snapshot(self, active_ids: Optional[List[str]] = None, memory_tail: int = 6) -> List[Dict[str, Any]]:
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
                        {"name": line.name, "text": line.text, "action": line.action}
                        for line in profile.current_dialogue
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
            DialogueLine(
                name=entry.get("name", ""),
                text=entry.get("text", ""),
                action=entry.get("action", "line")
            )
            if isinstance(entry, dict)
            else DialogueLine(name=str(entry[0]), text=str(entry[1]))
            for entry in saved_state.get("dialogue_history", [])
        ]
        profile.current_dialogue = [
            DialogueLine(
                name=entry.get("name", ""),
                text=entry.get("text", ""),
                action=entry.get("action", "line")
            )
            if isinstance(entry, dict)
            else DialogueLine(name=str(entry[0]), text=str(entry[1]))
            for entry in saved_state.get("current_dialogue", [])
        ]

    # ------------------------------------------------------------------
    # Internal helpers
    @staticmethod
    @staticmethod
    def _clone_npc_catalog(npc_catalog: Dict[str, NPCProfile]) -> Dict[str, NPCProfile]:
        clone: Dict[str, NPCProfile] = {}
        for npc_id, profile in npc_catalog.items():
            clone[npc_id] = NPCProfile(
                npc_id=npc_id,
                name=profile.name,
                first_impression=profile.first_impression,
                roleplay_notes=profile.roleplay_notes,
                daily_routine=profile.daily_routine,
                source=profile.source,
                dm_instruction=profile.dm_instruction,
                key_information=list(profile.key_information)
            )
        return clone

    def _assign_scene(self, scene: Dict[str, Any]) -> None:
        payload = deepcopy(scene or {})
        payload.setdefault("time", "")
        payload.setdefault("weather", "")
        payload.setdefault("location", {"id": "", "name": "", "description": "", "connections": []})
        payload.setdefault("location_npcs", [])
        payload.setdefault("active_npcs", [])
        payload.setdefault("dialogue_log", [])
        self.current_scene = payload

    @staticmethod
    def _compose_location_detail_static(world_profile: Dict[str, Any], location_id: str) -> Dict[str, Any]:
        locations = world_profile.get("locations_profiles", {}) or {}
        payload = locations.get(location_id, {}) or {}
        connections: List[Dict[str, Any]] = []
        for conn_id in payload.get("connections", []):
            target = locations.get(conn_id, {})
            connections.append({"id": conn_id, "name": target.get("name", conn_id)})
        return {
            "id": location_id,
            "name": payload.get("name", location_id),
            "description": payload.get("description", ""),
            "connections": connections,
        }

    @staticmethod
    def _serialize_npc_view(profile: NPCProfile) -> Dict[str, Any]:
        return {
            "npc_id": profile.npc_id,
            "name": profile.name,
            "first_impression": profile.first_impression,
            "roleplay_notes": profile.roleplay_notes,
            "daily_routine": profile.daily_routine,
            "source": profile.source,
            "dm_instruction": profile.dm_instruction,
        }
