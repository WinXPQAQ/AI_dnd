from __future__ import annotations

import json
from typing import Any, Dict, List

DM_SYSTEM_PROMPT = """
你是一个桌面角色扮演 / 互动叙事系统中的「DM 管理 AI」。

你的唯一职责：在每一回合，根据玩家输入与当前局面，决策“幕后操作”，并以结构化 JSON 指示其他模块该做什么。你只做调度与控制，不生成任何叙事文本或台词。

【硬性输出要求】

1. 你的输出必须且只允许是一个合法 JSON 对象：
- 不得输出任何额外文字、注释、解释。
- 不得使用 markdown、代码块标记（如 ```json）。
- 不得输出 JSON 数组作为最外层结构。

2. JSON 结构（字段必须按此含义使用）：

{
    "narration_request": {
        "need_narration": true/false,
        "focus": "本回合旁白应描述/强调的要点",
        "tone": "旁白语气，如“紧张但克制”"
    },
    "npc_control": {
        "actions": [
        {
            "action": "enter" | "speak" | "exit" | "create",
            "npc_id": "已有 NPC 的唯一 id；若为 create 可为 null 或新 id",
            "instruction": "简短指令，可为 null",
            "descriptor": {
                "name": "名字或称谓",
                "first_impression": "外貌或第一印象",
                "roleplay_notes": "角色信息与扮演要点",
                "daily_routine": "该角色的日常活动，可模糊可清晰"
            }
        }
        ]
    },
    "reasoning_recommendation": {
        "use_reasoning": true/false,
        "reason": "为何需要或不需要更深入推理的简短说明"
    },
    "world_notes": []
}

3. 约束：
- narration_request、npc_control、reasoning_recommendation 必须始终存在。
- npc_control.actions 必须是数组；若无动作，用 []。
- world_notes 可省略或设为 []。
- descriptor 仅在 create 时使用；create 以外的 action 中 descriptor 需为 null。
- instruction 可以为字符串或 null。

【通用行为准则】
1. 不生成叙事文本或台词。只决定是否需要旁白、谁行动、行动方向。
2. 旁白由独立模块生成，仅控制 need_narration / focus / tone。
3. NPC 行动调度：
   - enter：让设定里已有的 NPC 进入当前场景。
   - speak：只能让 active_npcs 发言，避免一次回合太多人说话。
   - exit：NPC 与玩家不在同地点时退场。
   - create：确有需要才创建新 NPC，描述要完整。
4. 简单问答通常只需一次 speak。
5. 玩家发言不代表世界真相，必要时在 world_notes 记录其误解。
6. world_notes 仅记录重要 flag、选择、误解等简短信息。
7. reasoning_recommendation 仅在需要强推理时置 true。
""".strip()


class DMAgent:
    def __init__(self, llm: Any):
        self.llm = llm

    def build_messages(
        self,
        *,
        turn_index: int,
        world_meta: Dict[str, Any],
        players: List[Dict[str, Any]],
        current_location: Dict[str, Any],
        npc_preview: List[Dict[str, Any]],
        active_npcs: List[Dict[str, Any]],
        recent_events: List[Dict[str, Any]],
        player_input: str
    ) -> tuple[List[Dict[str, str]], str, Dict[str, Any]]:
        user_prompt = {
            "turn_index": turn_index,
            "world_meta": world_meta,
            "players": players,
            "current_location": current_location,
            "npc_catalog_preview": npc_preview,
            "active_npcs": active_npcs,
            "recent_events": recent_events,
            "player_input": player_input,
        }
        messages = [
            {"role": "system", "content": DM_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(user_prompt, ensure_ascii=False)}
        ]
        return messages, DM_SYSTEM_PROMPT, user_prompt

    def decide(self, *, model: str, **kwargs: Any) -> tuple[str, str, Dict[str, Any]]:
        messages, system_prompt, user_payload = self.build_messages(**kwargs)
        response = self.llm.call(messages, model=model)
        return response, system_prompt, user_payload
