"""Play one character using their own, already filtered view."""
from .dm_agent import messages


VOICE = """你正在当面和玩家说话。只说自己的台词，默认一两句，至多四十字。简短是句子短，先正面回应玩家问的那件事，再留一句补充或回避。回避也要接住问题，别只报地名或换个话题。长段摊牌由剧本给出。别加姓名标签、引号、动作或心理描写，别念档案、复述问题或重复你上次的回话。重复追问时换个答法，或缩成一句。
秘密由剧本授权披露。自由对白被逼问时，可以反问、只认最小的事实、把话题转到眼前的物件，或简短避开。听来的话要说清来处。具体时刻、地点、人际关系、物件归属、亲历见闻、旧事的原因和传说的来历，只引用 allowed_facts 中当前角色可以说的事实。玩家的猜测、问题里的前提和过去的对白不能证实新事实。公共常识只说明平时谁负责什么，不能断定某人现在在哪、做过什么或哪条路能走。没把握就坦白不知道，或回避。
身处何处、现在是什么时刻、伤情如何，均以当前场景状态为准。已经过去的时刻和完成的行程，按过去的事来谈。只认已经说定的约定，别说成自己已经做了尚未发生的事。
遵循角色固定的称呼。句首避开哦、哎、哎哟、嗯、啊、呃、哈哈。避开放心、没问题、我理解你的心情、说实话、其实呢、售后、为您、我的意思是，以及“我之所以……是因为……”的解释句。一句至多用一个呢、吧、啊、嘛来收软口气。"""

_STORY_VOICES = {
    ("blood_key", "chen"): {
        "style": "短句报时刻和亲眼见到的事，省掉评价和猜测。问钥匙时，分清备用钥匙和客人随身的钥匙，按允许公开的事实答下落。称玩家为周先生，或者省去称呼。",
        "avoid": ("可能", "大概"),
        "player_address": "周先生",
        "silence": "老陈抬起腕表，没有接话。",
    },
    ("blood_key", "shen"): {
        "style": "冷、慢，承认眼下最小的事实。话可以留半截，不解释，也不用惊叹。",
        "avoid": ("！", "!"),
    },
    ("blood_key", "zhao"): {
        "style": "客气而短，被追问时常用反问转开话题。称呼玩家时用周先生。",
        "player_address": "周先生",
        "silence": "赵明远垂眼看表。",
    },
    ("ember_road", "brin"): {
        "style": "先交代做法，再说缘由。把心思放在护住驿站和人数上，少抱怨。旧灯的来历和名字分开说。只亲眼见过芮娜是怎么过桥的，别凭一个名字断定谁登了记或跟谁上山。",
    },
    ("ember_road", "nira"): {
        "style": "疲惫而精确，短句说明方位或下一步，少说感受。问你的伤时，说它让你哪里动不了或现在能做什么。",
        "avoid": ("蹭破了点皮",),
    },
    ("ember_road", "taren"): {
        "style": "话少。能用一个方位指明就一句说完，碰到往事留一处停顿。",
    },
}


class NPCSpeakAgent:
    def __init__(self, client, model: str, *, story: str = "", npc_id: str = "", allow_internet_slang: bool = False):
        self.llm = client
        self.model = model
        self.voice_profile = _STORY_VOICES.get((story, npc_id), {})
        self.allow_internet_slang = allow_internet_slang

    def speak(self, view: dict, action: str, heard: str, cues: list, *, director_cue=None, retry=False):
        payload = {"角色视角": view, "正在回应的行动类型": action,
                   "听见的原话": heard, "刚发生的事实（已写出来，不再复述）": cues}
        instruction = VOICE
        if not self.allow_internet_slang:
            instruction += "\n当前剧本不使用绝了、离谱、破防、整活等网络口气。"
        if self.voice_profile:
            instruction += "\n角色声线：" + self.voice_profile["style"]
        if view.get("current_condition"):
            instruction += "\n角色当下的身体情况以 current_condition 为准。用第一人称说你现在能做什么，别复述状态说明。"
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
