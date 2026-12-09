from __future__ import annotations

import json
from typing import Any, Dict, List, TYPE_CHECKING

from .npc_speak_agent import NPC_SYSTEM_PROMPT_TEMPLATE

if TYPE_CHECKING:
    from world_state import NPCProfile

NPC_WILLING_PROMPT_TEMPLATE = """
你将完整扮演 NPC「{name}」（ID: {npc_id}）。
第一印象：{first_impression}
角色描述提示：{roleplay_notes}

根据当前场景信息与玩家发言，判断该角色此刻是否应该参与对话。
输出请仅用一个单词：true 或 false。不要输出其它文字。

- 如果输出为 true，角色会再思考应该说什么或如何行动。在角色直接参与对话或像是被提到时为 true。
- 如果输出为 false，角色会在这一轮对话中完全不出现。在角色未被提到且没有动机参与对话时为 false。
- 想要推动事件发展的角色更愿意说话(true)，反之可能更想保持沉默(false)。
- 当角色被明确提到时，一定为 true，即便他可能不会说话（也会输出角色的表现）
- recent_dialogue 是该角色最近的台词，private_memory 为角色私密记忆。
""".strip()


class NPCSpeakWillingAgent:
    def __init__(self, llm: Any, profile: "NPCProfile"):
        self.llm = llm
        self.profile = profile

    def decide(
        self,
        *,
        shared_scene: Dict[str, Any],
        player_input: str,
        recent_dialogue: List[Dict[str, str]],
        private_memory: List[str],
        model: str
    ) -> tuple[str, str, Dict[str, Any]]:
        system_prompt = NPC_WILLING_PROMPT_TEMPLATE.format(
            name=self.profile.name,
            npc_id=self.profile.npc_id,
            first_impression=self.profile.first_impression,
            roleplay_notes=self.profile.roleplay_notes
        )
        user_payload = {
            "scene": shared_scene,
            "player_input": player_input,
            "npc_recent_dialogue": recent_dialogue,
            "npc_private_memory": private_memory,
            "check_type": "npc_speak_willing"
        }
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}
        ]
        response = self.llm.call(messages, model=model)
        return response, system_prompt, user_payload

    def speak_stream(
        self,
        *,
        shared_scene: Dict[str, Any],
        player_input: str,
        instruction: str,
        recent_dialogue: List[Dict[str, str]],
        private_memory: List[str],
        model: str
    ):
        """
        流式生成 NPC 对话（兼容旧版接口）。
        """
        if self.profile.key_information:
            key_info = " ".join(f"[{item}]" for item in self.profile.key_information)
        else:
            key_info = "（暂无特别标注的关键信息）"

        system_prompt = NPC_SYSTEM_PROMPT_TEMPLATE.format(
            name=self.profile.name,
            npc_id=self.profile.npc_id,
            first_impression=self.profile.first_impression,
            roleplay_notes=self.profile.roleplay_notes,
            key_info=key_info
        )
        user_payload = {
            "scene": shared_scene,
            "player_input": player_input,
            "dm_instruction": instruction,
            "npc_recent_dialogue": recent_dialogue,
            "npc_private_memory": private_memory
        }
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}
        ]

        full_response = ""
        in_utterance = False
        utterance_buffer = ""

        for chunk in self.llm.call_stream(messages, model=model):
            full_response += chunk
            if not in_utterance and '"utterance"' in full_response:
                idx = full_response.find('"utterance"')
                after_key = full_response[idx + len('"utterance"'):]
                colon_idx = after_key.find(':')
                if colon_idx != -1:
                    after_colon = after_key[colon_idx + 1:].lstrip()
                    if after_colon.startswith('"'):
                        in_utterance = True
                        start_idx = full_response.find('"', idx + len('"utterance"')) + 1
                        utterance_buffer = full_response[start_idx:]
            if in_utterance:
                try:
                    cleaned = json.loads(f'"{utterance_buffer}"')
                    if cleaned:
                        yield {"type": "chunk", "text": cleaned}
                except json.JSONDecodeError:
                    pass

        cleaned_response = full_response.strip()
        if cleaned_response.startswith("```"):
            lines = cleaned_response.splitlines()
            if len(lines) >= 2:
                lines = lines[1:]
                while lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                cleaned_response = "\n".join(lines).strip()

        try:
            parsed = json.loads(cleaned_response)
            yield {
                "type": "complete",
                "utterance": parsed.get("utterance", ""),
                "memory_updates": parsed.get("memory_updates", []),
                "stage_directive": parsed.get("stage_directive", "stay"),
                "raw_response": full_response,
                "system_prompt": system_prompt,
                "user_payload": user_payload
            }
        except json.JSONDecodeError:
            yield {
                "type": "complete",
                "utterance": cleaned_response,
                "memory_updates": [],
                "stage_directive": "stay",
                "raw_response": full_response,
                "system_prompt": system_prompt,
                "user_payload": user_payload
            }
