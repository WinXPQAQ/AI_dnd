"""Ground clear utterances and observations before asking the DM to improvise."""
import re
from dataclasses import dataclass

from open_world import folded


_DURATION = re.compile(r"半(?:个)?小时|([0-9０-９一二两三四五六七八九十〇零]+)\s*分钟")
_DIGITS = "零一二三四五六七八九"
_WAIT = re.compile(r"^(?:那|好[，,]?)?(?:我\s*)?(?:(?:坐|躺|留|站|待)(?:在)?[^，。！？；]{0,14}?(?:上|下|里|边|原地))?"
                   r"(?:先|再|继续|就|静静地|默默地|耐心地|干)?等(?:等|待|会|一会|一阵|片刻|到|[，。！。\s]|$|[半\d一二两三四五六七八九十])")
_LOOK = re.compile(r"^(?:我)?(?:先|只|试着|想)?(?:把头探出|伸头|探头|往外瞄|往外看|向外望|从[^，。]{1,14}往外看)")
_SEARCH = re.compile(r"^(?:我)?(?:先|仔细|认真)?(?:翻找|翻查|翻一下|翻看|翻翻|搜查|搜一搜|搜一遍|"
                     r"掀开|检查一下|搜(?:索)?一下|(?:蹲下|弯腰)(?:看|瞧))")
_MOVE = re.compile(r"^(?:我)?(?:想|先|再|继续|试着|打算)?(?:沿着?|顺着?|走(?:到|向|出|进|过去|往)?|"
                   r"去|前往|钻(?:出|进|过去)|爬(?:出|进|过去)|跑(?:到|向|去)|往)")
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
    r"(?:^|[，,。；;])\s*(?:然后|接着)?(?:那我|那就|我)?(?:在[^，,。；;]{1,18}?)?"
    r"(?:坐着|躺着|留着)?(?:一直|继续|先|再|就){0,2}等(?:待)?到\s*([^，,。；;！？!?]+)"
)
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
_ACTION_PREFIX = re.compile(r"^(?:(?:那我|那就|我(?=.{1})|然后|接着|之后|继续|先|再|就|试着|打算|想|小心地|轻轻地|从里面)\s*)+")
_NEGATED = re.compile(r"^(?:还|暂时)?(?:不|没|别|并未|未曾|拒绝|取消)|^把.{0,24}?(?:不|没|别)(?=藏|放|拿|塞|给|递|出示)")
_QUESTION = re.compile(r"^(?:能不能|可不可以|是否|是不是|怎么|怎样|为什么|我该)|(?:吗|么|如何)$")
_FINISH = re.compile(r"(?:我)?(?:结束(?:本局|这局|这场跑团)|本局到此为止|就此收场)")
_ACTION_TOOLS = (
    (re.compile(r"(?:走|去|前往|离开|进|钻|爬|跑|返回|回到|往|沿|顺着|跟上|挤进|绕到|踏进|扶着.{0,18}(?:走|往|沿))"),
     {"move", "create_location"}),
    (re.compile(r"(?:开.{0,16}门|打开|强开|推开|推门|拉开(?:门|[^闩])|撬开|把.{1,20}门(?:打开|推开|拉开))"), {"open"}),
    (re.compile(r"(?:关(?:门|上|好|紧)|合上门|扣上门闩|插上内闩|把.{1,20}门(?:关|合))"), {"close"}),
    (re.compile(r"(?:锁|上锁|反锁|扣|插|拴).{0,14}(?:门|闩|栓)|^(?:锁上|上锁|反锁)$"), {"close", "lock"}),
    (re.compile(r"(?:开锁|解锁|(?:拨开|拉开|拉回|解开|拉掉).{0,10}(?:闩|栓)|用.{1,24}(?:钥匙|钥匙串).{0,10}(?:开|解))"), {"unlock"}),
    (re.compile(r"(?:探头|把头探|伸头|看|看看|望|观察|瞧|瞄|往外看|听|仔细看|察看|查看|检查|翻|搜|掀开|蹲下|弯腰|打开)"),
     {"peek", "inspect"}),
    (re.compile(r"(?:找|叫|敲|拍门|打听|留意到|看看.{0,12}(?:谁|有没有人))"), {"create_npc"}),
    (re.compile(r"(?:找|借)(?:一|个|块|些|根|点|件|张|把)"), {"create_item"}),
    (re.compile(r"(?:拿起|拿出|拿|取|捡|拾|找到.{0,12}拿|偷|摸出|抽出|把.{1,24}(?:拿|取|捡|拾))"), {"take"}),
    (re.compile(r"(?:出示|亮出|亮明|拿出.{0,20}(?:给|示|亮)|递上|把.{1,24}(?:出示|亮给|给.{0,8}看|拿出来.{0,8}给.{0,8}看))"), {"show"}),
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
                if clause and not _NEGATED.match(clause) and _ITEM_QUERY.search(clause):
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
        return cls(tuple(clauses), speech, bool(_FINISH.fullmatch(text.strip().rstrip("。！!"))))

    def clause_for(self, world, call, start=0):
        if not isinstance(call, dict) or not isinstance(call.get("tool"), str):
            return None
        tool, args = call["tool"], call.get("args")
        if not isinstance(args, dict):
            return None
        if tool == "speak":
            return start if self.speech else None
        for index, clause in enumerate(self.clauses[start:], start):
            if tool in _clause_tools(clause) and _authorized_target(world, tool, args, clause):
                return index
        return None


def _clause_tools(clause):
    tools = {tool for pattern, allowed in _ACTION_TOOLS if pattern.match(clause) for tool in allowed}
    wait = re.sub(r"^在.{1,18}?(?:里|内|外|边|旁|上|下|原地)(?=等|待|睡)", "", clause)
    if _WAIT.match(wait) or _WAIT_UNTIL.match(wait) or _SLEEP.fullmatch(wait):
        tools.add("wait")
    if _KNOCK.match(clause) or ("move" in tools and _KNOCK.search(clause)):
        tools.update(("knock", "create_npc"))
    if "move" in tools and re.search(r"找|问|喊", clause):
        tools.add("create_npc")
    if clause.startswith(("喊", "问")):
        tools.add("create_npc")
    if re.match(r"(?:(?:打开|推开|拉开)门|推门).{0,4}(?:走出|出去|走进|进去)", clause):
        tools.update(("move", "create_location"))
    if re.match(r"用.{1,24}(?:开|解).{0,10}(?:门|锁)", clause):
        tools.add("open")
    if re.search(r"(?:钻|爬|走|跑).{0,16}(?:进|出)", clause) and "move" in tools:
        tools.add("open")
    if _LATCH_BEFORE_WAIT.fullmatch(clause) or ("close" in tools and re.search(r"[扣插拴].{0,6}(?:闩|栓)", clause)):
        tools.update(("close", "lock"))
    if _LOOK.match(clause):
        tools.add("peek")
    if _SEARCH.match(clause) or _ITEM_QUERY.search(clause):
        tools.add("inspect")
    return tools


def _authorized_target(world, tool, args, clause):
    if tool in {"open", "close", "lock", "unlock", "knock"}:
        place = world.resolve_place("player", clause, partial=True)
        if place is not None:
            door = world._door("player", args.get("passage")) if isinstance(args.get("passage"), str) else None
            if door and place not in door["ends"]:
                if tool not in {"open", "unlock"} or "move" not in _clause_tools(clause):
                    return False
                route = world._route(world.location, place, blocked=True) or []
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
        target = addressed_actor(world, clause, world.people)
        if target and (re.search(r"给|递|交|塞|藏", clause) or tool == "show"):
            if tool == "hide" or world.resolve_actor(args.get("to")) != target:
                return False
    name, utterance = folded(obj["name"]), folded(clause)
    if name in utterance or folded(item) in utterance:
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


def directed_speech(world, text):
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
    target = request[1].strip().removesuffix("为止").strip()
    clock = _HOUR.fullmatch(target.removesuffix("分"))
    if clock:
        try:
            hour = _number(clock[1])
            minute = 30 if clock[2] == "半" else _number(clock[2]) if clock[2] else 0
        except ValueError:
            return None
        if hour < 24 and minute < 60:
            return max(world.clock, world.clock // 1440 * 1440 + hour * 60 + minute)
    for event in world.seed.get("events", ()):
        if target.removesuffix("了") in event.get("wait_aliases", ()):
            return max(world.clock, event["at"])
    return None


def knock_target(world, text):
    if not _KNOCK.search(text) or re.search(r"让|拜托|请(?:你|她|他|老陈|列车长)|听见|有人敲", text):
        return None
    return world.resolve_place("player", text, partial=True)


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


def _direct_plan(world, text):
    speech = directed_speech(world, text)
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
        if text[request.end():].strip("，,。；;！! \t"):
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
    if _MOVE.match(text) and not composite_action and (place := world.resolve_place("player", text, partial=True)):
        if place in {other for _, other, edge in world.neighbors(world.location)
                     if not (edge.get("locked") or edge.get("closed"))}:
            return [command("move", to=place)]
    return None


def direct_plan(world, text, intent=None):
    intent = intent or PlayerIntent.parse(text)
    calls = _direct_plan(world, text)
    if calls and all(call["tool"] == "speak" or intent.clause_for(world, call) is not None for call in calls):
        return calls
    return None


def location_question(text):
    if _WHERE_ACTION.search(text):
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
