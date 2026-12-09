"""Attribute speech only to people the world says were able to hear it."""
import re
from typing import Iterator

from agents import NPCSpeakAgent
from intent import asks_for_recollection


# An explicitly private aside is unavailable to the speaker even if the referee
# accidentally copies it into "utterance". Directly quoted speech can contain
# the same words ("我怀疑……") when the player actually says them aloud.
_THOUGHT = re.compile(r"我(?:暗自|暗想|心想|默想|在心里|在心中|心里想|心中想|怀疑|猜想|觉得|想)|心想|暗自盘算|内心独白")
_OUT_LOUD = re.compile(r"(?:我(?:对|向|跟)[^，。！？；：]{1,18}?(?:说|问)|开口|嘴上|出声|说道|问道|低声说|悄声说)")
_CLAUSE = re.compile(r"“[^”]*”|「[^」]*」|[^，,。！？?!；;\n]+|.", re.DOTALL)


def spoken_source(text: str) -> str:
    text = re.sub(r"（[^）]*）|\([^)]*\)", " ", text)
    pieces = []
    for part in _CLAUSE.findall(text):
        thought = _THOUGHT.search(part)
        if thought:
            spoken = _OUT_LOUD.search(part)
            if not spoken:
                part = part[:thought.start()]
            elif spoken.start() > thought.start():
                part = part[:thought.start()] + " " + part[spoken.start():]
        pieces.append(part)
    return "".join(pieces)


def private_audience(text):
    spoken = re.sub(r"[“「][^”」]*[”」]","",text)
    return bool(re.search(r"(?:单独|私下|悄悄|低声)(?:地)?(?:问|告诉|跟|对|请|说)|借一步说话|附耳(?:说|问)|只让.{1,8}听见",spoken)
                and not re.search(r"不要单独|不用单独|不必私下|当众|大声宣布",spoken))


def audible_words(proposal: dict, player_text: str) -> str:
    accessible = spoken_source(player_text)
    for quotation in (proposal.get("utterance"), proposal.get("statement")):
        if isinstance(quotation, str):
            candidate = quotation.strip().strip("“”「」『』‘’\"。？！?!，,：:")
            if candidate and candidate in accessible:
                return candidate
    if proposal.get("action") == "share":
        report = re.search(r"(?:告诉|告知|转告|跟)[^，。：:]{1,12}(?:说|[，：:])(.+)",accessible)
        if report:
            # Quote the player's actual report, not an old question from memory.
            return re.split(r"[。！？；]",report[1],maxsplit=1)[0].strip("“”「」 ")
    if proposal.get("action") in ("ask","talk","promise","share"):
        request = re.search(r"(?:向[^，。：]{1,12}报告|只请(?:他|她)回忆|请(?:他|她|你)|托(?:他|她|你))(.+)",accessible)
        if request:
            return request[0].strip(" ，。！？")
    # A player may simply type a question or "我问米拉，几时开的？".
    if proposal.get("action") in ("talk","ask","confront") and re.search(r"[？?]|[吗呢][。！!]*$", accessible):
        clause = re.split(r"[，。；,;]|[：:]", accessible.rstrip("。"))[-1].strip()
        if clause:
            return clause
    if proposal.get("action") in ("talk", "ask"):
        speech = re.search(r"(?:问(?:他|她|道)?|听听|打听|开口说)[：:，,]?(.+)", accessible)
        if speech:
            words = re.split(r"[。！？；]|[，,](?:然后|接着|随后|我(?:打算|决定))", speech[1], maxsplit=1)[0]
            return words.strip("。 ？?")
    return ""


class DialoguePlatform:
    def __init__(self, registry):
        self.registry = registry

    def answers(self, world, proposal: dict, ruling: dict, player_text: str) -> Iterator[tuple]:
        audience = set(ruling["audience"])
        words = audible_words(proposal, player_text)
        if words:
            action = proposal["action"]
            source = "当面听到"
            if action=="ask":
                source = "当面被问到"
            elif action in ("share","relay_receipt","tell_observation"):
                source = "听来访者当面转述"
            world.record_dialogue("player", words, sorted(audience), addressed_to=proposal.get("target"), addressed_as=source)
        # Handing over an object, writing a copy and a public announcement are
        # complete at the published physical response. A bystander has no duty
        # to add a second rendition or an unsolicited task.
        if ruling.get("voiced"):
            return
        if proposal["action"] not in {"ask", "talk", "promise", "introduce", "share", "confront"}:
            return
        # A reported clue already appears as the character's testimony. A
        # second improvised source of keys, suspects or alibis would overwrite it.
        if ruling["outcome"] in ("unconfirmed","blocked","missed"):
            return
        if proposal["action"] == "share" and proposal.get("target") == "village_head" and proposal.get("fact") in ("caught","confession") and ruling["outcome"] == "success":
            return
        if proposal.get("action") in {"ask","talk"} and proposal.get("fact") and ruling["beats"] and ruling["outcome"] == "success":
            return
        if proposal["action"] in {"promise", "confront"} and ruling.get("npc_cues"):
            return
        if proposal.get("fact") == "missing_signature" and proposal["action"] == "share" and ruling["outcome"] == "success" and world.flags.get("watch_inquiry"):
            return
        present = {person["id"]: person["name"] for person in world.player_view()["npcs"]}
        for npc_id in dict.fromkeys(ruling["speakers"][:2]):
            if npc_id not in present:
                continue
            cues = ruling.get("npc_cues", {}).get(npc_id, [])
            heard = words if npc_id in audience else ""
            if not heard and not cues:
                continue
            if proposal.get("inquiry")=="directions" and not cues:
                yield npc_id, present[npc_id], ("这段路我说不准，不敢给你乱指。",)
                continue
            if proposal["action"] in {"ask","talk"} and asks_for_recollection(heard):
                if not cues:
                    yield npc_id, present[npc_id], ("我说不准，不能给你作证。",)
                continue
            agent = NPCSpeakAgent(*self.registry.get_agent_runtime("npc_speak"))
            view = world.npc_view(npc_id)
            visible_action = proposal["action"] if npc_id in audience else "场景变化"
            yield npc_id, present[npc_id], agent.speak(view, visible_action, heard, cues)
