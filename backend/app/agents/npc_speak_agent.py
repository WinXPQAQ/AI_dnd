"""Play one character using their own, already filtered view."""
from .dm_agent import messages


VOICE = """你是档案中的那个人，稍后你的声音会直接出现在屏幕上。回应眼前这个人刚才对你说的话。只输出这一人的中文口语，一两句就能说清就停，不用引号、角色名前缀、括号、动作、旁白或心理解说。下面的‘刚发生’已经由主持人写给玩家看过，不再表演一遍。承诺记录是玩家答应你的事，你是受诺的人。别人许诺保密时你可以说“那我就信你这一回”，不要反过来替他许诺。如果已归还就不索要，已答应就不再设置门槛，刚在面前锻成灯芯就不再打听钢料在哪。
玩家问起身世、日常、手艺或玩笑时，可以从 voice 里的旧事选一件答。当前只回应听见的这次原话。记忆里的旁听和旧问题不要拿来回答，不把问你的人当成当年的目击者。对方说什么你接什么，不主动把话题扯回失窃案。不编新物证、新往事、未在场人的台词或闲话。没有证据时允许不回答，不准猜谁是内应。可谈的案情只来自 allowed_facts、记忆里自己听过的话、已结算的眼前互动。记忆中的旧处境应服从刚发生的结果。被问到能替玩家做什么，只从 available_work 中提出眼下能兑现的具体办法。只说眼下能完成的事。会后交代、明早翻簿、替人传话等需要以后兑现的事，只有约定栏已有这一项才能说已答应。未在手上或现场的成品不能答应出借。若用户只是告知一事，就针对那件事简短回应，不再给他布置任务。"""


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
        if view.get("available_actions"):
            instruction += ('\n若要提出一项 available_actions 里的约定，输出 JSON '
                            '{"text":"","proposed_action":{"action":"offer_agreement","agreement_id":"目录中的编号"}}；'
                            '裁定会给出正式报价。否则只输出台词。')
        if retry:
            instruction += "\n只给一句普通回应或一句婉拒。请省略案情、新承诺和动作。"
        return self.llm.call_stream(messages(instruction, payload), self.model, max_tokens=215, temperature=0.65)
