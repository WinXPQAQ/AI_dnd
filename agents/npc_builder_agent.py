from __future__ import annotations

import json
from typing import Any, Dict

NPC_BUILDER_SYSTEM_PROMPT = """
你负责根据给定的世界背景或需求，构造一个新的 NPC 描述。
- 输入会提供地点、需求或灵感。
- 输出一个 JSON 对象，包含以下字段（全部为字符串）：
  {
    "name": "...",
    "first_impression": "...",
    "roleplay_notes": "...",
    "daily_routine": "...",
    "dm_instruction": "..."
  }
- 如果输入中已有部分字段，可在输出中补全剩余字段，保证该 NPC 描述可直接使用。
""".strip()


class NPCBuilderAgent:
    def __init__(self, llm: Any):
        self.llm = llm

    def build_descriptor(
        self,
        *,
        context: Dict[str, Any],
        model: str
    ) -> tuple[str, str, Dict[str, Any]]:
        messages = [
            {"role": "system", "content": NPC_BUILDER_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(context, ensure_ascii=False)}
        ]
        response = self.llm.call(messages, model=model)
        return response, NPC_BUILDER_SYSTEM_PROMPT, context
