"""Attribute speech only to people the world says were able to hear it."""
import json
import re
from time import monotonic
from typing import Iterator

from agents import NPCSpeakAgent
from intent import _clock_number, asks_for_recollection, mentions_topic
from llm_client import AdventureError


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

    def answers(self, world, proposal: dict, ruling: dict, player_text: str, *,
                typed=False, cue_traces=None, npc_traces=None) -> Iterator[tuple]:
        audience = set(ruling["audience"])
        private = bool(proposal.get("private") or proposal.get("technique") == "message")
        listeners = audience if private else set(world.present)
        authored_question = ruling.get("authored_question")
        words = spoken_source(player_text) if authored_question and not typed else audible_words(proposal, player_text)
        accepted = {}
        for candidate in proposal.get("director_cues", ()):
            packet, trace = world.gate_director_cue(candidate, ruling, listeners, words)
            npc_id = trace["npc_id"]
            if packet is not None:
                if npc_id in accepted:
                    trace.update(gate_status="filtered", gate_reason="本轮已采纳该角色的一条提示。")
                else:
                    accepted[npc_id] = (packet, trace)
            if cue_traces is not None:
                cue_traces.append(trace)
        if words:
            action = proposal["action"]
            source = "当面听到"
            if action=="ask":
                source = "当面被问到"
            elif action in ("share","relay_receipt","tell_observation"):
                source = "听来访者当面转述"
            world.record_dialogue("player", words, sorted(audience), addressed_to=proposal.get("target"),
                                  addressed_as=source, private=private)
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
        if (not authored_question and proposal.get("action") in {"ask", "talk"} and proposal.get("fact")
                and ruling["beats"] and ruling["outcome"] == "success"):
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
            if typed and ruling.get("shortcut_reply") and npc_id in audience:
                yield npc_id, present[npc_id], (ruling["shortcut_reply"],)
                continue
            if proposal.get("inquiry") == "directions" and not cues and not authored_question:
                yield npc_id, present[npc_id], ("这段路我说不准，不敢给你乱指。",)
                continue
            question = proposal["action"] in {"ask", "talk"}
            recollection = question and asks_for_recollection(heard)
            private_view = world.npc_view(npc_id)
            view, protected = _speech_projection(world, npc_id, listeners, private_view, heard)
            cues = [cue for cue in cues if not _mentions_protected(cue, protected)]
            if not heard and not cues:
                continue
            if (heard and question and (not recollection or authored_question)
                    and ruling["outcome"] == "success" and not ruling["finished"]):
                cards = world.speech_disclosures(npc_id, listeners, private_view["allowed_facts"], heard,
                                                 requested_only=recollection)
                if cards:
                    requested = _asked_disclosures(world.seed.get("questions", {}), cards, heard)
                    view["disclosures"] = [{"id": key, "topics": cards[key]["topics"]} for key in requested or cards]
                    if requested:
                        yield npc_id, present[npc_id], _authored_reply(
                            world, ruling, npc_id, present[npc_id], view, heard, listeners, requested, npc_traces,
                        )
                        continue
            if recollection:
                if not cues:
                    yield npc_id, present[npc_id], ("我说不准，不能给你作证。",)
                continue
            offers = world.npc_agreement_offers(npc_id, ruling, heard)
            if offers:
                view = {**view, "available_actions": offers}
            story = world.seed.get("world_meta", {})
            agent = NPCSpeakAgent(*self.registry.get_agent_runtime("npc_speak"),
                                  story=story.get("campaign_id", ""), npc_id=npc_id,
                                  allow_internet_slang=story.get("allow_npc_internet_slang") is True)
            visible_action = proposal["action"] if npc_id in audience else "场景变化"
            packet, cue_trace = accepted.get(npc_id, (None, None))
            yield npc_id, present[npc_id], _checked_reply(
                world, ruling, npc_id, present[npc_id], agent, view, visible_action, heard,
                cues, protected, packet, cue_trace, npc_traces, listeners,
            )


_CLAIMED_ACTION = re.compile(
    r"我(?:现在就|这就|当场|已经|早已|替你|已)?(?:答应你|保证|立约|把.{1,16}(?:递给|交给|还给)你)"
    r"|(?:钥匙|货物|东西|信件|物品)(?:已经|已)?(?:给你了|交给你了|归你了)"
)
_STUTTER = re.compile(r"都{2,}|只{3,}|(?<![每各这那一二两三四五六七八九十几船舰])只{2}")
_ECHO_LEAD = re.compile(r"^(?:嗯|呃|哦|我听到了|我听明白了|你问的是|你是想问|你的意思是|你想知道){1,4}")
_PAST_FRAME = re.compile(r"刚才|方才|刚刚|先前|早些时候|之前|彼时|那(?:时|会儿)|出发前|还没靠岸时|本来")
_REPLY_PAYLOAD = re.compile(r"```|\{\s*[\"']|\[\s*\{")
_REPLY_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.IGNORECASE | re.DOTALL)
_PROTOCOL_KEY = re.compile(
    r"(?<![A-Za-z0-9_])(?:proposed_action|fact_ids|agreement_id)(?![A-Za-z0-9_])"
    r"|[\"'](?:text|action)[\"']\s*[:：]",
    re.IGNORECASE,
)
_UNSURE = ("这件事我说不准。你想具体问哪一桩？",)
_VOICE_SENTENCE = re.compile(r"[。！？.!?；;\n]+")
_VOICE_FILLER = re.compile(r"^\W*(?:哦|哎|嗯|啊|呃|哈哈(?!镜))")
_VOICE_SOFTENER = re.compile(r"[呢吧啊嘛]+(?=[，,、：:…~～\s‘’“”「」『』\"']|$)")
_VOICE_SERVICE = ("放心", "没问题", "我理解你的心情", "说实话", "其实呢", "售后", "为您", "我的意思是")
_VOICE_INTERNET = ("绝了", "离谱", "破防", "整活")
_TIME_NUMBER = r"[零一二两三四五六七八九十0-9]{1,3}"
_SPOKEN_DURATION = re.compile(rf"({_TIME_NUMBER}|半)\s*(?:个)?(年|月|天|日|小时|分钟|时辰|刻钟)")
_SPOKEN_CLOCK = re.compile(
    rf"(凌晨|上午|中午|下午|晚上)?\s*({_TIME_NUMBER})(?:[:：]([0-5][0-9])"
    rf"|点(?:(半|{_TIME_NUMBER})(?:分|(?=[时到了，。！？,!?\s]|$))|(?=[时整，。！？,!?\s]|$)))"
)
_VOCATIVE = re.compile(r"^\s*([\u4e00-\u9fff]{1,3}(?:先生|女士|小姐))\s*(?=[，,：:])")


class NPCStageDirection(str):
    """An authored nonverbal response emitted through the narration stream."""


class _OutdatedTimeClaim(ValueError):
    pass


class _UnpublishableVoice(ValueError):
    pass


def _speech_key(text):
    return re.sub(r"[^\w]", "", text).casefold()


def _mentions_protected(text, protected):
    normalized = _speech_key(text)
    return any(term in normalized for term in protected)


def _trigram_overlap(reply, source, numerator, denominator):
    source_trigrams = {source[i:i + 3] for i in range(len(source) - 2)}
    overlap = sum(reply[i:i + 3] in source_trigrams for i in range(len(reply) - 2))
    return overlap >= 8 and overlap * denominator >= (len(reply) - 2) * numerator


def _echoes_question(reply, heard):
    parts = (_speech_key(part) for part in re.split(r"[，。！？,!?、；;]", heard))
    if any(reply == part for part in parts if len(part) >= 4):
        return True
    body = _ECHO_LEAD.sub("", reply)
    return len(body) >= 12 and _trigram_overlap(body, _speech_key(heard), 2, 3)


def _asked_disclosures(topics, cards, words):
    # A delivery question often says “又是谁的” instead of “收件人是谁”.
    if re.search(r"不问|别问", words):
        return []
    indirect = [key for key in cards
                if any(term in words for term in topics.get(key, {}).get("disclosure_mentions", ()))]
    if indirect:
        return indirect[:2]
    if re.search(r"如果|假如|要是", words):
        return []
    for question in (words, re.sub(r"(?:又)?是谁的|归谁的", "谁收", words),
                     re.sub(r"(?:又)?是谁的|归谁的", "送给谁", words)):
        matches = [key for key in cards if mentions_topic(question, topics.get(key, {}))]
        if matches:
            return matches[:2]
    return []


def _speech_projection(world, npc_id, listeners, view, heard):
    allowed = world.disclosable_speech_facts(npc_id, listeners, view["allowed_facts"])
    facts = [row for row in view["allowed_facts"] if row["id"] in allowed]
    # The text can have become public after an earlier, private conversation.
    public_wording = {"", *(_speech_key(row["text"]) for row in facts)}
    protected = {_speech_key(text) for text in world.protected_speech(npc_id, listeners, allowed, heard)} - public_wording
    bystanders = set(listeners) - {"player", npc_id}
    memory = [row for row in view["memory"]
              if not (bystanders and world.is_private_memory(row))
              and not _mentions_protected(row["text"], protected)]
    if view.get("current_stage"):
        past_facts = world.seed.get("npc_clock_context", {}).get("past_facts", {})
        authored = world.seed.get("facts", {})
        facts = [
            {**row, "text": past_facts[row["id"]]}
            if row["id"] in past_facts and row["text"] == authored.get(row["id"], {}).get("text") else row
            for row in facts
        ]
    projected = {**view, "memory": memory, "allowed_facts": facts}
    conditions = world.seed.get("npcs", {}).get(npc_id, {}).get("speech_conditions", ())
    condition = next((row["text"] for row in conditions if world.matches(row["if"])), None)
    if condition:
        projected["current_condition"] = condition
    if bystanders:
        # Knowledge of the same fact does not disclose its source or private promises.
        projected["allowed_facts"] = [{k: v for k, v in row.items() if k != "source"} for row in facts]
        projected.pop("promises", None)
    return projected, protected


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("回复包含多次给出的字段。")
    return result


def _structured_reply(raw):
    # Some NPCs give a spoken preamble, then append the API response. Only a
    # single terminal object is accepted. A second object or trailing prose
    # makes the proposed action ambiguous.
    opening = _REPLY_PAYLOAD.search(raw)
    if opening is None and not raw.startswith("{"):
        return None
    start = 0 if raw.startswith("{") else opening.start()
    preamble, payload = raw[:start].strip(), raw[start:]
    fence = _REPLY_FENCE.fullmatch(payload)
    try:
        response = json.loads(fence[1] if fence else payload, object_pairs_hook=_unique_object)
    except json.JSONDecodeError:
        raise ValueError("回复包含不完整或多余的协议内容。") from None
    if not isinstance(response, dict) or response.keys() - {"text", "proposed_action"}:
        raise ValueError("回复使用了不支持的结构。")
    text = response.get("text", "")
    action = response.get("proposed_action")
    if not isinstance(text, str) or (action is not None and not isinstance(action, dict)):
        raise ValueError("回复使用了不支持的结构。")
    if _PROTOCOL_KEY.search(preamble):
        raise ValueError("台词包含内部协议字段。")
    return text.strip() or preamble, action


def _scene_reply(chunks, protected, heard, voice, prior_reply, *, stale_claims=()):
    raw = "".join(chunks).strip()
    action = None
    structured = _structured_reply(raw)
    if structured is not None:
        raw, action = structured
        chunks = (raw,) if raw else ()
    if _PROTOCOL_KEY.search(raw) or _REPLY_PAYLOAD.search(raw):
        raise ValueError("台词包含内部协议字段。")
    if _mentions_protected(raw, protected):
        raise ValueError("台词包含本轮无法披露的事实或私语。")
    if _CLAIMED_ACTION.search(raw):
        raise ValueError("台词声称执行了未经裁定的动作。")
    if stale_claims and any(
        not _PAST_FRAME.search(clause[:match.start()])
        for clause in re.split(r"[，。！？,!?、；;]", raw)
        for pattern in stale_claims for match in re.finditer(pattern, clause)
    ):
        raise _OutdatedTimeClaim("台词与当前时刻的场景状态不符。")
    if _STUTTER.search(raw):
        raise ValueError("台词出现了重复卡顿。")
    reply = _speech_key(raw)
    if _echoes_question(reply, heard):
        raise ValueError("台词重复了玩家的话。")
    if (len(reply) >= 4 and reply == prior_reply
            or len(reply) >= 12 and _trigram_overlap(reply, prior_reply, 5, 6)):
        raise ValueError("台词重复了角色的上一句。")
    if any(phrase in reply for phrase in (_speech_key(part) for part in re.split(r"[，。；,;]", voice)) if len(phrase) >= 8):
        raise ValueError("台词复述了角色档案。")
    return chunks, action


def _explicit_times(text):
    values = set()
    for number, unit in _SPOKEN_DURATION.findall(text):
        try:
            values.add(("duration", unit, 0.5 if number == "半" else _clock_number(number)))
        except ValueError:
            continue
    for period, hour, digits, chinese in _SPOKEN_CLOCK.findall(text):
        try:
            hour = _clock_number(hour)
            minute = 30 if chinese == "半" else _clock_number(digits or chinese or "0")
        except ValueError:
            continue
        if period in ("中午", "下午", "晚上") and 1 <= hour < 12:
            hour += 12
        elif period == "凌晨" and hour == 12:
            hour = 0
        if hour < 24 and minute < 60:
            values.add(("clock", hour, minute))
    return values


def _check_voice(reply, agent, view):
    text = "".join(reply)
    audible = _speech_key(text)
    if not audible:
        raise _UnpublishableVoice("角色没有给出可公布的台词。")
    sentences = [part for part in _VOICE_SENTENCE.split(text) if _speech_key(part)]
    if len(audible) > 40 or len(sentences) > 2:
        raise _UnpublishableVoice("台词超过两句或四十字。")
    if (any(_VOICE_FILLER.match(part) for part in sentences)
            or any(phrase in audible for phrase in _VOICE_SERVICE)
            or re.search(r"我之所以[^。！？!?]*是因为", text)):
        raise _UnpublishableVoice("台词用了与剧本声线不符的口癖。")
    if not agent.allow_internet_slang and any(phrase in audible for phrase in _VOICE_INTERNET):
        raise _UnpublishableVoice("台词用了当前剧本不适用的网络口气。")
    if any(sum(map(len, _VOICE_SOFTENER.findall(part))) > 1 for part in sentences):
        raise _UnpublishableVoice("同一句台词反复用了收软语气的助词。")
    if any(phrase in text for phrase in agent.voice_profile.get("avoid", ())):
        raise _UnpublishableVoice("台词违背了本角色的声线约束。")
    if address := agent.voice_profile.get("player_address"):
        if (salutation := _VOCATIVE.match(text)) and salutation[1] != address:
            raise _UnpublishableVoice("台词用了与剧本不符的玩家称呼。")
    if agent.voice_profile and (claims := _explicit_times(text)):
        known = set().union(*(_explicit_times(row["text"]) for row in view["allowed_facts"]))
        known.update(_explicit_times(view.get("current_time_label", "")))
        if claims - known:
            raise _UnpublishableVoice("台词用了当前场景与可公开事实均没有的时刻或时长。")


def _npc_context(view):
    context = {"memory_count": len(view.get("memory", ())),
               "memory_tail": [row["text"] for row in view.get("memory", ())],
               "allowed_facts": [row["id"] for row in view["allowed_facts"]],
               "agreements": [row.get("text", "") for row in view.get("agreements", [])]}
    if view.get("disclosures"):
        context["disclosure_options"] = [row["id"] for row in view["disclosures"]]
    if isinstance(view.get("relationship"), str):
        context["relationship"] = view["relationship"]
    return context


def _authored_reply(world, ruling, npc_id, name, view, heard, listeners, requested, traces):
    try:
        text = world.disclose_in_speech(npc_id, ruling, listeners, heard, requested)
        guardrail = {"status": "passed"}
    except ValueError as exc:
        text = ""
        guardrail = {"status": "fallback", "reason": str(exc)}
    if traces is not None:
        record = {"npc_id": npc_id, "npc_name": name, "source": "authored_testimony", "model": None,
                  "latency_ms": 0, "first_text_ms": None, "received_cue": None,
                  "context_summary": _npc_context(view), "raw_output": "", "proposed_action": None,
                  "guardrail": guardrail}
        if text:
            record["committed_text"] = text
        traces.append(record)
    return (text,) if text else _UNSURE


def _checked_reply(world, ruling, npc_id, name, agent, view, visible_action, heard, cues,
                   protected, packet, cue_trace, traces, listeners):
    # Validate short replies before publishing any of their tokens.
    started = monotonic()
    first_text_ms = None
    chunks = []
    proposed_action = None
    committed_text = ""
    guardrail = {"status": "passed"}
    prior_reply = next((_speech_key(row["text"]) for row in reversed(view.get("memory", ()))
                        if row.get("speaker") == name), "")
    voice = view.get("voice", "")
    timing = world.seed.get("npc_clock_context", {}) if view.get("current_stage") else {}
    stale_claims = list(timing.get("stale_claims", ()))
    if timing and view.get("current_phase") == timing.get("rising_phase"):
        stale_claims.extend(timing.get("low_tide_claims", ()))
    try:
        for token in agent.speak(view, visible_action, heard, cues, director_cue=packet):
            if first_text_ms is None and token.strip():
                first_text_ms = round((monotonic() - started) * 1000)
            chunks.append(token)
        reply, action = _scene_reply(chunks, protected, heard, voice, prior_reply, stale_claims=stale_claims)
        if action is not None:
            proposed_action = action.get("action") if isinstance(action.get("action"), str) else None
            if proposed_action == "testify" and set(action) == {"action", "fact_ids"} and view.get("disclosures"):
                requested = action["fact_ids"]
                offered = [row["id"] for row in view["disclosures"]]
                if not isinstance(requested, list) or any(key not in offered for key in requested):
                    raise ValueError("台词引用了本轮未授权的证词。")
                committed_text = world.disclose_in_speech(npc_id, ruling, listeners, heard, requested)
            else:
                committed_text = world.apply_npc_action(npc_id, ruling, heard, action)
        if not committed_text:
            _check_voice(reply, agent, view)
    except ValueError as exc:
        guardrail = {"status": "retried", "reason": str(exc)}
        try:
            replacement = tuple(agent.speak(view, visible_action, heard, cues, director_cue=packet, retry=True))
            reply, action = _scene_reply(replacement, protected, heard, voice, prior_reply, stale_claims=stale_claims)
            if action is not None:
                raise ValueError("重试没有给出可公布的普通回应。")
            _check_voice(reply, agent, view)
        except (AdventureError, ValueError) as retry_error:
            guardrail["status"] = "fallback"
            reply = _UNSURE
            if isinstance(exc, _OutdatedTimeClaim) or isinstance(retry_error, _OutdatedTimeClaim):
                key = "landed_reply" if view["current_stage"] == timing.get("landed") else "after_cutoff_reply"
                if timing.get(key):
                    reply = (timing[key],)
            elif isinstance(exc, _UnpublishableVoice) or isinstance(retry_error, _UnpublishableVoice):
                direction = agent.voice_profile.get("silence", f"{name}顿了顿，没有接话。")
                reply = (NPCStageDirection(direction),)
    if committed_text:
        reply = (committed_text,)
    if traces is not None:
        record = {"npc_id": npc_id, "npc_name": name, "model": agent.model,
                  "latency_ms": round((monotonic() - started) * 1000),
                  "first_text_ms": first_text_ms,
                  "received_cue": cue_trace, "context_summary": _npc_context(view), "raw_output": "".join(chunks),
                  "proposed_action": proposed_action, "guardrail": guardrail}
        if committed_text:
            record["committed_text"] = committed_text
        traces.append(record)
    yield from reply
