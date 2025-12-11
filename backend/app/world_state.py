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
    current_location_id: str = "village_square"
    world_meta: Dict[str, Any] = field(default_factory=dict)
    location_templates: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    active_npcs: List[str] = field(default_factory=list)
    dialogue_log: List[Dict[str, Any]] = field(default_factory=list)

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

    def get_current_location_id(self) -> str:
        return self.current_location_id

    def set_current_location(self, location_id: str) -> None:
        if location_id:
            self.current_location_id = location_id

    def get_location_detail(self, location_id: Optional[str] = None) -> Dict[str, Any]:
        loc_id = location_id or self.current_location_id
        return deepcopy(self.location_templates.get(loc_id, {}))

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
