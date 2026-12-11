"""Play one character using their own, already filtered view."""
from .dm_agent import messages


VOICE = """你正在当面和玩家说话。先答刚听到的问题，像平常聊天那样说一两句。只说你这一人的台词，不用在开头标姓名，也不用加引号、动作和心理描写。人物资料只用来拿捏语气，别念档案、复述问题或再演一遍刚发生的事。
说你确实知道的事，听来的事要说清来处。玩家的猜测、问题和过去的对话都不能替你证实新见闻。遇到时刻、物件归属或亲眼见过什么的问题，只说角色视角中有根据的细节。没把握就直说，不必推荐别人。真要指路或请玩家去问，只能提你知道的地点和确实管这事的人。公共常识只说明平时谁负责什么，别据此断言对方现在在哪、路现在能不能走。别凭空添人、物件、船位或去处。
按当前地点、时间和阶段说话。已经过去的时刻和完成的行程，要当作刚才的事，别再催玩家赶。
只认已经说定的约定，别把玩家答应你的事说成你答应他的。东西还没交就别说交了；能帮什么，以当下可做的事为准。"""


class NPCSpeakAgent:
    def __init__(self, client, model: str):
        self.llm = client
        self.model = model

    def speak(self, view: dict, action: str, heard: str, cues: list, *, director_cue=None, retry=False):
        payload = {"角色视角": view, "正在回应的行动类型": action,
                   "听见的原话": heard, "刚发生的事实（已写出来，不再复述）": cues}
        instruction = VOICE
        if view.get("current_condition"):
            instruction += "\n角色当下的身体情况以 current_condition 为准，答话和意图都要符合这条状态。"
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
