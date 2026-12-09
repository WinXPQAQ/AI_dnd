"""Render optional prose from the player-visible result of a settled turn."""
import re
from time import monotonic

from agents.dm_agent import messages
from llm_client import AdventureError


_NARRATION = """你轻写一到两句中文场景描写，只表达当前时刻的环境感受。只依据给定环节已发生的可见事实。
可以留空。不要重述裁定或添加人与物，不写台词、人物行动、心理、时间跳跃、新线索或未来结果。"""
_CUT = re.compile(r"[“”「」\n]|凶手|真相是|真正的原因|暗中策划|你(?:发现|决定|想起|意识到|看见)"
                  r"|(?:已经|已然|彻底)(?:交给|抵达|消失|死去|离开|答应)|(?:下一刻|次日|随后)")


def _key(text):
    return re.sub(r"[^\w]", "", text).casefold()


class Narrator:
    def __init__(self, registry):
        self.registry = registry

    def render(self, public_view, committed_facts, mode, *, protected_facts=()):
        facts = list(dict.fromkeys(text for text in committed_facts if text))
        trace = {"mode": mode, "input_facts": facts, "output_text": ""}
        if mode == "template":
            trace["output_text"] = "\n\n".join(facts)
            return trace
        if mode != "llm" or not facts:
            return trace
        started = monotonic()
        try:
            client, model = self.registry.get_agent_runtime("narrator")
            trace["model"] = model
            scene = {"时刻": public_view.get("time", ""),
                     "地点": (public_view.get("location") or {}).get("name", ""),
                     "天气": public_view.get("weather", "")}
            text = client.call(messages(_NARRATION, {"眼前环境": scene, "刚落账的可见事实": facts}),
                               model, max_tokens=220, temperature=0.55).strip()
            hidden = {_key(fact) for fact in protected_facts}
            if (0 < len(text) <= 180 and not _CUT.search(text)
                    and text not in facts and not any(term and term in _key(text) for term in hidden)):
                trace["output_text"] = text
        except AdventureError:
            # Authoritative narration remains available without a prose provider.
            pass
        trace["latency_ms"] = round((monotonic() - started) * 1000)
        return trace
