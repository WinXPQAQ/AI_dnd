from __future__ import annotations

import json
from typing import Any, Dict, List, TYPE_CHECKING

if TYPE_CHECKING:
    from world_state import NPCProfile

NPC_SYSTEM_PROMPT_TEMPLATE = """
你将完整扮演 NPC「{name}」（ID: {npc_id}）。
第一印象：{first_impression}
角色描述提示：{roleplay_notes}
该角色目前掌握或在设定中标记的关键信息：{key_info}
- 语气必须符合角色设定，不要额外添加花哨词句。
- 如果存在 description，它会直接显示并用于说明你刚刚如何登场或即将退场，说话时要与这段描述自然衔接。
- 如果存在 roleplay_note，你需要遵循它给出的心理和交互倾向。
- 玩家发言不代表世界真相，矛盾的情况下可视作误解或谣言。
- 需要表达角色神态时，你可以用()来表达动作或语气，但不要过度使用。
输出：直接返回角色的对白文本，不要包裹 JSON，也不要额外说明。
""".strip()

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


class NPCSpeakAgent:
    def __init__(self, llm: Any, profile: "NPCProfile"):
        self.llm = llm
        self.profile = profile

    def speak(
        self,
        *,
        shared_scene: Dict[str, Any],
        player_input: str,
        instruction: str,
        recent_dialogue: List[Dict[str, str]],
        private_memory: List[str],
        roleplay_note: str,
        model: str
    ) -> tuple[str, str, Dict[str, Any]]:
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
            "description": instruction,
            "roleplay_note": roleplay_note,
            "npc_recent_dialogue": recent_dialogue,
            "npc_private_memory": private_memory
        }
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}
        ]
        response = self.llm.call(messages, model=model)
        cleaned = response.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2 and lines[0].startswith("```"):
                lines = lines[1:]
                while lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                cleaned = "\n".join(lines).strip()
        return cleaned, system_prompt, user_payload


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
        流式生成 NPC 对话。
        
        由于 NPC 输出是 JSON 格式 {"utterance": "...", "memory_updates": [...], "stage_directive": "..."}
        我们需要流式收集并尝试提取 utterance 字段。
        
        策略：检测 "utterance" 字段开始后，流式输出对话内容。
        
        Yields:
            dict: {"type": "chunk", "text": str} 或 {"type": "complete", "utterance": str, "memory_updates": list, "stage_directive": str}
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
        escape_next = False
        
        for chunk in self.llm.call_stream(messages, model=model):
            full_response += chunk
            
            # 简单的流式 JSON 解析：查找 "utterance": " 之后的内容
            for char in chunk:
                if not in_utterance:
                    # 检测是否进入 utterance 字段
                    if '"utterance"' in full_response and not in_utterance:
                        # 找到 utterance 字段开始位置
                        idx = full_response.find('"utterance"')
                        after_key = full_response[idx + len('"utterance"'):]
                        # 跳过 : 和空格，找到字符串开始的 "
                        colon_idx = after_key.find(':')
                        if colon_idx != -1:
                            after_colon = after_key[colon_idx + 1:].lstrip()
                            if after_colon.startswith('"'):
                                in_utterance = True
                                # 从第一个 " 之后开始
                                start_idx = full_response.find('"utterance"') + len('"utterance"')
                                start_idx = full_response.find(':', start_idx) + 1
                                start_idx = full_response.find('"', start_idx) + 1
                                utterance_buffer = full_response[start_idx:]
                else:
                    # 已在 utterance 中，追加字符
                    pass
            
            # 如果在 utterance 中，尝试流式输出
            if in_utterance:
                # 重新计算 utterance 内容
                idx = full_response.find('"utterance"')
                after_key = full_response[idx + len('"utterance"'):]
                colon_idx = after_key.find(':')
                after_colon = after_key[colon_idx + 1:].lstrip()
                if after_colon.startswith('"'):
                    # 提取从 " 开始到结束的内容
                    content_start = 1  # skip first "
                    content = after_colon[content_start:]
                    
                    # 检查是否遇到未转义的结束 "
                    result = ""
                    i = 0
                    while i < len(content):
                        if content[i] == '\\' and i + 1 < len(content):
                            # 转义字符
                            result += content[i:i+2]
                            i += 2
                        elif content[i] == '"':
                            # 结束
                            break
                        else:
                            result += content[i]
                            i += 1
                    
                    # 输出新增的部分
                    if len(result) > len(utterance_buffer):
                        new_content = result[len(utterance_buffer):]
                        utterance_buffer = result
                        # 处理转义字符
                        try:
                            decoded = json.loads(f'"{new_content}"')
                            if decoded:
                                yield {"type": "chunk", "text": decoded}
                        except json.JSONDecodeError:
                            pass
        
        # 最终解析完整 JSON
        try:
            # 清理可能的 markdown 包装
            cleaned = full_response.strip()
            if cleaned.startswith("```"):
                lines = cleaned.splitlines()
                if len(lines) >= 2:
                    lines = lines[1:]
                    while lines and lines[-1].strip() == "```":
                        lines = lines[:-1]
                    cleaned = "\n".join(lines).strip()
            
            parsed = json.loads(cleaned)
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
            # 回退：直接返回原始响应
            yield {
                "type": "complete",
                "utterance": full_response.strip(),
                "memory_updates": [],
                "stage_directive": "stay",
                "raw_response": full_response,
                "system_prompt": system_prompt,
                "user_payload": user_payload
            }
