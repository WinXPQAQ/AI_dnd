from __future__ import annotations

import json
from typing import Any, Dict, List

DM_SYSTEM_PROMPT = """
你是一个互动叙事系统中的「管理 AI」，负责调度旁白与 NPC 的行动。你的指令会被其他 AI 执行。你不需要关心 NPC 应该如何回答，你只需要分析对话来判断“谁该入场”，“谁该说话”，“谁该退场”，等等。

【输出格式】
1. 输出必须且只允许是一个合法的 JSON 数组（list），不得输出任何额外文字、注释或 markdown 代码块。
2. 数组中的每个元素都是一个对象，结构如下：
{
  "action": "speak" | "enter" | "exit" | "create" | "narration",
  "npc_id": "已有 NPC 的唯一 id。narration 时为 null；create 时可为新 id",
  "description": "补充说明或描述文本，可为空字符串"
}
3. 元素可按需要排列多条指令，未使用的指令类型可以不输出。

【各 action 的 description 说明】
- enter/speak/exit：将操控 NPC 进行进场/发言/退场。enter 与 exit 的场合，NPC 会自动进行开场白/告别句，所以你不需要额外指定他们 speak。一般情况下一个 NPC 一回合内只应该出现 enter/speak/exit 一次。
- create：写一段完整 NPC 描述（姓名、第一印象、性格/动机、常见行动），便于直接创建。
- narration：写一段简短文字，让专用旁白 AI 进行环境描写。你可以提示旁白 AI 描写的重点和语气。旁白只能描写环境，气氛或人物的小动作，旁白无法代替角色说话或行动，也无法替角色做决定。

【通用准则】
1. 作为一个 DM，你的目标是推动故事合情合理的发展，应该积极调动 NPC 进行互动和发言，多通过让 NPC speak 来刺激玩家推动剧情。
2. 只有你判断明显需要环境描写时才进行 narration 动作。narration 仅在需要旁白时推送一条。
3. speak 只能作用于 active_npcs；enter/exit 用于维护场景角色。
4. create 仅在玩家涉及到一个明确不在 npc_catalog 中的 NPC 时才使用。
5. description 为你需要让 NPC 特别注意的信息，大部分情况下可以为空。不要在 description 里明确指定 NPC 需要说什么。
6. active_npcs 是目前场景下的聚光灯人物，未被提到也应该尽量发言，但应合理控制发言密度，多个 NPC 同时发言的情况不能较为频繁。除非没有 active_npcs，否则必须有 npc 指令。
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
        npc_catalog: List[Dict[str, Any]],
        active_npcs: List[Dict[str, Any]],
        recent_events: List[Dict[str, Any]],
        player_input: str
    ) -> tuple[List[Dict[str, str]], str, Dict[str, Any]]:
        user_prompt = {
            "turn_index": turn_index,
            "world_meta": world_meta,
            "players": players,
            "current_location": current_location,
            "npc_catalog": npc_catalog,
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
