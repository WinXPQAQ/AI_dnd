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
_WHERE = re.compile(r"(?:在哪(?:里|儿)?|去哪了|去了哪里|还(?:在|没在)这)[。！!？?\s]*$|"
                    r"(?:人|女人|男人|姑娘|旅客|乘务员|师傅|他|她)呢[。！!？?，,]|呢[？?]")
_INDIRECT = re.compile(r"^(?:我)?(?:想|轻声|低声|悄悄|先)?(?:问(?:问|一下|向)?|对|跟|向|冲|朝|喊|请|拜托)")
_QUIET = re.compile(r"悄悄|贴耳|耳语|压低声音|低声|小声")
_QUOTED = re.compile(r"^[“「『](.+)[”」』][。！？!?]?$", re.S)


def command(tool, **args):
    return {"tool": tool, "args": args}


def spoken_words(text):
    quote = _QUOTED.fullmatch(text.strip())
    return quote.group(1) if quote else text.strip()


def directed_speech(world, text):
    local = world.here("player")
    audible = set(world.visible_places("player"))
    candidates = [actor for actor in world.people if actor in local or world.position(actor) in audible]
    for actor, npc in sorted(world.people.items(), key=lambda item: -len(item[1]["name"])):
        names = [npc["name"], *world.seed["npcs"].get(actor, {}).get("aliases", ())]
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
                return command("speak", text=spoken_words(said), to=actor,
                               quiet=bool(_QUIET.search(text[:addressed.end() + len(name)])) if addressed else False,
                               medium="local" if actor in local else "call")
    aside, separator, utterance = re.split(r"([：:])", text, maxsplit=1) if re.search(r"[：:]", text) else ("", "", text)
    seeking_unknown = re.search(r"哪位是|有没有人|有人吗|里面的人|谁在", text)
    mentioned_roles = [role for role in world.seed.get("roles", {}) if role in text]
    role_missing = any(all(world.people[a]["role"] != role for a in candidates) for role in mentioned_roles)
    if seeking_unknown or role_missing:
        return None
    direct = re.search(r"(?:^|[。！!，,])(?:[“「『])?(?:你|您|麻烦你|请你|谢谢你)", utterance)
    spoken_aside = separator and re.search(r"喊|说|问|声音|盯着.{0,18}(?:手|脸|鞋|衣服)|给.{0,6}看", aside)
    if (direct or spoken_aside) and not _MOVE.match(text) and candidates:
        prior = next((row.get("addressed_to") for row in reversed(world.knows("player"))
                      if row.get("speaker") == "player" and row.get("addressed_to") in candidates), None)
        named = next((actor for actor in candidates if world.name(actor) in utterance or
                      any(cue in aside for cue in world.seed["npcs"].get(actor, {}).get("visible_cues", ()))), None)
        target = named or prior or (candidates[0] if len(candidates) == 1 else None)
        if target is None and not local:
            return None
        return command("speak", text=spoken_words(utterance), to=target, quiet=bool(target and _QUIET.search(aside)),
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


def direct_plan(world, text):
    speech = directed_speech(world, text)
    if speech:
        return [speech]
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
