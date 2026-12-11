"""The referee proposes intent. Only WorldState may settle consequences."""
import json
import re
from time import monotonic

from .model_output import model_object
from director_cue import cue_candidate

from llm_client import ModelOutputError
import document_custody
import note_relay
import receipt_signature
import exhibit_review
import pickup_receipt
import vehicle_encounter
import scene_observation
from intent import character_labels, direct_trip, requested_demonstration, passenger_and_testimony, station_visit, travel_inquiry
from intent import asks_for_recollection, declared_destination, declares_rule, matches_rule_intent, mentions_topic, mentions_witness_limit, rendezvous_request, requests_named_performer
from intent import take_and_read, inspect_receipts, quoted_acceptance, meeting_intent, clock_wait, passenger_intent, approach_container, attend_event, closing_request, follow_departure, follow_trace, report_observation, named_guide, ask_about_group, read_group, request_at_counter, show_inscription_copy, object_record, inspect_contents, route_question, relay_receipt, carrying_trip, pickup_after_travel, favor_intent, exhibit_intent, addressed_question, addressed_lending, addressed_reclaim, attach_for_trial, assist_person, fulfill_offered_commission, load_at_station, addressed_handover, perform_inspected_work, loan_intent, errand_intent, trial_intent, invitation_intent, agreement_intent, ground_plan, safe_clauses, enforce_scope, concrete_action


REFEREE = """只解析玩家刚发的这句话，输出一个 JSON 对象。规则引擎裁定结果。
明确去某处才设 destination。请别人去、问能不能去、只提到某地，都不移动玩家。纯移动用 move；到达后还有事做，用那件事的 action 加 destination。条件、否定和打算不能当成已经决定执行。
开口问证词用 ask，并可设 topic=case。问意见或商量办法用 talk。target 是实际听者，utterance 摘玩家说出口的原话。心里推测用 reflect。私下说话设 private=true。只有题目相符时才填 fact，不懂就留空。报姓名、承诺或转告，用玩家原话填 statement。
实际看、拿、放、传话分别用 inspect、take、place、share。确实在执行剧本动作时才用 story_rule，附 rule ID。等待用 wait，给明确时机 until 或分钟 until_minute；明确继续先前被打断的等待才填 continue_wait。以目录里的实体 ID 为准。
玩家明确说了几个独立动作时，用 steps（最多三步），每步的 source_text 是原句中完整且不重叠的一段。只问怎么办、能不能、会怎样时，保留问题。"""

_EXTRA_INTENTS = """对质只提交这次明说的 evidence。现场动作可以用 improvise 加 effect，op 只选 mark、distract、place、give、take、observe，附实际的 item、target、detail。
没有合适的规则动作，或玩家在问自己所见、纯思考、做非常规尝试时，用 {"action":"dm_adjudicate"}。此时无需猜测行动、人物、地点、物品或证词。
写、递、读、回忆自拟便条用 write_note、deliver_note、read_note、recall_note。谈约定用 agreement，加 agreement、target、mode（offer/accept/decline/recall/settle）；问条件只是问，按约做事仍用相应的动作。
可选 director_cues 只用 npc_id、pacing（brief/probe/evasive/leave/normal）、focus_fact_ids。只提醒怎么接话。"""

# Enforce a few unusually costly, unambiguous intent boundaries. A location
# change can accompany another action, and waiting never implies taking the bait.
_WAIT = re.compile(r"(?:等候?|等待|守候?|蹲守|留|睡|歇|休息|坐|待|耗|熬)(?:下去|一觉|着)?(?:到|至|得|直到)?(?:了|过了)?(?P<time>午夜|子夜|半夜|天亮|破晓|黎明|拂晓|天明|清晨)")
_COPY = re.compile(r"(?:抄(?:下|录|写|一份|一行)?|誊(?:写|抄|录)?|记下)(?!近路)")
_ACCOUNT = re.compile(r"账|预付款|款项|货名|商号|金额|原件|数字|抄条")
_MAKE = re.compile(r"锻|绕|锤|编|做|造|铸|刻|打(?:一|成|出)|续光|修")
_WICK = re.compile(r"灯芯|铜芯|灯捻|代灯|铜线|铜丝|替代芯")
_QUOTED = re.compile(r"“[^”]*”|「[^」]*」|‘[^’]*’|（[^）]*）")
_NEGATED = re.compile(r"(?:别|不要|不用|不想|不能|不会|不打算|没(?:有)?|不)(?:再|只|用|去)?$")


_MOTION = re.compile(r"去|前往|赶往|走(?:到|向|进|回|出|上|下)|回(?:到|铺|村|广场|林|去|来|礼拜堂|铁匠铺|酒馆|地窖)|赶回|赶到|折返|抵达|潜入|钻进|追进|追上|顺着|沿着|摸进|动身|转身进|下到|上到|过(?:去|来)|前去")
_PLEDGE = re.compile(r"承诺|保证|答应|许诺|发誓|保密|守口|不.*(?:外传|泄露|说出去|告诉别人|带出去)|只在.*之间")


def clean_entities(proposal, world: dict, text: str) -> dict:
    p = proposal.copy()
    if p.get("target") not in world.get("characters", {}):
        p.pop("target", None)
    dest = p.get("destination")
    locations = world.get("locations", {})
    action = p.get("action")
    if dest and dest in locations and dest != world.get("player",{}).get("location",{}).get("id"):
        named_travel = "到" + locations[dest] in text or "进" + locations[dest] in text
        if not (named_travel or _MOTION.search(text) or action in ("attend","watch","intercept")):
            p.pop("destination", None)
    elif dest and dest not in locations:
        p.pop("destination", None)
    # A named travel leg remains part of a combined action even if the model
    # only supplies its interaction target. Prefer the longest place name
    # (礼拜堂地窖 over 礼拜堂). Questions and negated travel are not moves.
    places = {**{name: key for key, name in locations.items()},
              "广场": "village_square", "礼拜堂": "chapel", "地窖": "cellar",
              "礼拜堂地窖": "cellar", "铁匠铺": "forge", "酒馆": "tavern", "林边": "forest_edge"}
    trip = None
    if action != "reflect":
        names = "|".join(map(re.escape, sorted(places, key=len, reverse=True)))
        trip = re.match(r"^(?:我|我们)?(?:先|随即|决定|现在)?(?:径直|直接)?(?:沿(?:着)?(?:木梯|楼梯|来路|原路))?(?:走到|前往|去|回到|回|走进|进入|赶回|下到|钻进|赶到|留在|歇在|等在)(" + names + r")", text.strip())
        if trip and places[trip[1]] in locations:
            p["destination"] = places[trip[1]]
    here = world.get("player",{}).get("location",{}).get("id")
    if action in ("ask","talk") and re.search(r"进(?:过)?库|进出库|谁.{0,5}(?:动过|偷|开锁|搬走)|最后.{0,6}(?:进|出|见过|见到)",text):
        p["topic"] = "case"
        if p.get("target") == "mira_blacksmith":
            p["fact"] = "key_register"
    if (action == "watch" and world.get("player",{}).get("phase") in ("次日白昼","点灯之夜")
            and re.search(r"仪式|点灯|传灯|灯座|灯芯亮",text)
            and not re.search(r"彩排|排练",text)):
        p.update(action="attend",destination="village_square")
        return p
    if here == "village_square" and re.search(r"(?:等|看|留).{0,15}(?:谢幕|落幕|演完|散场)(?:了|完)?(?:以后|之后|后|才|再)", text) and re.search(r"(?:追|跟|截).{0,14}(?:车|轮)",text):
        p.update(action="intercept", destination="forest_edge", after_curtain=True)
        return p
    if re.search(r"(?:请|让|叫|托)(?:老卫兵|卫兵|托马斯).{0,14}(?:拦|截|查).{0,8}车", text) and not re.search(r"一起|一块|跟着|跟去|不要|别让|不请",text):
        p.update(action="dispatch", target="old_guard_tomas")
        if not trip:
            p.pop("destination",None)
        return p
    finding_ron = re.search(r"(?:罗恩|管钥匙的人).{0,5}(?:是谁|在哪|在不在)|找到(?:他|罗恩)|去哪.{0,3}找罗恩|登记册.{0,4}(?:放|锁)",text)
    if action in ("ask", "talk") and p.get("target") != "accomplice_steward" and re.search(r"罗恩|管钥匙的人", text) and finding_ron:
        p["fact"] = "ron_rounds"
        if not trip and not re.search(r"(?:我|然后|先)(?:走到|前往|去|回到|赶到)", text):
            p.pop("destination",None)
        return p
    if action in ("ask","talk") and p.get("target") == "accomplice_steward" and re.search(r"谁.{0,5}(?:领|借|开过|拿走)|(?:借|交|递|给)给?(?:了|过)?谁|没写名字|漏签|留.{0,2}空格|留空",text):
        p.update(topic="borrower",fact="key_receipt")
        return p
    scene = p.get("destination") or here
    known = {clue["id"] for clue in world.get("player", {}).get("clues", [])}
    if ("key_receipt" in known and "罗恩" in text and re.search(r"空格|空栏|押记", text)
            and re.search(r"(?:照样|照着|照原样)?抄下|照抄|誊下", text)
            and not re.search(r"(?:不|别|不要)抄", text)):
        return {"action":"copy","destination":scene,"target":"accomplice_steward","item":"key_register_book"}
    if (action in ("ask","talk","borrow","pledge","share","confront","inspect","copy","improvise") and
            re.search(r"(?:罗恩|管事).{0,10}(?:领钥簿|值班簿|领用簿)|钥匙.{0,5}(?:领用簿|登记簿)",text)):
        if _COPY.search(text):
            p.update(action="copy",target="accomplice_steward",item="key_register_book",fact="key_receipt")
            return p
        if re.search(r"翻|看|查|核对|借阅",text):
            p.update(action="ask",target="accomplice_steward",fact="key_receipt")
            return p
    if (action in ("ask","talk","share","pledge","borrow","confront","improvise") and
            re.search(r"交出|拿出|借给我|交给我",text) and "备用钥匙" in text and "罗恩" in text):
        p.update(action="borrow",target="accomplice_steward",item="reserve_key")
        return p
    intent = _QUOTED.sub("", text)
    if re.search(r"干香|净化香|香束", intent) and not re.search(r"不取|别取|别交|不要|如果|要是|是否|能否|有没有", intent.split("，顺便")[0]):
        if scene == "cellar" and re.search(r"(?:取|拿|拾|捡|收起|带走).{0,10}(?:干香|净化香|香束)", intent):
            return {"action":"prepare","item":"hallow_incense_bundle","destination":scene}
        if re.search(r"(?:放进|放入|安放|放在|插进|插入).{0,10}(?:香炉|祭台|祭坛)", intent):
            return {"action":"improvise","destination":scene,"effect":{"op":"altar_incense","item":"hallow_incense_bundle"}}
        if scene in ("chapel", "village_square"):
            if re.search(r"(?:交给|递给|交到|递到).{0,5}(?:阿拉里克|牧师)", intent):
                return {"action":"return","destination":scene,"target":"priest_alaric","item":"hallow_incense_bundle"}
    if (scene == "chapel" and action in ("prepare","ask","talk","improvise") and
            re.search(r"代光|替代|代用|铜芯|铜灯芯|没有钢|没钢",text)):
        p.update(action="ask",target="priest_alaric",fact="wick_measure")
        return p
    if (scene == "forest_edge" and re.search(r"车夫|赶车人|驾车人",text)
            and re.search(r"问|打听|只想知道|听.{0,4}解释",text)
            and not re.search(r"夺|搜车|掀开|抢下|取回",text)):
        p.update(action="hail_cart")
        return p
    if (action in ("ask", "talk", "inspect", "borrow", "improvise") and re.search(r"领钥簿|钥匙.{0,6}(?:登记|领用|交接|记录)|领用.{0,3}(?:记录|簿)|钢箱.{0,8}登记", text)
            and (p.get("target") == "accomplice_steward" or "罗恩" in text or here == scene and any(n["id"] == "accomplice_steward" for n in world.get("player",{}).get("npcs",[])))):
        p.update(action="ask",target="accomplice_steward",fact="key_receipt")
        return p
    physical = action not in ("reflect", "wait", "attend", "share", "announce")
    if (action in ("share","confront","ask","talk","improvise","return") and
            re.search(r"(?:交给|呈给|递给|报告给|告诉|给).{0,4}(?:村长|奥尔德)",text)):
        cited = [key for key, pattern in (("confession",r"口供|证词|供词|罗恩.{0,4}承认"),
                 ("caught",r"货签")) if key in known and re.search(pattern,text)]
        if cited:
            p.update(action="share",target="village_head",fact=cited[0],evidence=cited)
            p.pop("item",None)
            return p
    if "missing_signature" in known and re.search(r"巡更|画押|缺押|代签|签名|更簿|那一更", text):
        if p.get("target") == "village_head" and re.search(r"请|查清|给.{0,3}看|说明|交给", text):
            p.update(action="share", fact="missing_signature")
            return p
        if p.get("target") == "old_guard_tomas" and action in ("ask", "talk", "confront"):
            p.update(action="ask", fact="missing_signature")
            return p
    if physical and scene == "tavern" and re.search(r"巡更|值班簿|值夜|登记簿|酒账|托马斯.{0,6}账本", text):
        if re.search(r"翻|读|念|抽出|看(?:看|清|最近|记录)|核对|查阅", text) and not re.search(r"不(?:用|要|去)?(?:翻|读|念|看|查)",text):
            p.update(action="inspect", fact="missing_signature", item="")
            return p
    if physical and scene == "forest_edge" and re.search(r"掀|扯开|揭|撩|扒开|翻看", text) and re.search(r"篷布|车斗|车篷|车上的布", text) and not re.search(r"别|不要|不掀|如果|要是",text):
        p.update(action="inspect", fact="cart_cargo", item="")
        return p
    if here == "chapel" and re.search(r"(?:走下|下到|下|沿着|顺着).{0,4}(?:木梯|梯子|地窖)", text) and not re.search(r"不下|别下|不要下",text):
        p["destination"] = "cellar"
    if action in ("ask","talk") and p.get("target") == "mira_blacksmith" and "灯芯" in text and re.search(r"(?:给|交|送)谁|谁.{0,5}(?:收|接)",text):
        p.update(topic="case",fact="ritual_custody")
        return p
    if action in ("talk","ask") and p.get("target") == "mira_blacksmith" and (("钥匙" in text and not re.search(r"(?:放下|不问|先不谈|不说)钥匙",text)) or re.search(r"锁(?:门|箱).{0,10}(?:看见|见过|看到了)|最后.{0,8}见.{0,5}钢",text)):
        p["fact"] = "key_register"
    if action in ("talk", "ask") and p.get("target") == "priest_alaric":
        if "祭柜" in text or (re.search(r"钢|灯芯", text) and re.search(r"保管|存放|备用|取用|放回|归谁|领走|收着", text)):
            p["fact"] = "ritual_custody"
        elif re.search(r"旧通道|蓝麻绳|地窖.{0,4}(?:门|异响)", text):
            p["fact"] = "tunnel"
    if action in ("talk","ask") and p.get("target") in ("priest_alaric","village_head","old_guard_tomas") and re.search(r"托马斯|老卫兵|守夜人|巡更",text):
        p["fact"] = "night_watch"
    if action in ("announce", "share") and not p.get("fact"):
        if p.get("item") in ("ledger_copy","ember_ritual_ledger") or re.search(r"预付款|账上那笔|抄条", text):
            p["fact"] = "payment"
    if action in ("ask","talk","borrow") and re.search(r"替.{0,3}提.{0,5}灯|接过.{0,4}灯|帮.{0,3}提灯", text):
        if "mira_lantern" in world.get("items",{}) and p.get("target") == "mira_blacksmith":
            p.update(action="borrow", item="mira_lantern")
    if action in ("copy","borrow","pledge") and not _PLEDGE.search(text):
        p.pop("statement", None)
    return p


def explicit_action(proposal: dict, text: str, world: dict) -> dict:
    invitation = world.get("player", {}).get("appointment")
    if invitation and text.strip() == invitation["action"]:
        return {"action": "attend", "destination": "village_square"}
    # Quoted words, questions about other people's plans, and hypothetical
    # consequences are handled by the referee instead of as imperative verbs.
    instructions = _QUOTED.sub("", text)
    if re.search(r"假如|如果|假设|要是|能否|可不可以|会不会|是否|听说|怎么才能", instructions):
        return proposal
    if (re.search(r"(?:到|去|赶往|前往|回到)(?:村庄)?广场.{0,12}(?:赴约|赴会|参加.{0,5}点灯)", instructions)
            and not re.search(r"不去|不到|不赴|别去|答应|许诺|承诺",instructions)):
        return {"action":"attend","destination":"village_square"}
    if (proposal.get("action") in ("watch","move","wait","attend","improvise") and
            re.search(r"(?:等|等候|一直等|守)到(?:明晚|次日|明天晚上|晚上)?(?:的)?点灯(?:时|仪式|开始|。|$)", instructions)
            and not re.search(r"不等|别等|不要等", instructions)):
        onsite = proposal.get("destination") == "village_square" or re.search(r"广场|灯座|赴会|参加", instructions)
        return {"action":"attend","destination":"village_square"} if onsite else {**proposal,"action":"wait","until":"ceremony"}

    player = world.get("player", {})
    if (player.get("location", {}).get("id") == "village_square" and player.get("day") == 2
            and player.get("minute", 0) >= 17 * 60 + 30 and "灯座" in instructions
            and re.search(r"(?:一起|一同|参加|亲手)点灯", instructions)
            and not re.search(r"不.{0,6}点灯", instructions)):
        return {"action":"attend","destination":"village_square"}

    wait = _WAIT.search(instructions)
    if wait and not _NEGATED.search(instructions[:wait.start()]):
        beforehand = re.split(r"[，。；,;]", instructions[:wait.start()])
        other_action = re.compile(r"拦|截|盘问|检查|搜查|先抄|先查|施法|交给|取回|锻造|跟踪|设局")
        if not any(other_action.search(part) and not re.search(r"不|别|放弃", part) for part in beforehand):
            until = "midnight" if wait.group("time") in ("午夜","子夜","半夜") else "dawn"
            return {"action":"wait", "until":until, "destination":proposal.get("destination"),
                    "continue_wait":bool(proposal.get("continue_wait") or re.search(r"继续|仍然|不追|不管|让.+过去|不用叫", text))}
    if proposal.get("action") in ("ask","talk","move","inspect","return","improvise","borrow","copy","pledge"):
        copy = _COPY.search(instructions)
        if copy and _ACCOUNT.search(instructions) and not _NEGATED.search(instructions[:copy.start()]):
            if re.search(r"封信|封蜡信", instructions) and re.search(r"抵押|担保|作保|押", instructions):
                return {**proposal, "action":"pledge", "item":"academy_letter"}
            return {**proposal, "action":"copy", "item":"ember_ritual_ledger"}
    if proposal.get("action") in ("ask","talk","share") and re.search(r"(?:已|早已|已经).{0,6}(?:打成|锻|取回|交还)|(?:锻|打)好的", instructions):
        return proposal
    if proposal.get("action") in ("ask","talk","move","inspect","return","improvise","borrow","copy","pledge","prepare","watch"):
        if _WICK.search(instructions) and (_MAKE.search(instructions) or re.search(r"拉风箱|鼓风|抡锤",instructions)) and not re.search(r"别.*(?:锻|绕)|不(?:要|必|用).*(?:锻|绕)", instructions):
            item = "substitute_wick" if re.search(r"铜|替代|代灯|代光", instructions) else "sunsteel_ingot"
            if proposal.get("action") == "watch" and not _MOTION.search(instructions):
                return {"action":"prepare","item":item}
            return {**proposal, "action":"prepare", "item":item}
    return proposal


def messages(instruction: str, payload: dict) -> list:
    return [{"role": "system", "content": instruction},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, separators=(",", ":"))}]


def _scenario_addressee(world, words, *, allow_approach=True):
    """Recover a uniquely named conversational target from direct address."""
    labels = character_labels(world)
    if not labels or re.search(r"如果|假如|不问|别问|心想", words):
        return None
    # A named visit can include the actual question in the same clause.
    trip = re.match(r"^(.+?)[，,\s]*(?=找|请问|问|跟|和|向|对)", words)
    if allow_approach and trip and direct_trip(trip[1].strip(), world):
        words = words[trip.end():]
    names = "|".join(map(re.escape, sorted(labels, key=len, reverse=True)))
    apart = re.match(r"^(?:（对\s*(" + names + r")）|\(对\s*(" + names + r")\))", words)
    if apart:
        targets = labels[apart[1] or apart[2]]
        return next(iter(targets)) if len(targets) == 1 else None
    address = re.match(
        r"^(?:我)?(?:先|现在)?(?:单独|悄悄|低声|私下)?(?:(?:请问|问问|问|和|跟|同|找|向|对)\s*(" + names
        + r")(?=[，,：:。！？?你]|聊|谈|说|问|打听)|(" + names + r")(?=[，,：:你]))", words,
    )
    if address:
        targets = labels[address[1] or address[2]]
        if len(targets) == 1:
            return next(iter(targets))
    return None


_CONTINUED_ACTION = re.compile(
    r"[，,。！？?；;]\s*(?:[”」]\s*)?(?:我|(?:然后|随后|接着|再|顺便)(?:我)?)"
    r"(?:自己|现在|就|要先|要|先|再)?(?:去|到|走|回|进|拿|取|装|搬|把|交|递|修|动手|查看|检查|请|问)"
)
_CHOICE_QUESTION = re.compile(r"^(?:我|我们)?(?:现在|接下来)?(?:能不能|能否|可不可以|有没有)")
_ASKING_ADVICE = re.compile(r"(?:觉得|怎么看|怎么拍板|拿主意|哪(?:边|个|件).{0,4}更急|有什么别的办法)")
_SPOKEN_QUESTION = re.compile(r"(?:谁的|为什么|怎么(?:坏的|走|办|说|看)|更急|吗)[。！？!?\s]*$")
_COURTESY = re.compile(
    r"^(?:(?:今天|刚才|这回|这一路)[，,]?\s*)?"
    r"(?:(?:真是|真的|实在)?(?:太)?(?:谢谢|多谢|感谢)(?:你|您)?(?:了|啦|啊|呀)?"
    r"|辛苦(?:你|您)?了|多亏(?:你|您)|太好了|真不容易)(?=[，,。！？!?；;…\s]|$)"
)
_FOLLOWUP_QUESTION = re.compile(
    r"^(?:(?:一件|另一件|这件|那件)是[^，,。！？?；;\n]+[，,]\s*)*"
    r"(?:(?:那(?:么)?|另外)[，,]?\s*)?(?:还有|还能|还可以|再问)[^。！？?；;\n]+[？?]$"
)
_SOCIAL_ACTION = re.compile(
    r"[，,。！？!?；;]\s*(?:我|先|再|然后|随后|接着|现在|就)*"
    r"(?:去|到|回|进|走|前往|赶往|把|拿|取|装|搬|交给|递给|修|查看|检查|请|麻烦|帮我|替我|托|等|登船|上船)"
)
_PAST_QUESTION = re.compile(r"刚才|先前|此前|之前|(?:停电|断电|开车)前|当时|曾经|昨[天晚夜]|谁(?:刚|曾)?(?:去|来|进|到|走)过")
_QUESTION_THOUGHT = re.compile(r"如果|假如|要是|心[里中]|心想|暗想|默想|不问|别问|听说")
_QUESTION_ACTION = re.compile(
    r"(?:^|[，,：:])\s*(?:我(?:们)?)?(?:打算|准备|现在|这就|先|再|然后|接着)*"
    r"(?:把|拿|摸出|捡起|掏出|取|推门|开门|关门|进门|去|前往|回|走|等|查看|检查|递|交给|"
    r"请(?!问)|让|叫|帮我|替我)"
)
_DM_ASIDE = re.compile(
    r"^(?:(?:我)?(?:想问|请问|问)\s*)?(?:DM|主持人|裁判)(?=[：:，,\s])"
    r"|^(?:我)?(?:在)?(?:心[里中](?:问|想|寻思)|心想|暗想|默想|暗自(?:想|猜|怀疑))",
    re.IGNORECASE,
)
_QUESTION_WORD = re.compile(r"为什么|是不是|哪个|几(?:个|间)|什么(?:时候|地方)|是(?:谁|什么)|在哪[儿里]?")
_SENSORY_ATTEMPT = re.compile(
    r"闻闻|嗅|(?:贴|伏|附).{0,16}听|(?:趴|蹲).{0,12}闻|摸摸|(?:摸|碰|试).{0,12}(?:冷不冷|凉不凉|烫不烫)|翻翻"
)
_PHYSICAL_ATTEMPT = re.compile(
    r"^(?:我|试着|先|伸手|一把|一脚|用力|直接|慢慢)*"
    r"(?:掀|踹|砸|撬|吞|夺|抢|咬|舔|堵|推|打|捆|敲|扔|丢|关(?:上|紧)?门|护住|"
    r"把[^，,。！？]{1,24}?(?:吞|咽|扔|丢|掀|摔|烧|捆|关))"
)
_SCENE_INSPECTION = re.compile(r"(?:环顾|张望|(?:观|查|打量|看看?)(?:察|看)?)[^。！？]{0,6}(?:四周|周围|附近|眼前|环境)")
_INVENTORY_VERBS = {
    "take": ("拿", "取", "拾", "捡", "捞", "领", "抱起", "提起", "带上", "收起"),
    "place": ("放", "摆", "搁", "留在", "卸下", "搁下"),
}
_WAIT_VERBS = ("等", "守着", "留在", "待在", "休息", "歇", "睡")


def _grounded_inventory_action(plan, world, words):
    action = plan["action"]
    item_id = plan.get("item")
    if action == "place" and re.search(r"(?:衣|口)袋|兜里|袖口|(?:我|自己)的背包", words):
        return False
    matches = [(len(label), key) for key, item in world["items"].items()
               for label in (item["name"], *item.get("aliases", ())) if label and label in words]
    if matches:
        longest = max(length for length, _ in matches)
        named = {key for length, key in matches if length == longest}
        if named != {item_id}:
            return False
        item = world["items"][item_id]
        return declares_rule(words, (_INVENTORY_VERBS[action], (item["name"], *item.get("aliases", ()))))
    bare = re.fullmatch(r"(?:我)?(?:先|就)?(?:把它)?(?:放下|搁下|拿起来?|拾起来?|捡起来?)(?:它)?[。！!]?", words)
    if not bare:
        return False
    holder = "player" if action == "place" else plan.get("destination", world["player"]["location"]["id"])
    candidates = {key for key, item in world["items"].items() if item.get("holder") == holder and item.get("portable")}
    return candidates == {item_id} and declares_rule(words, (_INVENTORY_VERBS[action],))


def _ground_model_scene_action(plan, world, words, authorization):
    action = plan["action"]
    if action == "story_rule":
        rule = world["rules"][plan["rule"]]
        declaration = rule.get("declaration") or rule.get("local_intent")
        if declaration:
            if (declaration.get("request_to")
                    and not (matches_rule_intent(authorization, declaration)
                             and requests_named_performer(authorization, declaration, world["characters"]))):
                return {"action": "dm_adjudicate"}
        elif rule.get("verbs") and rule.get("objects"):
            inspection = rule.get("inspection")
            performed = inspection and declares_rule(authorization, (inspection["perform"], inspection["subject"]))
            if not performed and not declares_rule(authorization, (rule["verbs"], rule["objects"])):
                return {"action": "dm_adjudicate"}
    if action in _INVENTORY_VERBS and not _grounded_inventory_action(plan, world, authorization):
        return {"action": "dm_adjudicate"}
    if action == "inspect" and not plan.get("destination") and not _SCENE_INSPECTION.search(words):
        return {"action": "dm_adjudicate"}
    if action == "wait" and not declares_rule(authorization, (_WAIT_VERBS,)):
        return {"action": "dm_adjudicate"}
    if action == "attend" and not declares_rule(authorization, (("参加", "赴约", "听完", "等到", "接应车队"),)):
        return {"action": "dm_adjudicate"}
    if action in ("ask", "talk", "share"):
        if _PHYSICAL_ATTEMPT.match(words.strip()) and not re.search(r"[，,。；;]\s*(?:我)?(?:再|然后|顺便)?(?:问|对.+说|说)", words):
            return {"action": "dm_adjudicate"}
        if action == "ask" and (fact := plan.get("fact")):
            if not mentions_topic(authorization, world.get("questions", {}).get(fact, {})):
                plan.pop("fact")
        if action == "share" and not re.search(r"告诉|告知|转告|解释|说给|讲给|报告|说[：:]", authorization):
            return {"action": "dm_adjudicate"}
    return plan


def _spoken_question(plan, target, words):
    result = {"action": "talk", "target": target, "utterance": words}
    if plan.get("private") is True:
        result["private"] = True
    return result


def _recent_targets(recent, present):
    targets = set()
    for entry in reversed(recent):
        if entry.get("kind") == "player":
            break
        if entry.get("npc_id"):
            targets.add(entry["npc_id"])
    return targets or present


def _local_rule_intent(world, words):
    """Bind an authored on-site declaration before a model can infer travel."""
    here = world["player"]["location"]["id"]
    rules = [(key, local) for key, rule in world.get("rules", {}).items()
             if (local := rule.get("local_intent"))
             and not rule.get("probe_only")
             and (local.get("at") == here or here in local.get("places", ()))]
    if not rules or declared_destination(words, world["locations"]) not in (None, here):
        return None
    matches = [key for key, local in rules if matches_rule_intent(words, local)]
    if len(matches) == 1:
        return {"action": "story_rule", "rule": matches[0]}
    return None


def _local_scene_question(world, words, recent=()):
    """Keep a named speaker's local question separate from its subject's location."""
    if not world.get("scenario") or _CONTINUED_ACTION.search(words) or _SOCIAL_ACTION.search(words):
        return None
    if re.search(r"如果|假如|心想|不问|别问", words):
        return None
    tail = words.rstrip().rstrip("”」\"")
    if not (tail.endswith(("?", "？")) or _SPOKEN_QUESTION.search(tail)):
        return None
    target = _scenario_addressee(world, words, allow_approach=False)
    for followup in re.split(r"[。！？!?；;]\s*", words)[1:]:
        addressed = _scenario_addressee(world, followup, allow_approach=False)
        if addressed and addressed != target:
            return None
    present = {person["id"] for person in world["player"]["npcs"]}
    speaker = target
    if not speaker and len(present) == 1:
        speaker = next(iter(present))
    if speaker in present and not declared_destination(words, world["locations"]):
        if any(limit["speaker"] == speaker and (target or limit.get("implicit_addressee"))
               and mentions_witness_limit(words, limit) for limit in world.get("witness_limits", {}).values()):
            return _spoken_question({}, speaker, words)
        for topic in world.get("questions", {}).values():
            if (topic.get("local_question") and speaker in topic.get("testimony", {})
                    and any(phrase in words for phrase in (*topic.get("mentions", ()), *topic.get("disclosure_mentions", ())))):
                return _spoken_question({}, speaker, words)
    if target and len(re.findall(r"[？?]", words)) > 1:
        return _spoken_question({}, target, words)
    places = (label for place, name in world["locations"].items()
              for label in (name, *world.get("place_aliases", {}).get(place, ())))
    if not any(label in words for label in places):
        return None
    if target:
        return _spoken_question({}, target, words)
    if not (_PAST_QUESTION.search(words) or asks_for_recollection(words)):
        return None
    if not re.match(r"(?:刚才|先前|此前|之前|当时|(?:停电|断电|开车)前|昨[天晚夜]|(?:到底)?谁)", words):
        return None
    targets = _recent_targets(recent, present)
    if len(targets) != 1 or not targets.issubset(present):
        return None
    return _spoken_question({}, next(iter(targets)), words)


def _question_without_interpretation(world, recent, words):
    """When both model replies are unreadable, recover only a clear on-scene question."""
    if not world.get("scenario"):
        return None
    tail = words.strip().rstrip("”」\"。")
    if not (tail.endswith(("?", "？")) or _SPOKEN_QUESTION.search(tail)):
        return None
    if (re.search(r"[。！？!?；;\n]", tail[:-1]) or _QUESTION_THOUGHT.search(tail)
            or _QUESTION_ACTION.search(tail) or _SOCIAL_ACTION.search(tail)
            or declared_destination(tail, world["locations"])):
        return None
    present = {person["id"] for person in world["player"]["npcs"]}
    target = _scenario_addressee(world, words.strip(), allow_approach=False)
    if (target is None and len(present) == 1 and _recent_targets(recent, present) == present
            and not any(label in words for label in character_labels(world))):
        target = next(iter(present))
    return _spoken_question({}, target, words) if target in present else None


def _open_scene_adjudication(world, words):
    """Let the referee respond to pure thought and questions without an audience."""
    if not world.get("scenario"):
        return False
    words = words.strip()
    if _CONTINUED_ACTION.search(words) or _SOCIAL_ACTION.search(words):
        return False
    if _DM_ASIDE.match(words):
        return True
    if world["player"]["npcs"] or _QUESTION_ACTION.search(words):
        return False
    tail = words.rstrip("”」\"")
    return bool(tail.endswith(("?", "？")) or _SPOKEN_QUESTION.search(tail) or _QUESTION_WORD.search(tail))


def _social_intent(world, recent, words):
    """Resolve unambiguous social speech without depending on a referee response."""
    present = {person["id"] for person in world["player"]["npcs"]}
    if not present or _SOCIAL_ACTION.search(words) or _CONTINUED_ACTION.search(words):
        return None
    labels = character_labels(world)
    if not labels:
        return None
    names = "|".join(map(re.escape, sorted(labels, key=len, reverse=True)))
    addressed, utterance, body = None, words, words
    quotation = re.fullmatch(r"(?:我)?(?:跟|对|向|和)(" + names + r")(?:说|道)[：:]?\s*"
                             r"(?:“([^”]+)”|「([^」]+)」)[。！]?", words)
    if quotation:
        addressed, utterance = quotation[1], quotation[2] or quotation[3]
        body = utterance
    vocative = re.match(r"^(" + names + r")[，,：:]?\s*(.+)", body)
    thanks = re.match(r"^((?:谢谢|多谢|感谢)(?:你|您)?)(" + names + r")(?=[，,。！？!?；;…]|$)", body)
    name = None
    if vocative:
        name, body = vocative[1], vocative[2]
    elif thanks:
        name, body = thanks[2], thanks[1]
    if addressed and name and labels[addressed] != labels[name]:
        return None
    addressed = addressed or name
    if not (_COURTESY.match(body) or _FOLLOWUP_QUESTION.fullmatch(body)):
        return None
    if addressed:
        targets = labels[addressed]
    elif any(label in words for label in labels):
        # Names not recognized as a direct address are not a signal to pick a different person.
        return None
    else:
        # Carry a single speaker forward from the immediately preceding turn only.
        targets = _recent_targets(recent, present)
    if len(targets) != 1 or not targets.issubset(present):
        return None
    return _spoken_question({}, next(iter(targets)), utterance)


def _ground_scene_conversation(plan, world, words):
    """Keep a clear spoken question in the scene even if the model guesses a physical act."""
    target = _scenario_addressee(world, words)
    action = plan.get("action")
    if target and action in ("ask", "talk"):
        plan["target"] = target
    alternative = _CHOICE_QUESTION.match(words) and re.search(r"办法|还是|或者", words)
    tail = words.rstrip().rstrip("”」\"")
    question = tail.endswith(("?", "？")) or _SPOKEN_QUESTION.search(tail) or alternative
    if not question or _CONTINUED_ACTION.search(words):
        return plan

    present = {person["id"] for person in world["player"]["npcs"]}
    if alternative and not target and len(present) == 1:
        explicitly_named = any(label in words for label in character_labels(world))
        if not explicitly_named:
            target = next(iter(present))
            return _spoken_question(plan, target, words)
    if target not in present:
        return plan

    if action in ("inspect", "improvise"):
        return _spoken_question(plan, target, words)
    fact = plan.get("fact")
    if action == "ask" and fact and (not isinstance(fact, str) or fact not in world.get("facts", {})
                                     or _ASKING_ADVICE.search(words)):
        # A made-up topic or an opinion question is not a request for eyewitness testimony.
        return _spoken_question(plan, target, words)
    if action in ("ask", "talk") and not plan.get("utterance"):
        plan["utterance"] = words
    return plan


def _with_director_cues(proposal, cues):
    if proposal["action"] == "dm_adjudicate" or not isinstance(cues, list) or not cues:
        return proposal
    candidates = [cue_candidate(cue) for cue in cues[:4]]
    if proposal["action"] != "sequence":
        return {**proposal, "director_cues": candidates}
    steps = [(words, dict(step) if step else None) for words, step in proposal["steps"]]
    action_steps = [step for _, step in steps if step is not None]
    if not action_steps:
        return proposal
    for cue in candidates:
        npc_id = cue.get("npc_id")
        step = next((part for part in action_steps if npc_id and part.get("target") == npc_id), action_steps[0])
        step.setdefault("director_cues", []).append(cue)
    return {**proposal, "steps": steps}


class DMAgent:
    def __init__(self, client, model: str):
        self.llm = client
        self.model = model
        self.model_calls = 0
        self.model_latency_ms = 0.0
        self.used_dialogue_fallback = False

    @staticmethod
    def explicit_intent(world, player_text):
        resolvers = (station_visit, passenger_and_testimony, pickup_receipt.recall, note_relay.request, receipt_signature.intent, document_custody.resolve, exhibit_review.request, scene_observation.resolve, take_and_read, inspect_receipts, quoted_acceptance, clock_wait, meeting_intent, approach_container, attend_event, closing_request,
                     vehicle_encounter.intent, follow_departure, follow_trace, report_observation, named_guide, ask_about_group, read_group,
                     request_at_counter, show_inscription_copy, object_record, exhibit_intent, inspect_contents, requested_demonstration, favor_intent, addressed_question, addressed_handover,
                     addressed_lending, addressed_reclaim, attach_for_trial, assist_person, fulfill_offered_commission, perform_inspected_work, load_at_station, passenger_intent, pickup_after_travel, carrying_trip, travel_inquiry, route_question, rendezvous_request,
                     relay_receipt, _local_rule_intent)
        for resolve in resolvers:
            intent = resolve(world,player_text)
            if intent:
                return intent
        return None

    def ground_step(self, world, words, proposal):
        result = self._ground_step(world, words, proposal)
        return _with_director_cues(result, proposal.get("director_cues"))

    def _ground_step(self, world, words, proposal):
        explicit = self.explicit_intent(world,words)
        if explicit:
            return explicit
        if _open_scene_adjudication(world, words):
            return {"action": "dm_adjudicate"}
        local_question = _local_scene_question(world, words)
        if local_question:
            return local_question
        part = {k:v for k,v in proposal.items() if not k.startswith("_") and k != "director_cues"}
        if part["action"] == "dm_adjudicate":
            return {"action": "dm_adjudicate"}
        if part["action"]=="sequence":
            return {"action":"improvise"}
        if part["action"] in world.get("rules",{}):
            part.update(rule=part["action"],action="story_rule")
        elif part["action"]=="story_rule" and "rule" not in part and "rule_id" in part:
            part["rule"] = part["rule_id"]
        if world.get("scenario"):
            part = _ground_scene_conversation(part, world, words)
            # A model may infer that a named character or object implies a
            # visit. Only grounding against the player's words can move them.
            part.pop("destination", None)
            part.pop("site", None)
        part = concrete_action(ground_plan(part,world,words),world,words)
        if part.get("action")=="story_rule" and part.get("rule") not in world.get("rules",{}):
            return {"action":"improvise"}
        if world.get("scenario") or part["action"] in ("story_rule","fold") or part.get("site"):
            part = enforce_scope(part,world,words)
            context = proposal.get("_clause_source", words)
            if world.get("scenario") and part.get("destination") and context != words:
                whole = enforce_scope(ground_plan({"action": "move"}, world, context), world, context)
                if (whole.get("destination"), whole.get("site")) != (part["destination"], part.get("site")):
                    part.pop("destination", None)
                    part.pop("site", None)
            if world.get("scenario") and part["action"] == "move" and not part.get("destination"):
                return {"action": "dm_adjudicate"}
            if world.get("scenario") and part.get("destination") in (None, world["player"]["location"]["id"]):
                if part["action"] == "reflect" or (part["action"] == "inspect" and _SENSORY_ATTEMPT.search(words)):
                    return {"action": "dm_adjudicate"}
            if world.get("scenario"):
                part = _ground_model_scene_action(part, world, words, context)
            return part
        if not (part.get("action") in {"ask","talk"} and re.search(r"(?:该|要|能|应当).{0,6}(?:给谁|由谁|归谁|找谁)",words)):
            part = explicit_action(part,words,world)
        return enforce_scope(clean_entities(part,world,words),world,words)

    def propose(self, world: dict, recent: list, player_text: str) -> dict:
        explicit = self.explicit_intent(world,player_text)
        if explicit:
            return explicit
        if _open_scene_adjudication(world, player_text):
            return {"action": "dm_adjudicate"}
        if world.get("scenario"):
            local_question = _local_scene_question(world, player_text.strip(), recent)
            if local_question:
                return local_question
            social = _social_intent(world, recent, player_text.strip())
            if social:
                return social
        scene = world["player"]
        catalog = {"时间":scene["time"], "地点":scene["location"]["id"], "在场":scene["npcs"],
                   "地点目录":world["locations"],
                   "人物目录":{k:[v["name"],v.get("role",""),v["place"]] for k,v in world["characters"].items()},
                   "物品目录":{k:v["name"] for k,v in world["items"].items()},
                   "已知线索":{c["id"]:c["text"] for c in scene["clues"]},
                   "前文（仅供解析指代）":[{key: entry[key] for key in ("speaker", "text")}
                                     for entry in recent[-3:]]}
        catalog["本回合在场者可兑现的提议"] = [r["offer"] for r in world.get("rules",{}).values()
                              if r.get("offer") and r.get("speaker") in {n["id"] for n in scene["npcs"]}]
        catalog["剧本行动"] = {k:r["intent"] for k,r in world.get("rules",{}).items()}
        catalog["可商量的条件"] = {k:[v["speaker"],v["terms"]] for k,v in world.get("agreements",{}).items()}
        catalog["谈过的约"] = scene.get("agreements",[])
        if world.get("scenario"):
            catalog["证词目录"] = {key: topic.get("subjects", []) for key, topic in world.get("questions", {}).items()}
        else:
            catalog["证词目录"] = {key: fact["text"] for key, fact in world["facts"].items() if not key.startswith("alias:")}
            for label, key in (("剧本动作说明", "actions"), ("可用技巧", "techniques"), ("等待时机", "until")):
                if world.get(key):
                    catalog[label] = world[key]
        instruction = REFEREE + "\n" + _EXTRA_INTENTS
        request = [{"role":"system", "content":instruction + "\n参考字典：" + json.dumps(catalog, ensure_ascii=False)},
                   {"role":"user", "content":player_text}]
        for attempt in range(2):
            self.model_calls += 1
            started = monotonic()
            try:
                raw = self.llm.call(request, self.model, response_format={"type": "json_object"},
                                    max_tokens=450, temperature=0.1)
            except ModelOutputError:
                raw = ""
            finally:
                self.model_latency_ms += (monotonic() - started) * 1000
            try:
                response = model_object(raw) if isinstance(raw, str) else {}
                proposal = response.get("proposal", response)
                if isinstance(proposal, dict) and isinstance(proposal.get("action"), str):
                    cues = response.get("director_cues", proposal.get("director_cues"))
                    proposal = {k: v for k, v in proposal.items() if k != "director_cues" and not k.startswith("_")}
                    if proposal["action"] == "dm_adjudicate":
                        proposal = {"action": "dm_adjudicate"}
                    result = self._interpret(world, scene, player_text, proposal)
                    return _with_director_cues(result, cues)
            except (ValueError, TypeError):
                pass
            if not attempt:
                request.append({"role": "user", "content": "请返回仅含单项 action 等字段的 JSON 对象。"})
        if local_question := _question_without_interpretation(world, recent, player_text):
            self.used_dialogue_fallback = True
            return local_question
        return {"action": "dm_adjudicate"}

    def _interpret(self, world, scene, player_text, proposal):
        for phrase,instant in world.get("time_phrases",{}).items():
            if re.search(r"(?:休息|等|歇|睡)到"+re.escape(phrase),player_text) and not re.search(r"如果|假如|要是|不|别|吗|？",player_text):
                timing = {"until_minute":instant} if isinstance(instant,int) else {"until":instant}
                return enforce_scope({"action":"wait",**timing},world,player_text)
        if re.fullmatch(r"(?:我)?(?:同意|答应(?:.{0,8}的约定)?|成交|说定了)[了。！]?",player_text.strip()):
            pending = [a["id"] for a in scene.get("agreements",[]) if a["status"]=="等你答复"
                       and world["agreements"][a["id"]]["speaker"] in {n["id"] for n in scene["npcs"]}]
            if len(pending)==1:
                key=pending[0]
                return {"action":"agreement","agreement":key,"mode":"accept","target":world["agreements"][key]["speaker"]}
        if (not world.get("scenario") and re.search(r"我(?:向[^，。]{1,8})?(?:保证|发誓|许诺|承诺)",player_text)
                and re.search(r"保密|不.{0,8}(?:外传|说出去|泄露|往外传)",player_text)):
            return {"action":"promise","target":proposal.get("target"),"statement":player_text}
        handover = addressed_handover(world,player_text)
        if handover:
            return handover
        loan = loan_intent(proposal,world,player_text)
        if loan:
            return loan
        trial = trial_intent(proposal,world,player_text)
        if trial:
            return trial
        invitation = invitation_intent(proposal,world,player_text)
        if invitation:
            return invitation
        conversation = agreement_intent(proposal,world,player_text)
        if conversation:
            return conversation
        errand = errand_intent(proposal,world,player_text)
        if errand:
            return errand
        if proposal["action"] == "agreement":
            proposal = {"action":"ask","target":proposal.get("target"),"utterance":player_text}
        steps = safe_clauses(proposal,player_text,world)
        if steps:
            return {"action":"sequence","steps":[(words,{**part,"_model_hint":True}) for words,part in steps]}
        return self.ground_step(world,player_text,proposal)
