from __future__ import annotations

from typing import Callable, Dict, List, Optional, Any

from world_state import DialogueLine, NPCProfile, WorldState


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

    def _fanout_dialogue(
        self,
        speaker: str,
        text: str,
        action: str,
        *,
        speaker_id: Optional[str] = None,
        include_memory: bool = True
    ) -> None:
        content = text or ""
        entry = {"name": speaker, "text": content, "action": action}
        if speaker_id:
            entry["speaker_id"] = speaker_id
        self.world_state.append_dialogue_entry(entry)
        for npc_id in list(self.world_state.active_npcs):
            profile = self._ensure_profile(npc_id, None)
            profile.current_dialogue.append(DialogueLine(name=speaker, text=content, action=action))
            if not include_memory:
                continue
            if action != "narration":
                self.world_state.append_memory(npc_id, [f"{speaker}：{content}"])
            else:
                self.world_state.append_memory(npc_id, [f"旁白：{content}"])

    def record_player_line(self, player_id: str, player_name: str, text: str) -> DialogueLine:
        line = DialogueLine(name=player_name, text=text, action="player")
        self.transcript.append(line)
        self._fanout_dialogue(line.name, line.text, line.action, speaker_id=player_id or "player")
        return line

    def record_npc_line(self, npc_id: str, text: str) -> DialogueLine:
        profile = self._ensure_profile(npc_id, None)
        line = DialogueLine(name=profile.name, text=text, action="line")
        self.transcript.append(line)
        self._fanout_dialogue(line.name, line.text, line.action, speaker_id=profile.npc_id)
        return line

    def record_narration_line(self, text: str) -> None:
        snippet = (text or "").strip()
        if not snippet:
            return
        self._fanout_dialogue("DM", snippet, "narration", speaker_id="dm")

    def record_stage_direction(self, npc_id: str, text: str, *, action: str) -> None:
        payload = (text or "")
        profile = self._ensure_profile(npc_id, None)
        display_text = payload.strip()
        if not display_text:
            display_text = f"[{action}]"
        formatted = f"{profile.name}：{display_text}"
        self._fanout_dialogue(profile.name, payload, action, speaker_id=profile.npc_id, include_memory=False)
        targets = set(self.world_state.active_npcs) or set()
        targets.add(npc_id)
        for target in targets:
            self.world_state.append_memory(target, [formatted])

    def append_npc_memory(self, npc_id: str, notes: List[str]) -> None:
        self.world_state.append_memory(npc_id, notes)

    def finalize_npc_dialogue(self, npc_id: str) -> None:
        self.world_state.finalize_npc_dialogue(npc_id)

    def get_active_npcs_snapshot(self, memory_tail: int = 6) -> List[Dict[str, Any]]:
        return self.world_state.get_active_npcs_snapshot(memory_tail=memory_tail)

    def get_npc_catalog(self) -> List[Dict[str, Any]]:
        return self.world_state.get_npc_catalog()

    def get_location_detail(self, location_id: Optional[str] = None) -> Dict[str, Any]:
        return self.world_state.get_location_detail(location_id)

    def ensure_profile(self, npc_id: Optional[str], descriptor: Optional[Dict[str, Any]] = None) -> NPCProfile:
        return self._ensure_profile(npc_id, descriptor)
