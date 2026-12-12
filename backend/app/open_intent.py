"""Ground clear utterances and observations before asking the DM to improvise."""
import re
from dataclasses import dataclass, field

from open_world import RulingError, folded


_DURATION = re.compile(r"半(?:个)?小时|([0-9０-９一二两三四五六七八九十〇零]+)\s*分钟")
_DIGITS = "零一二三四五六七八九"
_WAIT = re.compile(r"^(?:那|好[，,]?)?(?:我\s*)?(?:(?:坐|躺|留|站|待)(?:在)?[^，。！？；]{0,14}?(?:上|下|里|边|原地))?"
                   r"(?:先|再|继续|就|静静地|默默地|耐心地|干)?等(?:等|待|会|一会|一阵|片刻|到|[，。！。\s]|$|[半\d一二两三四五六七八九十])")
_LOOK = re.compile(r"^(?:我)?(?:先|只|试着|想)?(?:把头探出|伸头|探头|往外瞄|往外看|向外望|从[^，。]{1,14}往外看)")
_SEARCH = re.compile(r"^(?:我)?(?:先|仔细|认真)?(?:翻找|翻查|翻一下|翻看|翻翻|搜查|搜一搜|搜一遍|"
                     r"掀开|检查一下|搜(?:索)?一下|(?:蹲下|弯腰)(?:看|瞧))")
_MOVE = re.compile(r"^(?:我)?(?:想|先|再|继续|试着|打算)?(?:沿着?|顺着?|走(?:到|向|出|进|过去|往)?|"
                   r"去|前往|钻(?:出|进|过去)|爬(?:出|进|过去)|跑(?:到|向|去)|往)")
_EXIT = re.compile(r"^(?:走出|冲出|跑出|出门|出去)(?!前|之前|口|的)")
_ENTER_AFTER_OPEN = re.compile(r"(?:门|锁)(?:后|再|然后|直接|就|并)*(?:走|冲|迈|钻)?进(?:去|来|门|入|$)")
_LOOK_AROUND = re.compile(r"瞅(?:瞅|一瞅|一下|看)?(?:周围|周边|四周|这里|房间)?")
_DOOR_EXIT = re.compile(r"^(?:我)?(?:先|再)?(?:打开|拉开|推开|开)门[，,、\s]*"
                        r"(?:再|然后|接着)?(?:出去|走出|走去)")
_WHERE = re.compile(r"(?:在哪(?:里|儿)?|去哪了|去了哪里|还(?:在|没在)这)[。！!？?\s]*$|"
                    r"(?:人|女人|男人|姑娘|旅客|乘务员|师傅|(?<![管随理别])[他她])呢[。！!？?，,]|"
                    r"(?<![管随理别][他她它])呢[？?]")
_WHERE_ACTION = re.compile(r"(?:^|[，,。；;])\s*(?:我)?(?:先|再)?(?:把.{1,20}(?:塞|藏|放|拿|递)|"
                           r"(?:躺下|睡觉|(?:打|推|拉)?开门|关门|出去|走出|敲门)(?!的))")
_INDIRECT = re.compile(r"^(?:我)?(?:想|轻声|低声|悄悄|先|压低声音|小声|贴近|凑近)*(?:问(?:问|一下|向)?|对|跟|向|冲|朝|喊|请|拜托)")
_QUIET = re.compile(r"悄悄|贴耳|耳语|压低声音|低声|小声|轻声")
_QUOTED = re.compile(r"^[“「『](.+)[”」』][。！？!?]?$", re.S)
_SLEEP = re.compile(
    r"(?:我)?(?:继续|接着|先|再|一直|就){0,2}"
    r"(?:(?:(?:躺下|躺着|闭眼|闭上眼)(?:来)?)?睡(?:觉|一觉|一会儿?|会儿?)?|"
    r"躺(?:下|着|平|一会儿?)?|闭眼|闭上眼|打个?盹|眯一会儿?|装睡|闭目养神)"
    r"(?:(?:一直)?(?:睡)?到(.+))?"
)
_REST_ASIDE = re.compile(r"(?:我)?(?:管[他她它]呢|不理[他她它]|翻(?:了)?个身|脱(?:了)?鞋(?:准备躺下)?|谁来都不开(?:门)?)")
_ROOM_STASH = re.compile(
    r"(?:我)?把(.{1,24}?)(往|塞进|塞到|藏进|藏在|藏到|放进|放到|掖进)"
    r"(枕头底下|枕头下|枕下|床底|床下|被子底下|被窝里|褥子下|褥子底下|行李架|窗帘后|抽屉里)"
    r"(一?塞|藏|放|掖)?"
)
_PERSONAL_STASH = re.compile(
    r"(?:我)?把(.{1,24}?)(?:塞进|藏进|放进|掖进)(?:我自己的|我的|自己的|我身上的)?(袜筒|裤袋|衣袋|口袋)"
)
_WAIT_UNTIL = re.compile(
    r"(?:^|[，,。；;])\s*(?:然后|接着)?(?:那我|那就|我)?(?:就?在(?P<place>[^，,。；;]{1,18}?))?"
    r"(?:坐着|躺着|留着)?(?:一直|继续|先|再|就){0,2}(?:睡到|等(?:待)?(?:到|(?=\s*[\d一二两三四五六七八九十零〇]+[:：点時时])))"
    r"\s*(?P<target>[^，,。；;！？!?]+)"
)
_WATCH_REPLY = re.compile(r"看看?(?:他|她|大家|对方|铁警|警察)们?(?:怎么说|怎么做|的反应)")
_STAY_BEFORE_WAIT = re.compile(
    r"(?:我)?(?:还是|依然|继续)?(?:不|先不)(?:开门|出门|出去|动|应声|出声|搭腔|理会)"
    r"(?:[，,、]?也?(?:不|没)(?:开门|出门|出去|动|应声|出声|搭腔|理会))?"
)
_LATCH_BEFORE_WAIT = re.compile(
    r"(?:我)?(?:关(?:上|好|紧)?门[，,、\s]*(?:再|然后)?)?(?:从里面)?"
    r"(?:插|扣|拴)(?:上|好)?(?:门闩|内闩|门栓)"
)
_HOUR = re.compile(r"([0-9０-９零〇一二两三四五六七八九十]+)(?:[:：]|(?:点|時|时))"
                   r"([0-9０-９零〇一二两三四五六七八九十]+|半)?")
_KNOCK = re.compile(r"(?:敲(?:了|一敲|一下|几下|重重地)?|拍(?:了|一拍|一下|几下)?)[^，。！？]{0,18}门|拍门|敲门")

_QUOTE_SPAN = re.compile(r'“[^”]*”|‘[^’]*’|「[^」]*」|『[^』]*』|"[^"]*"')
_CONDITION = re.compile(r"如果|要是|假如|假设|倘若|若|除非|万一|只有|等.{0,24}(?:才|再|就)")
_CONTINGENT_WAIT = re.compile(r"(?:等(?:待)?到|等[^，,]{1,18}(?:以后|之后|走了|来了))")
_SPEECH_ACT = re.compile(r"(?:我)?(?:低声|悄悄|压低声音)?(?:对|跟|向|请|拜托|让|问|告诉|说|喊|你|您)")
_SITUATIONAL_QUESTION = re.compile(r"发生什么|怎么回事|怎么了|什么情况|出什么事|谁在里面")
_ITEM_QUERY = re.compile(r"(?:里面?|内|上|中)(?:有|是|写着?|画着?|装(?:着|了)?)什么|写的什么|是什么(?:药|东西|字|内容)")
_DISPLAY = re.compile(r"出示|亮出|亮明|给.{1,16}?看(?!守|管|门)")
_LOCAL_SPOT = re.compile(r"角落|墙角|窗边|窗旁|门边|桌旁|桌边|床边|床脚|炉边|柜边|地上|脚边")
_OMITTED_ITEM = re.compile(r"^(?:它|这个|那个|这件|那件|刚才(?:那个|那件|发现的|拿到的))$")
_INSPECT_REFERENCE = re.compile(r"(?:仔细)?(?:看|查|检查|查看)(?:看|一下)?(?:它|这个|那个)")
_PRONOUN_NPC = re.compile(r"^(?:他|她|你|您|那个人|刚才那人)$")
_PRONOUN_ADDRESS = re.compile(r"(?:问|对|跟|给|告诉)(?:他|她|你|您)")
_OMITTED_PLACE = re.compile(r"^(?:去|走到|过去|往)(?:那里|那儿|那边|这里|这边)?(?:看看|看一下)?$")
_FOCUSED_LOOK = re.compile(r"(?:往(?:那里|那儿|那边)看|看看那边)")
_OMITTED_DOOR = re.compile(r"^(?:打开看看|打开|开门|关门|关上门|锁门|上闩|扣上门闩|把门(?:关上|打开|锁上))$")
_NUMBERED_PLACE = re.compile(r"(?<!\d)\d+号(?=看|门|$)")
_ACTION_PREFIX = re.compile(r"^(?:(?:那我|那就|我(?=.{1})|然后|接着|之后|继续|先|再|就|试着|打算|想|直接|自己|小心地|轻轻地|从里面)\s*)+")
_NEGATED = re.compile(r"^(?:还|暂时)?(?:不|没|别|并未|未曾|拒绝|取消)|^把.{0,24}?(?:不|没|别)(?=藏|放|拿|塞|给|递|出示)")
_QUESTION = re.compile(r"^(?:能不能|可不可以|是否|是不是|怎么|怎样|为什么|我该)|(?:吗|么|如何)$")
_FINISH = re.compile(
    r"(?:我(?:想要?|要|决定|打算)?|请(?:帮我)?)?(?:现在|就)?"
    r"(?:结束(?:本局|这局|这一局|这场跑团|本次跑团)(?:游戏|跑团)?|(?:本局|这局)到此为止|就此收场)(?:吧|了)?"
)
_ASK_FINISH = re.compile(r"(?:我想|就)?(?:结束|收场|到此为止)(?:吧|了)?|这局结束吧")
_CONFIRM_FINISH = re.compile(r"(?:是的?|好[的吧]?|确认|确定|对|嗯|没错|结束)(?:[，,]?(?:确认)?结束(?:本局|这局)?)?")
_CANCEL = re.compile(r"(?:算了|取消|不要?|不了|先不|别|继续(?:玩|游戏)?)(?:结束(?:本局|这局)?)?")


def closing_request(text, confirming=False):
    # Match the entire, unmodified utterance. A quoted line, question or conditional
    # must never be able to close the session, even with a confirmation outstanding.
    line = text.strip().rstrip("。！!").strip()
    if _FINISH.fullmatch(line) or confirming and _CONFIRM_FINISH.fullmatch(line):
        return "finish"
    if _ASK_FINISH.fullmatch(line):
        return "confirm"
    if _CANCEL.fullmatch(line):
        return "cancel"
    return None


_ACTION_TOOLS = (
    (re.compile(r"(?:走|去|过去|前往|离开|进|钻|爬|跑|返回|回到|回(?!答|应|头|忆|想|话)|往|沿|顺着|跟上|挤进|绕到|踏进|扶着.{0,18}(?:走|往|沿))"),
     {"move", "create_location"}),
    (re.compile(r"(?:开.{0,16}门|打开|强开|推开|推门|拉开(?:门|[^闩])|撬开|把.{1,20}门(?:打开|推开|拉开))"), {"open"}),
    (re.compile(r"(?:关(?:门|上|好|紧)|合上门|扣上门闩|插上内闩|把.{1,20}门(?:关|合))"), {"close"}),
    (re.compile(r"(?:锁|上锁|反锁|扣|插|拴).{0,14}(?:门|闩|栓)|^(?:锁上|上锁|反锁|上闩)$"), {"close", "lock"}),
    (re.compile(r"(?:开锁|解锁|(?:拨开|拉开|拉回|解开|拉掉).{0,10}(?:闩|栓)|用.{1,24}(?:钥匙|钥匙串).{0,10}(?:开|解))"), {"unlock"}),
    (re.compile(r"(?:探头|把头探|伸头|看|看看|望|观察|瞧|瞅|瞄|往外看|听|仔细看|察看|查看|检查|翻|搜|掀开|蹲下|弯腰|打开)"),
     {"peek", "inspect"}),
    (re.compile(r"(?:找|叫|敲(?!窗|玻璃)|拍门|打听|留意到|看看.{0,12}(?:谁|有没有人))"), {"create_npc"}),
    (re.compile(r"(?:找|借)(?:一|个|块|些|根|点|件|张|把)"), {"create_item"}),
    (re.compile(r"(?:(?:从|在)[^，。]{1,18}?)?(?:拿起|拿出|拿|取|捡|拾|收起|找回|找到.{0,12}拿|偷|摸出|抽出|把.{1,24}(?:拿|取|捡|拾|找回))"), {"take"}),
    (re.compile(r"(?:出示|亮出|亮明|拿出.{0,20}(?:给|示|亮)|递上|递给|把.{1,24}(?:出示|亮给|给.{0,8}看|拿出来.{0,8}给.{0,8}看))"), {"show"}),
    (re.compile(r"(?:递|交|送给|给.{0,12}(?:一|钥匙|车票)|塞进.{1,24}(?:兜|袋)|把.{1,24}(?:递|交|给|塞))"), {"transfer"}),
    (re.compile(r"(?:丢|扔)(?:下|掉|在|到|进)?|放(?:下|掉|在|到|回)|留(?:下|在)|"
                r"(?:走|去|到|退|站|蹲|弯腰|在|往).{0,14}(?:丢|扔|放下|放在|放到|留下|留在)|"
                r"把.{1,24}(?:丢|扔|放下|放在|放到|留下|留在)"), {"drop"}),
    (re.compile(r"(?:藏|收好|藏好|把.{1,24}(?:藏|放|掖|塞|往))"), {"hide"}),
    (re.compile(r"(?:擦|撕|折|涂|划|点燃|点上|踩|毁|剪|缠|包扎|拆|修|把.{1,24}(?:擦|撕|折|涂|点|剪|拆))"), {"alter_item"}),
)


@dataclass
class PlayerIntent:
    clauses: tuple[str, ...]
    speech: bool
    finish: bool
    utterance: str = ""
    clarification_candidates: tuple[str, ...] = field(default=(), init=False)

    @classmethod
    def parse(cls, text):
        unquoted = _QUOTE_SPAN.sub(" ", text)
        speech = unquoted != text
        clauses = []
        for sentence, punctuation in re.findall(r"([^。！？!?；;\n]+)([。！？!?；;\n]?)", unquoted):
            if punctuation in ("？", "?"):
                stripped = sentence.strip()
                speech |= bool(_SPEECH_ACT.match(stripped) or _SITUATIONAL_QUESTION.search(stripped))
                clause = _ACTION_PREFIX.sub("", stripped)
                if (clause and not (_NEGATED.match(clause) or _CONDITION.match(clause) or _SPEECH_ACT.match(stripped))
                        and _ITEM_QUERY.search(clause)):
                    clauses.append(clause)
                continue
            for fragment in re.split(r"[，,、]", sentence):
                fragment = fragment.strip()
                clause = _ACTION_PREFIX.sub("", fragment)
                if _CONDITION.match(clause):
                    break
                if _SPEECH_ACT.match(fragment) and not clause.startswith(("跟上", "跟着", "向外望", "向外看")):
                    speech = True
                    if clause.startswith(("喊", "问")):
                        clauses.append(clause)
                    break
                if re.search(r"(?:^|[并再又就和])(?:叫|喊|招呼|告诉|提醒)", fragment) or _SITUATIONAL_QUESTION.search(fragment):
                    speech = True
                if clause and not (_NEGATED.match(clause) or (_QUESTION.search(clause) and not _ITEM_QUERY.search(clause))):
                    clauses.append(clause)
                    if _CONTINGENT_WAIT.match(clause):
                        break
        return cls(tuple(clauses), speech, closing_request(text) == "finish", unquoted)

    def clause_for(self, world, call, start=0, focus=None):
        self.clarification_candidates = ()
        if not isinstance(call, dict) or not isinstance(call.get("tool"), str):
            return None
        tool, args = call["tool"], call.get("args")
        if not isinstance(args, dict):
            return None
        # Only write a completed proposal back after the whole candidate is authorized.
        if tool == "speak":
            if not self.speech and not directed_speech(world, self.utterance, focus):
                return None
            proposed = dict(args)
            ok, choices = _speech_target(world, proposed, self.utterance, focus)
            self.clarification_candidates = choices
            if ok:
                args.update(proposed)
                return start
            return None
        candidates = {}
        for index, clause in enumerate(self.clauses[start:], start):
            if tool not in _clause_tools(clause):
                continue
            proposed = dict(args)
            ok, choices = _bind_targets(world, tool, proposed, clause, focus)
            candidates.update(dict.fromkeys(choices))
            if ok and _authorized_target(world, tool, proposed, clause, focus):
                args.update(proposed)
                return index
        self.clarification_candidates = tuple(candidates)
        return None

    def has_tool_intent(self) -> bool:
        return self.speech or self.finish or any(_clause_tools(clause) for clause in self.clauses)


def _clause_tools(clause):
    if _ITEM_QUERY.search(clause):
        return {"inspect"}
    if (_WATCH_REPLY.fullmatch(clause) or re.match(r"用.{1,20}钥匙(?:不|别|没|不要)(?:打)?开", clause)
            or re.match(r"[敲拍]完", clause)):
        return set()
    if _FOCUSED_LOOK.fullmatch(clause) or _LOOK_AROUND.fullmatch(clause):
        return {"peek"}
    tools = {tool for pattern, allowed in _ACTION_TOOLS if pattern.match(clause) for tool in allowed}
    if _DISPLAY.search(clause):
        tools.discard("transfer")
        tools.add("show")
    wait = re.sub(r"^在.{1,18}?(?:里|内|外|边|旁|上|下|原地)(?=等|待|睡)", "", clause)
    if _WAIT.match(wait) or _WAIT_UNTIL.match(wait) or _SLEEP.fullmatch(wait):
        tools.add("wait")
    if _EXIT.match(clause):
        tools.update(("move", "open"))
        tools.discard("create_location")
    if (_KNOCK.match(clause) or ("move" in tools and _KNOCK.search(clause))) and not _reported_knock(clause):
        tools.update(("knock", "create_npc"))
    if "move" in tools and re.search(r"找|问|喊", clause):
        tools.add("create_npc")
    if clause.startswith(("喊", "问")):
        tools.add("create_npc")
    if re.match(r"用.{1,24}(?:开|解).{0,10}(?:门|锁)", clause):
        tools.add("open")
    if "open" in tools and (_ENTER_AFTER_OPEN.search(clause) or re.match(r"(?:打开|推开|拉开|推)门(?:再)?(?:走出|出去)", clause)):
        tools.add("move")
    if re.search(r"(?:钻|爬|走|跑).{0,16}(?:进|出)", clause) and "move" in tools:
        tools.add("open")
    if _LATCH_BEFORE_WAIT.fullmatch(clause) or ("close" in tools and re.search(r"[扣插拴].{0,6}(?:闩|栓)", clause)):
        tools.update(("close", "lock"))
    if _LOOK.match(clause):
        tools.add("peek")
    if _SEARCH.match(clause):
        tools.add("inspect")
    return tools


def _focused(pool, focus, key):
    if focus and focus.get(key):
        return {entity: label for entity, label in pool.items() if entity in focus[key]}
    return pool


def _select(args, key, pool, *, omitted, resolve=None):
    if len(pool) != 1:
        return False, tuple(pool.values()) if len(pool) > 1 else ()
    selected = next(iter(pool))
    proposed = args.get(key)
    if proposed is not None and not omitted.fullmatch(str(proposed)):
        if (resolve(proposed) if resolve else proposed) != selected:
            return False, ()
    args[key] = selected
    return True, ()


def _item_pool(world, tool, args):
    visible = world.visible_items("player")
    if tool in {"drop", "hide", "show"}:
        return {item: obj["name"] for item, obj in visible.items() if obj["holder"] == "player"}
    if tool == "take":
        own_hidden = world.retrievable_hidden("player") if hasattr(world, "retrievable_hidden") else {}
        if args.get("method", "pick_up") == "pick_up":
            pool = {item: obj["name"] for item, obj in visible.items()
                    if obj["holder"] == world.location and not obj.get("fixed")}
            pool.update({item: obj["name"] for item, obj in own_hidden.items() if obj["holder"] == world.location})
            return pool
        if args["method"] == "container":
            # The container alone does not tell the player which objects are in it.
            seen = {item: holder for note in world.knows("player") if note["kind"] == "observation"
                    for item, holder in note.get("holdings", {}).items()}
            pool = {item: obj["name"] for item, obj in world.state["items"].items()
                    if obj["holder"] in visible and seen.get(item) == obj["holder"]
                    and not (obj.get("hidden") or obj.get("fixed") or obj.get("concealed_from_holder"))}
            pool.update({item: obj["name"] for item, obj in own_hidden.items() if obj["holder"] in visible})
            return pool
        return {}
    return {item: obj["name"] for item, obj in visible.items()}


def _item_aliases(world, item_id):
    return tuple(world.seed.get("items", {}).get(item_id, {}).get("aliases", ())) if world is not None else ()


def _named_items(pool, text, world=None):
    key = folded(text)
    exact = {item: name for item, name in pool.items()
             if folded(name) in key or folded(item) in key
             or any(folded(alias) in key for alias in _item_aliases(world, item))}
    if exact:
        return exact
    return {item: name for item, name in pool.items() if len(folded(name)) >= 2 and folded(name)[-2:] in key}


def _named_keys(world, clause):
    return _named_items({item: obj["name"] for item, obj in world.visible_items("player").items()
                         if obj["holder"] == "player" and obj.get("key")}, clause)


def _inspect_target(world, args, clause, query, focus):
    if args.get("target") is not None or (args.get("item") is not None and args.get("within") is not None):
        return False, ()
    # A free-form search, including a substituted room search, cannot answer an item query.
    if args.get("search") is not None and args.get("within") is None:
        return False, ()
    pool = _item_pool(world, "inspect", args)
    reference = clause[:query.start()] if query else clause
    named = _named_items(pool, reference)
    omitted = re.sub(r"^(?:看看?|查看|检查|想知道)(?:一下)?", "", reference).rstrip("的")
    if named:
        pool = named
    elif focus is not None and (not omitted or _OMITTED_ITEM.fullmatch(omitted) or not query):
        if omitted and not focus.get("items"):
            return False, ()
        pool = _focused(pool, focus, "items")
    else:
        return False, ()
    key = "within" if args.get("within") is not None else "item"
    ok, choices = _select(args, key, pool, omitted=_OMITTED_ITEM)
    return ok, choices


def _reply_audience(world, text, focus):
    """Resolve an unaddressed reply from the live scene, not from names in testimony."""
    if not re.search(r"你|您|^少(?:来|拿|跟我|给我)", text):
        return None
    if re.search(r"^(?:主持人|旁白|DM|我心想|我想起|我回忆|我暗想|我在想|我想想)|^[（(].*[）)]$", text, re.I):
        return []
    indirect = _INDIRECT.match(text)
    if re.search(r"[（(「“『\"]", text) or (indirect and not text[indirect.end():].startswith(("你", "您"))):
        return None
    if any(text.startswith(name) and text[len(name):len(name)+1] in "，,：:！! 您你"
           for p in world.people.values() for name in (p["name"], p["role"], *p.get("aliases", ()))):
        return None
    if any(_clause_tools(c) for c in PlayerIntent.parse(text).clauses):
        return None
    local = world.here("player")
    if "你们" in text or "您们" in text:
        return local if not quiet_speech(text) else []
    recent = (focus or {}).get("npcs", ())
    if local:
        return [a for a in local if a in recent] or local
    if not quiet_speech(text) and recent:
        audible = world.visible_places("player")
        return [a for a in recent if world.position(a) in audible]
    return []


def _speech_target(world, args, text, focus, *, infer=False):
    if focus is None:
        return True, ()
    local = world.here("player")
    audible = set(world.visible_places("player"))
    people = local if args.get("quiet") or args.get("medium") != "call" else [
        actor for actor in world.people if world.position(actor) in audible or actor in local
    ]
    named = addressed_actor(world, text, world.people)
    if named and "你们" not in text and "您们" not in text:
        return _select(args, "to", {named: world.name(named)} if named in people else {},
                       omitted=_PRONOUN_NPC, resolve=world.resolve_actor)
    if not infer and (audience := _reply_audience(world, text, focus)) is not None:
        if not audience:
            return False, ()
        if "你们" in text or "您们" in text:
            args.update(to=None, medium="local", quiet=False)
            return True, ()
        args.update(medium="local" if local else "call", quiet=quiet_speech(text))
        return _select(args, "to", {a: world.name(a) for a in audience},
                       omitted=_PRONOUN_NPC, resolve=world.resolve_actor)
    pronoun = _PRONOUN_ADDRESS.search(text)
    if pronoun and not focus.get("npcs"):
        return False, ()
    if not (infer or focus.get("npcs") or pronoun or _SITUATIONAL_QUESTION.search(text)):
        return True, ()
    pool = _focused({actor: world.name(actor) for actor in people}, focus, "npcs")
    return _select(args, "to", pool, omitted=_PRONOUN_NPC, resolve=world.resolve_actor)


def _refers_to_item(clause):
    return re.search(r"(?:把|拿|取|捡|藏|丢|放|出示)(?:它|这个|那个|这件|那件|刚才那个)(?:$|[给拿取藏放丢])", clause)


def _omits_item(tool, clause):
    if _refers_to_item(clause):
        return True
    patterns = {
        "take": r"(?:拿上|拿起(?:来)?|拿走|捡起来?|捡走|取走|收起|拿|捡)",
        "show": r"(?:出示|给.{1,16}看看?|拿给.{1,16}看看?)",
        "drop": r"(?:丢下|放下|扔下|丢掉|留下)(?:放在|在|到)?(?:角落|地上|脚边)?",
        "hide": r"(?:藏起来|藏好|收好|藏下|藏在(?:身上|口袋里|袜筒里))",
    }
    return bool(re.fullmatch(patterns[tool], clause))


def _known_door(world, passage):
    if not isinstance(passage, str):
        return None
    try:
        return world._door("player", passage)
    except RulingError:
        return None


def _bind_targets(world, tool, args, clause, focus):
    if tool == "drop":
        if spot := _LOCAL_SPOT.search(clause):
            args["where"] = spot[0]
        elif world.resolve_place("player", args.get("where")) not in (None, world.location):
            return False, ()
    query = _ITEM_QUERY.search(clause)
    focused_inspection = focus is not None and (
        _INSPECT_REFERENCE.fullmatch(clause)
        or (clause in ("打开", "打开看看") and focus.get("items") and not focus.get("places"))
    )
    if tool == "inspect" and (query or focused_inspection):
        return _inspect_target(world, args, clause, query, focus)
    if focus is not None and tool in {"move", "peek", "open", "close", "lock"}:
        if (tool == "move" and _OMITTED_PLACE.fullmatch(clause)) or (tool == "peek" and _FOCUSED_LOOK.fullmatch(clause)):
            if not focus.get("places") and re.search(r"那里|那儿|那边|这里|这边", clause):
                return False, ()
            neighbors = {other for key, other, _ in world.neighbors(world.location)
                         if world.known_passage("player", key)}
            places = neighbors
            if tool == "move":
                places = {place for place in neighbors.union(world.state["discovered"])
                          if world._route(world.location, place, blocked=False, actor="player")}
            pool = {place: world.place_name(place) for place in sorted(places)}
            key = "to" if tool == "move" else "towards"
            return _select(args, key, _focused(pool, focus, "places"), omitted=re.compile(r"那里|那儿|那边"),
                           resolve=lambda place: world.resolve_place("player", place))
        if tool in {"open", "close", "lock"} and _OMITTED_DOOR.fullmatch(clause):
            if clause in ("打开", "打开看看") and focus.get("items") and not focus.get("places"):
                return False, ()
            pool = {key: edge["name"] for key, other, edge in world.neighbors(world.location)
                    if edge.get("name") and world.known_passage("player", key)
                    and (not focus.get("places") or key in focus["places"] or other in focus["places"])
                    and (tool != "open" or not edge.get("locked"))
                    and (tool != "lock" or edge.get("bolt_from") == world.location)}
            def door_key(value):
                door = _known_door(world, value)
                return next((key for key, _, edge in world.neighbors(world.location) if edge is door), None)
            return _select(args, "passage", pool, omitted=re.compile(r"它|这扇门|那扇门"), resolve=door_key)
    if focus is None or tool not in {"take", "drop", "hide", "show"}:
        return True, ()
    pool = _item_pool(world, tool, args)
    named = _named_items(pool, clause, world)
    if not named and not _omits_item(tool, clause):
        return True, ()
    if not named and _refers_to_item(clause) and not focus.get("items"):
        return False, ()
    if tool == "show":
        ok, choices = _speech_target(world, args, clause, focus, infer=True)
        if not ok or args.get("to") not in world.here("player"):
            return False, choices
        officer = world.state.get("boarding", {}).get("actor")
        if args["to"] == officer and not named:
            pool = {item: label for item, label in pool.items()
                    if not world.seed["items"].get(item, {}).get("registration_document")}
    return _select(args, "item", named or _focused(pool, focus, "items"), omitted=_OMITTED_ITEM)


def _exit_place(world, clause):
    # A room mentioned after 走出 is a source. Bare 出门 only reaches
    # the other end of this room's own door, never an arbitrary neighbour.
    tail = _EXIT.sub("", clause, count=1)
    source, *destination = re.split(r"前往|去|到|往", tail, maxsplit=1)
    origin = world.resolve_place("player", source, partial=True)
    if origin and origin != world.location:
        return None
    if destination and destination[0]:
        return _named_place(world, destination[0])
    own = _known_door(world, world.location)
    return next((other for _, other, edge in world.neighbors(world.location) if edge is own), None)


def _stated_place(world, text):
    clause = _ACTION_PREFIX.sub("", text)
    if _EXIT.match(clause):
        return _exit_place(world, clause)
    return _named_place(world, text)


def _named_place(world, text):
    if place := world.resolve_place("player", text, partial=True):
        return place
    number = _NUMBERED_PLACE.search(folded(text))
    if not number:
        return None
    locations = {**world.seed["locations"], **world.places}
    prefix = number[0]
    matches = [place for place, row in locations.items() if folded(row["name"]).startswith(prefix)]
    if len(matches) > 1:
        current = re.match(r"\d+号(.+)", folded(world.place_name(world.location)))
        related = [place for place in matches if current and folded(locations[place]["name"]) == prefix + current[1]]
        if len(related) == 1:
            return related[0]
        adjacent = {other for key, other, _ in world.neighbors(world.location) if world.known_passage("player", key)}
        matches = [place for place in matches if place in adjacent]
    return matches[0] if len(matches) == 1 else None


def _authorized_target(world, tool, args, clause, focus=None):
    if tool in {"move", "create_location"}:
        place = _stated_place(world, clause)
        proposed = world.resolve_place("player", args.get("to" if tool == "move" else "place"))
        if place is None and (_EXIT.match(clause) or _NUMBERED_PLACE.search(folded(clause))):
            return False
        if place is not None and proposed != place:
            if tool != "move":
                return False
            route = world._route(world.location, place, blocked=True, actor="player") or []
            if all(other != proposed for _, other, _ in route):
                return False
        elif place is None and _LOCAL_SPOT.search(clause):
            return tool == "move" and proposed == world.location
    if tool in {"open", "close", "lock", "unlock", "knock"}:
        place = _stated_place(world, clause)
        door = _known_door(world, args.get("passage"))
        if tool == "open" and _EXIT.match(clause):
            return place is not None and door is not None and door is _known_door(world, world.location)
        if tool == "unlock":
            inside_latch = door and door.get("bolt_from") == world.location and re.search(r"闩|栓", clause)
            if not inside_latch:
                named_keys = _named_keys(world, clause)
                key = args.get("key")
                if place is None or len(named_keys) != 1:
                    return False
                if not isinstance(key, str) or key not in named_keys:
                    only_key = next(iter(named_keys))
                    if key in (None, "") or folded(str(key)) in {folded(only_key), folded(world.state["items"][only_key]["name"])}:
                        args["key"] = only_key
                    else:
                        return False
        if place is not None:
            if door and place not in door["ends"]:
                if tool not in {"open", "unlock"} or "move" not in _clause_tools(clause):
                    return False
                route = world._route(world.location, place, blocked=True, actor="player") or []
                if all(edge is not door for _, _, edge in route):
                    return False
            if door and place == world.location:
                own = world._door("player", place)
                if own and door is not own and ("门" in clause or "闩" in clause):
                    return False
    if tool not in {"take", "hide", "drop", "show", "transfer", "alter_item"}:
        return True
    item = args.get("item")
    if not isinstance(item, str) or item not in world.state["items"]:
        return False
    obj = world.state["items"][item]
    if tool == "take" and args.get("method") == "stealth" and not re.search(r"偷|悄悄|偷偷|趁", clause):
        return False
    if tool == "transfer" and args.get("method") == "plant" and not re.search(r"塞|放|藏|掖", clause):
        return False
    if tool in {"hide", "transfer", "show"}:
        target = None if _PRONOUN_ADDRESS.search(clause) else addressed_actor(world, clause, world.people)
        if tool == "transfer" and not target:
            return False
        if target and (re.search(r"给|递|交|塞|藏", clause) or tool == "show"):
            if tool == "hide" or world.resolve_actor(args.get("to")) != target:
                return False
    if focus is not None and tool in {"take", "drop", "hide", "show"} and _omits_item(tool, clause):
        return True
    name, utterance = folded(obj["name"]), folded(clause)
    if name in utterance or folded(item) in utterance or any(folded(alias) in utterance for alias in _item_aliases(world, item)):
        return True
    noun = name[-2:]
    if len(noun) != 2 or noun not in utterance:
        return False
    if tool == "take":
        return True
    return sum(row["holder"] == "player" and folded(row["name"]).endswith(noun)
               for row in world.visible_items("player").values()) == 1


def command(tool, **args):
    return {"tool": tool, "args": args}


def spoken_words(text):
    quote = _QUOTED.fullmatch(text.strip())
    return quote.group(1) if quote else text.strip()


def quiet_speech(text):
    return bool(_QUIET.search(re.split(r"[“「『]", text, maxsplit=1)[0]))


def addressed_actor(world, text, candidates):
    matches = []
    for actor in candidates:
        npc = world.people[actor]
        names = [npc["name"], *world.seed["npcs"].get(actor, {}).get("aliases", ())]
        if len(npc["name"]) > 1:
            names.extend(npc["name"][0] + title for title in ("先生", "小姐", "女士", "师傅"))
        matches.extend((text.find(name), -len(name), actor) for name in names if name in text)
        matches.extend((text.find(cue), -len(cue), actor)
                       for cue in world.seed["npcs"].get(actor, {}).get("visible_cues", ()) if cue in text)
    return min(matches)[2] if matches else None


def directed_speech(world, text, focus=None):
    local = world.here("player")
    audible = set(world.visible_places("player"))
    candidates = [actor for actor in world.people if actor in local or world.position(actor) in audible]
    for actor, npc in sorted(world.people.items(), key=lambda item: -len(item[1]["name"])):
        names = [npc["name"], *world.seed["npcs"].get(actor, {}).get("aliases", ())]
        if len(npc["name"]) > 1:
            names.extend(npc["name"][0] + title for title in ("先生", "小姐", "女士"))
        if sum(other["role"] == npc["role"] for other in world.people.values()) == 1:
            names.append(npc["role"])
        for name in names:
            after = text.removeprefix(name)
            address = after != text and after[:1] in ("，", ",", "：", ":", "！", "!", " ", "您", "你")
            addressed = _INDIRECT.match(text)
            if address:
                said = after.lstrip("，,：:！! ")
            elif addressed and text[addressed.end():].startswith(name):
                said = text[addressed.end() + len(name):].lstrip("，,：: ")
                if said.startswith(("说", "道")):
                    said = said[1:].lstrip("，,：: ")
                if not _QUOTED.fullmatch(said) and text.startswith(("问", "我问")) and _WHERE.search(said):
                    continue
            else:
                stage = re.match(rf"^[（(](?:对|问|朝|向){re.escape(name)}[）)]\s*", text)
                if not stage:
                    continue
                said = text[stage.end():]
            if said:
                return command("speak", text=spoken_words(said), to=actor, quiet=quiet_speech(text),
                               medium="local" if actor in local else "call")
    if (audience := _reply_audience(world, text, focus)) is not None:
        if not audience:
            return None
        return command("speak", text=spoken_words(text), to=audience[0] if len(audience) == 1 else None,
                       quiet=quiet_speech(text), medium="local" if local else "call")
    aside, separator, utterance = re.split(r"([：:])", text, maxsplit=1) if re.search(r"[：:]", text) else ("", "", text)
    seeking_unknown = re.search(r"哪位是|有没有人|有人吗|里面的人|谁在", text)
    mentioned_roles = [role for role in world.seed.get("roles", {}) if role in text]
    role_missing = any(all(world.people[a]["role"] != role for a in candidates) for role in mentioned_roles)
    if seeking_unknown or role_missing:
        return None
    direct = re.search(r"(?:^|[。！!，,])(?:[“「『])?(?:你|您|麻烦你|请你|谢谢你)", utterance)
    spoken_aside = separator and re.search(r"喊|说|问|声音|盯着.{0,18}(?:手|脸|鞋|衣服)|给.{0,6}看", aside)
    bare_question = (
        bool(local)
        and len(text.strip()) <= 24
        and not re.search(r"[，,。；;]", text.strip("。！？!? "))
        and bool(_SITUATIONAL_QUESTION.search(text))
        and not (_MOVE.match(text) or _DOOR_EXIT.match(text) or _SEARCH.match(text) or _LOOK.match(text) or _WHERE.search(text))
    )
    if (direct or spoken_aside or bare_question) and not (_MOVE.match(text) or _DOOR_EXIT.match(text)) and candidates:
        pool = local if local else candidates
        prior = next((row.get("addressed_to") for row in reversed(world.knows("player"))
                      if row.get("speaker") == "player" and row.get("addressed_to") in pool), None)
        if prior is None and bare_question:
            prior = next((row.get("speaker") for row in reversed(world.knows("player"))
                          if row.get("kind") == "speech" and row.get("speaker") in pool), None)
        named = addressed_actor(world, text, pool)
        target = named or prior or (pool[0] if len(pool) == 1 else None)
        if target is None and not local:
            return None
        return command("speak", text=spoken_words(utterance), to=target, quiet=quiet_speech(text),
                       medium="call" if target and target not in local else "local")
    return None


def wait_minutes(text):
    if not _WAIT.match(text) or re.search(r"等(?:到|他|她|他们|消息|天亮|车停)", text):
        return None
    if "半个小时" in text or "半小时" in text:
        return 30
    match = _DURATION.search(text)
    if not match:
        return 5
    digits = folded(match.group(1)).replace("两", "二").replace("〇", "零")
    if digits.isdecimal():
        return max(1, min(60, int(digits)))
    if "十" in digits:
        tens, units = digits.split("十", 1)
        return min(60, 10 * (_DIGITS.index(tens) if tens in tuple(_DIGITS) else 1)
                   + (_DIGITS.index(units) if units in tuple(_DIGITS) else 0))
    return _DIGITS.index(digits) if digits in tuple(_DIGITS[1:]) else 5


def _number(text):
    text = folded(text).replace("两", "二").replace("〇", "零")
    if text.isdecimal():
        return int(text)
    if "十" in text:
        tens, ones = text.split("十", 1)
        return (10 * (_DIGITS.index(tens) if tens else 1)) + (_DIGITS.index(ones) if ones else 0)
    return int("".join(str(_DIGITS.index(digit)) for digit in text))


def wait_until(world, text):
    if not (request := _WAIT_UNTIL.search(text)):
        return None
    target = request["target"].strip().removesuffix("为止").strip()
    clock = _HOUR.match(target.removesuffix("分"))
    if clock:
        try:
            hour = _number(clock[1])
            minute = 30 if clock[2] == "半" else _number(clock[2]) if clock[2] else 0
        except ValueError:
            return None
        if hour < 24 and minute < 60:
            return max(world.clock, world.clock // 1440 * 1440 + hour * 60 + minute)
    cleaned = target.removesuffix("了")
    for event in world.seed.get("events", ()):
        if any(alias == cleaned or alias in cleaned for alias in event.get("wait_aliases", ())):
            return max(world.clock, event["at"])
    return None


def _reported_knock(text):
    return re.search(r"让|拜托|请(?:你|她|他|老陈|列车长)|听见|有人敲|(?:看见|看到|说).{0,8}[敲拍]|[敲拍]完", text)


def knock_target(world, text):
    place = None
    for clause in PlayerIntent.parse(text).clauses:
        tools = _clause_tools(clause)
        if "knock" in tools:
            return _stated_place(world, clause) or place
        if "move" in tools:
            place = _stated_place(world, clause)
    return None


def enter_requested(text):
    if re.search(r"没人应|无人应|等[^，。]{0,12}(?:回应|开门|允许)|如果", text):
        return False
    return bool(re.search(r"(?:然后|接着|再|就|等[^，。]{0,12}后)(?:我)?(?:进|走进|进去)|"
                          r"(?:敲[^，。；]{0,16}门后|敲门并)(?:我)?(?:进|走进)", text))


def _match_held_item(world, fragment):
    needle = folded(fragment)
    if not needle:
        return None
    held = [(key, folded(row["name"])) for key, row in world.visible_items("player").items() if row["holder"] == "player"]
    exact = [key for key, name in held if name and (name in needle or needle in name)]
    if len(exact) == 1:
        return exact[0]
    short = needle.removeprefix("那把").removeprefix("这把").removeprefix("我的").removeprefix("带血的")
    if short:
        partial = [key for key, name in held if short in name]
        if len(partial) == 1:
            return partial[0]
    return None


def stash_command(world, clause):
    if m := _PERSONAL_STASH.fullmatch(clause):
        if m[2] == "袜筒" or re.search(r"进(?:我|自己)", m[0]):
            if item := _match_held_item(world, m[1]):
                return command("hide", item=item, where=m[2], carried=True)
    if (m := _ROOM_STASH.fullmatch(clause)) and (m[2] != "往" or m[4]):
        if item := _match_held_item(world, m[1]):
            return command("hide", item=item, where=m[3])
    return None


def rest_or_stash_plan(world, text):
    if re.search(r'[“”「」『』"？?]', text):
        return None
    stash, wait = None, None
    for part in re.split(r"[，,。；;！!]", text):
        clause = part.strip()
        if not clause or _REST_ASIDE.fullmatch(clause) or _STAY_BEFORE_WAIT.fullmatch(clause):
            continue
        if (sleep := _SLEEP.fullmatch(clause)) and wait is None:
            target = wait_until(world, "等到" + sleep[1]) if sleep[1] else None
            wait = (command("wait", until=target, interruptible=True) if target is not None
                    else command("wait", minutes=5, interruptible=True))
            continue
        if stash is not None or wait is not None:
            return None
        stash = stash_command(world, clause)
        if stash is None:
            return None
    return [call for call in (stash, wait) if call is not None]


def _door_plan(world, clause):
    if _EXIT.match(clause):
        if re.search(r"然后|接着|之后|再去|喊|问|敲|拿|丢|藏|递|塞|放|搜|翻", clause):
            return None
        if "找" in clause and not addressed_actor(world, clause, world.people):
            return None
        place = _exit_place(world, clause)
        door = _known_door(world, world.location)
        if not place or not door or place not in door["ends"]:
            return None
        calls = []
        if door.get("closed") and not door.get("locked"):
            calls.append(command("open", passage=world.location))
        return [*calls, command("move", to=place)]
    if not re.fullmatch(r"用.{1,16}钥匙(?:打)?开.{1,14}门(?:再|直接|然后)?(?:走|冲)?进去(?:看看)?", clause):
        return None
    place = _stated_place(world, clause)
    route = world._route(world.location, place, blocked=True, actor="player") if place else None
    keys = _named_keys(world, clause)
    if not route or len(keys) != 1 or not route[-1][2].get("name"):
        return None
    if any(edge.get("locked") or edge.get("closed") for _, _, edge in route[:-1]):
        return None
    _, _, door = route[-1]
    calls = [command("move", to=route[-2][1])] if len(route) > 1 else []
    if door.get("locked"):
        calls.append(command("unlock", passage=place, key=next(iter(keys))))
    if door.get("closed"):
        calls.append(command("open", passage=place))
    return [*calls, command("move", to=place)]


def _direct_plan(world, text, focus):
    speech = directed_speech(world, text, focus)
    if re.search(r"(?:出示|拿出|递上|递给)(?:我的)?(?:证件|身份证|车票)|把(?:我的)?(?:证件|身份证|车票)(?:出示|拿出来|递给|递上|交|给)", text):
        officer = world.state.get("boarding", {}).get("actor")
        local = world.here("player")
        if officer in local and (local == [officer] or (speech and speech["args"]["to"] == officer)
                                 or world.name(officer) in text or "铁警" in text):
            shown = next((item for item, obj in world.visible_items("player").items()
                          if world.seed["items"].get(item, {}).get("registration_document") and any(
                              name in text and name in obj["name"] for name in ("车票", "证件", "身份证")
                          )), None)
            if shown:
                return [*([speech] if speech else []), command("show", item=shown, to=officer)]
    if speech:
        return [speech]
    if (until := wait_until(world, text)) is not None:
        request = _WAIT_UNTIL.search(text)
        prefix = text[:request.start()].strip()
        suffix = text[request.end():].strip("，,。；;！! \t")
        if suffix and not _WATCH_REPLY.fullmatch(suffix):
            return None
        if request["place"] and world.resolve_place("player", request["place"]) not in (None, world.location):
            return None
        wait = command("wait", until=until)
        if not prefix or _STAY_BEFORE_WAIT.fullmatch(prefix):
            return [wait]
        if _LATCH_BEFORE_WAIT.fullmatch(prefix):
            for passage, _, edge in world.neighbors(world.location):
                if edge.get("bolt_from") == world.location:
                    tools = [command("close", passage=passage)] if not edge.get("closed") else []
                    if not edge.get("locked"):
                        tools.append(command("lock", passage=passage))
                    return [*tools, wait]
        return None
    for passage, _, edge in world.neighbors(world.location):
        if edge.get("bolt_from") != world.location or not re.search(r"门闩|内闩|门栓", text):
            continue
        if re.match(r"^(?:我)?(?:从里面)?(?:拨开|拉开|拉回|解开|拉掉)", text):
            tools = [command("unlock", passage=passage)] if edge.get("locked") else []
            if re.search(r"打开|拉开门|推开门", text) and edge.get("closed"):
                tools.append(command("open", passage=passage))
            return tools
        if re.match(r"^(?:我)?(?:关上|关好|关紧|关门|从里面扣上|扣上门闩)", text) and not edge.get("locked"):
            tools = [command("close", passage=passage)] if not edge.get("closed") else []
            tools.append(command("lock", passage=passage))
            return tools
    if (room := knock_target(world, text)) and not enter_requested(text):
        if any(place == room and edge.get("name") for _, place, edge in world.neighbors(world.location)):
            return [command("knock", passage=room)]
    if rest := rest_or_stash_plan(world, text):
        return rest
    clause = _ACTION_PREFIX.sub("", text.strip().rstrip("。！!"))
    if _LOOK_AROUND.fullmatch(clause):
        return [command("peek")]
    if not re.search(r"[，,、。；;！？!?]", clause) and (calls := _door_plan(world, clause)):
        return calls
    if re.search(r"(?:然后|接着|之后)(?:我|再|就|便)?", text):
        return None
    clauses = re.split(r"[，,。；;]", text)
    if any(_LOOK.match(clause.strip()) for clause in clauses) and not any(_MOVE.match(clause.strip()) for clause in clauses):
        where = world.resolve_place("player", text, partial=True)
        if where is None:
            neighbors = [place for _, place, _ in world.neighbors(world.location)]
            where = neighbors[0] if len(neighbors) == 1 else None
        opening = next((key for key, place, edge in world.neighbors(world.location)
                        if place == where and edge.get("name")), None)
        if opening and re.search(r"打开|拉开|推开", clauses[0]):
            return [command("open", passage=opening), command("peek", towards=where)]
        return [command("peek", towards=where)]
    if minutes := wait_minutes(text):
        return [command("wait", minutes=minutes)]
    if _SEARCH.match(text) and not _WHERE.search(text):
        place = world.resolve_place("player", text, partial=True)
        if place in (None, world.location) and any(term in text for term in (
                "床", "地毯", "行李架", "抽屉", "墙", "包厢", "柜", "椅", "缝")):
            return [command("inspect", search=text.rstrip("。！")[:80])]
    non_empty_clauses = [c.strip() for c in clauses if c.strip()]
    composite_action = (len(non_empty_clauses) > 1 or
                        re.search(r"敲|问|喊|找人|打开|翻|搜|拿|给|塞|里面的人|打听", text))
    if _MOVE.match(text) and not composite_action and (place := _stated_place(world, text)):
        if world._route(world.location, place, blocked=True, actor="player"):
            return [command("move", to=place)]
    return None


def refusal(world, intent, focus):
    """Never quote rejected model arguments or reveal a hidden object's existence."""
    tools = set().union(*(_clause_tools(clause) for clause in intent.clauses))
    if "show" in tools:
        return "你要把哪件东西亮给谁看？" if world.here("player") else "眼下身边没有人能看见。"
    if "wait" in tools:
        return "你还在原地，时间没有往前走。你想等到什么时候？"
    if "inspect" in tools:
        pool = _item_pool(world, "inspect", {})
        for clause in intent.clauses:
            if "inspect" not in _clause_tools(clause):
                continue
            if _ITEM_QUERY.search(clause) or _named_items(pool, clause, world) or _INSPECT_REFERENCE.fullmatch(clause):
                return "眼下看不清你指的那件东西。你想凑近看哪一件？"
            if re.search(r"翻|搜|掀开|检查", clause):
                return f"这回没能搜成。你想从{world.place_name(world.location)}的哪里查起？"
    if tools & {"open", "unlock", "move"}:
        for key, _, edge in world.neighbors(world.location):
            if key in focus["places"] and edge.get("name") and (edge.get("locked") or edge.get("closed")):
                return edge["name"] + ("还锁着。" if edge.get("locked") else "还关着。")
        return f"你还在{world.place_name(world.location)}。你打算从哪边过去？"
    if tools & {"drop", "take", "hide", "transfer"}:
        return "东西没有挪动。你指的是哪一件？"
    if intent.speech:
        return "你打算把这话说给谁听？"
    if "peek" in tools:
        return world.places[world.location]["scene"]
    return f"你还在{world.place_name(world.location)}，这一步没能办到。"


def reference_call(intent, focus):
    """Rebuild a single low-risk proposal from the player's words, never the model's arguments."""
    if intent.speech or len(intent.clauses) != 1:
        return None
    clause, = intent.clauses
    if _ITEM_QUERY.search(clause):
        # A question about one object cannot justify searching its surroundings.
        return command("inspect")
    if clause in ("打开看看", "打开"):
        if focus["items"] and not focus["places"]:
            return command("inspect")
        if focus["places"] and not focus["items"]:
            return command("open")
    if _INSPECT_REFERENCE.fullmatch(clause):
        return command("inspect")
    tools = _clause_tools(clause)
    if _OMITTED_DOOR.fullmatch(clause):
        if "close" in tools and "lock" not in tools:
            return command("close")
        if clause == "开门":
            return command("open")
    if spot := re.fullmatch(r"藏在(身上|口袋里|袜筒里)", clause):
        return command("hide", where=spot[1], carried=True)
    for tool in ("show", "take", "drop"):
        if tool in tools and _omits_item(tool, clause):
            if tool == "take" and re.search("偷|悄悄|偷偷|趁", clause):
                return None
            return command(tool)
    return None


def direct_plan(world, text, intent=None, focus=None):
    intent = intent or PlayerIntent.parse(text)
    ref = reference_call(intent, focus) if focus is not None else None
    calls = [ref] if ref else _direct_plan(world, text, focus)
    if calls and all((call["tool"] == "speak" and focus is None)
                     or intent.clause_for(world, call, focus=focus) is not None for call in calls):
        if (ref and ref["tool"] == "inspect" and "item" in ref["args"]
                and re.search(r"打开|里面?|内", intent.clauses[0])):
            item = ref["args"]["item"]
            if any(row["holder"] == item for row in world.state["items"].values()):
                return [command("inspect", within=item)]
        return calls
    return None


def location_question(text):
    if _WHERE_ACTION.search(text) or _PRONOUN_ADDRESS.search(text):
        return False
    return bool(_WHERE.search(text) and not _MOVE.match(text) and not re.search(r"然后|接着|之后", text))


def whereabouts(world, text):
    for actor, npc in world.people.items():
        profile = world.seed["npcs"].get(actor, {})
        hints = [npc["name"], *profile.get("aliases", ()), *profile.get("visible_cues", ())]
        if not any(folded(hint) in folded(text) for hint in hints):
            continue
        if actor in world.here("player"):
            return f"{npc['name']}就在你眼前。"
        seen = world.state["encountered"].get(actor)
        if seen:
            return f"你没在眼前看见{seen['name']}。上次见到这人是在{seen['last_seen']}。"
    return "你四下看了看，没在眼前认出要找的人。"
