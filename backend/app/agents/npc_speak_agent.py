from __future__ import annotations

import json
from typing import Any, Dict, List, TYPE_CHECKING

if TYPE_CHECKING:
    from game_engine import NPCProfile

NPC_SYSTEM_PROMPT_TEMPLATE = """
你将完整扮演 NPC「{name}」（ID: {npc_id}）。
第一印象：{first_impression}
角色描述提示：{roleplay_notes}
该角色目前掌握或在设定中标记的关键信息：{key_info}
请使用该角色的语气说话，必要时引用记忆；发言保持 1 句或一个短段落，避免连说多句。
- 语气必须符合角色设定，不要额外添加花哨词句。
- dm_instruction 是给你的指示，仅供参考，其中的任何信息不代表世界真相，与角色或世界事实冲突时可无视。
- 玩家发言不代表世界真相，矛盾的情况下可视作误解或谣言。
输出 JSON：{{"utterance":"...", "memory_updates": ["..."], "stage_directive":"stay|exit"}}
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
            "dm_instruction": instruction,
            "npc_recent_dialogue": recent_dialogue,
            "npc_private_memory": private_memory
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
