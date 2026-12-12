"""Ground clear utterances and observations before asking the DM to improvise."""
import re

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
    r"(?:躺下|继续|接着|先|再|翻个身|闭眼|闭上眼|装|一直)?(?:睡觉|睡一觉|睡会儿|睡一会|睡到|接着睡|继续睡|躺着睡|睡|打盹|打个盹|眯一会儿|眯一会|装睡|闭目养神)"
)
_ROOM_STASH = re.compile(
    r"把(.{1,24}?)(?:往|塞进|塞到|藏进|藏在|藏到|放进|放到|掖进)"
    r"(枕头底下|枕头下|枕下|床底|床下|被子底下|被窝里|褥子下|褥子底下|行李架|窗帘后|抽屉里)"
)
_PERSONAL_STASH = re.compile(
    r"把(.{1,24}?)(?:塞进|藏进|放进|掖进)(?:我自己的|我的|自己的|我身上的)?(袜筒|裤袋|衣袋|口袋)"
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
    if (direct or spoken_aside) and not (_MOVE.match(text) or _DOOR_EXIT.match(text)) and candidates:
        pool = local if local else candidates
        prior = next((row.get("addressed_to") for row in reversed(world.knows("player"))
                      if row.get("speaker") == "player" and row.get("addressed_to") in pool), None)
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


def stash_command(world, text):
    if m := _PERSONAL_STASH.search(text):
        if m[2] == "袜筒" or re.search(r"进(?:我|自己)", m[0]):
            if item := _match_held_item(world, m[1]):
                return command("hide", item=item, where=m[2], carried=True)
    if m := _ROOM_STASH.search(text):
        if item := _match_held_item(world, m[1]):
            return command("hide", item=item, where=m[2], carried=False)
    return None


def sleep_wait(world, text):
    if not _SLEEP.search(text) or re.search(r"不睡|睡不着|没睡|别睡|醒来|[？?]", text):
        return None
    if re.search(r"去[^，。]{0,12}(?:包厢|餐车|走廊|硬座|驾驶室|涵洞|路基)|敲门|开门|出去", text):
        return None
    target = wait_until(world, text)
    if target is None:
        upcoming = [e["at"] for e in world.seed.get("events", ()) if e["at"] > world.clock]
        target = min(upcoming) if upcoming else world.clock + 30
        target = max(world.clock + 5, min(world.clock + 60, target))
    return command("wait", until=target)


def direct_plan(world, text):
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
    stashed = stash_command(world, text)
    sleeping = sleep_wait(world, text)
    if stashed and sleeping:
        return [stashed, sleeping]
    if sleeping:
        return [sleeping]
    if stashed and not _MOVE.match(text):
        return [stashed]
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
    stash = re.match(r"^(?:我)?把(.{1,24}?)(?:塞进|藏进|放进|掖进)(?:我自己的|我的|自己的|我身上的)?(袜筒|裤袋|衣袋|口袋)", text)
    if stash and (stash[2] == "袜筒" or re.search(r"进(?:我|自己)", stash[0])):
        item = next((key for key, row in world.visible_items("player").items()
                     if row["holder"] == "player" and folded(row["name"]) in folded(stash[1])), None)
        if item:
            return [command("hide", item=item, where=stash[2], carried=True)]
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
