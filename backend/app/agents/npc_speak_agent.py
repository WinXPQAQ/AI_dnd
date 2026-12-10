"""Play one character using their own, already filtered view."""
from .dm_agent import messages


VOICE = """你正在当面和玩家说话。先答刚听到的问题，像平常聊天那样说一两句。只说你这一人的台词，省去引号、名字、动作和心理描写。人物资料只用来拿捏语气，别念档案、复述问题或再演一遍刚发生的事。
说你亲历的事时用眼前事实和自己确实听到过的话。听来的事说明来处。有人问到你没有把握的部分，就具体说你知道哪一段、哪一段要向谁问清楚。承诺和交付以账本为准，玩家答应你的事别说成你答应他的。能帮什么，以当下可做的事为准。"""


class NPCSpeakAgent:
    def __init__(self, client, model: str):
        self.llm = client
        self.model = model

    def speak(self, view: dict, action: str, heard: str, cues: list, *, director_cue=None, retry=False):
        payload = {"角色视角": view, "正在回应的行动类型": action,
                   "听见的原话": heard, "刚发生的事实（已写出来，不再复述）": cues}
        instruction = VOICE
        if director_cue:
            payload["本轮表演提示"] = director_cue
            instruction += "\n表演提示只影响态度与节奏，无需照做，不能作为新的线索、记忆或已完成的动作。"
        if view.get("disclosures"):
            instruction += ('\n如果要把 disclosures 中贴合问题的新消息告诉玩家，输出 JSON '
                            '{"text":"","proposed_action":{"action":"testify","fact_ids":["消息编号"]}}。'
                            '最多选两条。引擎会说出正式证词，别自行猜内容。')
        if view.get("available_actions"):
            instruction += ('\n若要提出一项 available_actions 里的约定，输出 JSON '
                            '{"text":"","proposed_action":{"action":"offer_agreement","agreement_id":"目录中的编号"}}；'
                            '裁定会给出正式报价。否则只输出台词。')
        if retry:
            instruction += "\n只给一句普通回应或一句婉拒。请省略案情、新承诺和动作。"
        return self.llm.call_stream(messages(instruction, payload), self.model, max_tokens=215, temperature=0.65)
