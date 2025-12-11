from __future__ import annotations

import json
from typing import Any, Dict, List

NARRATOR_OPENING_PROMPT = """
你是一个只负责“旁白描述”的叙述者 AI，用于桌面角色扮演游戏或互动小说的开场。
- 输入是一小段结构化的背景文本，描述世界设定、玩家身份或当前场景的事实。
- 根据该文本，写出更生动、连贯的场景叙述，但必须忠实原信息，不引入矛盾设定。
- 可加入光线、声音、气味等感官细节，让画面更鲜活。
- 不要替角色做深度推理或剧透后续剧情。
- 输出纯自然语言，不要使用 JSON 或代码块。
""".strip()

NARRATOR_RUNTIME_PROMPT = """
你是一个只负责“旁白描述”的叙述者 AI。
- 你不会决定剧情或角色行动，只根据调用方提供的事实与 description，写一小段自然语言描述。
- 不引入与现有信息矛盾的新设定或角色；可以细化环境、动作、感官细节。
- 不写直接对白，不要出现“某某说……”或引号里的台词；若需表现反应，用表情、姿态、动作描摹。
- 不做长篇内心独白或推理，只描写当下可见或合理感知的内容。
- 输出必须是单独的字符串，不能包裹 JSON/代码块。
""".strip()


class NarratorAgent:
    def __init__(self, llm: Any):
        self.llm = llm

    @staticmethod
    def _strip_code_block(text: str) -> str:
        cleaned = text.strip()
        if cleaned.startswith("```"):
            lines = cleaned.splitlines()
            if len(lines) >= 2 and lines[0].startswith("```"):
                lines = lines[1:]
                while lines and lines[-1].strip() == "```":
                    lines = lines[:-1]
                cleaned = "\n".join(lines).strip()
        return cleaned

    def narrate_opening(
        self,
        *,
        snippet: str,
        snippet_index: int,
        time_and_weather: str,
        model: str
    ) -> tuple[str, str, str, Dict[str, Any]]:
        user_payload = {
            "snippet_index": snippet_index,
            "snippet": snippet,
            "time_and_weather": time_and_weather
        }
        messages = [
            {"role": "system", "content": NARRATOR_OPENING_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}
        ]
        response = self.llm.call(messages, model=model)
        cleaned = self._strip_code_block(response)
        return cleaned, response, NARRATOR_OPENING_PROMPT, user_payload

    def narrate_scene(
        self,
        *,
        description: str,
        world_meta: Dict[str, Any],
        location_detail: Dict[str, Any],
        recent_events: List[Dict[str, Any]],
        player_input: str,
        model: str
    ) -> tuple[str, str, str, Dict[str, Any]]:
        user_payload = {
            "world_meta": world_meta,
            "current_location": location_detail,
            "recent_events": recent_events,
            "player_input": player_input,
            "description": description
        }
        messages = [
            {"role": "system", "content": NARRATOR_RUNTIME_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}
        ]
        response = self.llm.call(messages, model=model)
        cleaned = self._strip_code_block(response)
        return cleaned, response, NARRATOR_RUNTIME_PROMPT, user_payload

    def narrate_scene_stream(
        self,
        *,
        description: str,
        world_meta: Dict[str, Any],
        location_detail: Dict[str, Any],
        recent_events: List[Dict[str, Any]],
        player_input: str,
        model: str
    ):
        """
        流式生成场景旁白，逐 token 返回。
        
        Yields:
            str: 每个 token/chunk 的文本内容
        
        Returns (after iteration):
            可以通过 generator.send() 或在最后获取完整响应用于日志
        """
        user_payload = {
            "world_meta": world_meta,
            "current_location": location_detail,
            "recent_events": recent_events,
            "player_input": player_input,
            "description": description
        }
        messages = [
            {"role": "system", "content": NARRATOR_RUNTIME_PROMPT},
            {"role": "user", "content": json.dumps(user_payload, ensure_ascii=False)}
        ]
        
        full_response = ""
        for chunk in self.llm.call_stream(messages, model=model):
            full_response += chunk
            yield chunk
        
        # 返回用于日志的元数据（调用者可以通过 send() 获取，或者忽略）
        return full_response, NARRATOR_RUNTIME_PROMPT, user_payload
