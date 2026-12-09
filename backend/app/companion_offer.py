"""Resolve a reply against an invitation the player actually heard this turn."""
import re

from intent import character_labels


_REPLY = re.compile(r"^(?:我)?(?:点点头[，,]?|摇摇头[，,]?)?(?P<choice>不答应|不接受|不同意|婉拒|谢绝|拒绝|答应|接受|同意|应下|(?:好啊?|行)(?=[，,。！!\s]|$))[，,]?")
_JOURNEY = re.compile(r"同行|同去|一起|一块|一道|结伴|跟(?:着)?[你他她]|(?:你|他|她)陪我|(?:陪|带|领)我|(?:自己|独自|一个人)(?:走|去|下|上)")
_DIRECTION_ONLY = re.compile(r"(?:同行|同去|一起|一块|一道|结伴|跟着?[你他她])(?:走吧?|出发|上去|下去|过去|去吧|回去|来吧)?[。！! ]*")
_OFFER = re.compile(r"(?:^(?:那就|可以|要不|不然|好啊?|行|就)?[，, ]*)(?:"
                    r"我(?:可以|愿意|来|能|会|便|就)?(?:陪你|带你|领你|跟你|和你(?:一起|一道|一块))"
                    r"|(?:你(?:就|可以)?|就)?跟(?:着)?我(?:一起|一道|一块)?(?:上|下|去|来|走|到|回|进)"
                    r"|(?:咱们?|我们)(?:一起|一道|一块)(?:上|下|去|走|到|回|进))")
_REFUSAL = re.compile(r"^(?:我)?(?:不能|没法|不便|不愿|不肯|没空|不想|不会|不再)(?:再)?(?:同行|跟|陪|去|带|领)|^(?:你得|你还是|你)自己(?:去|走)")
_SPLIT = re.compile(r"[，,。；;！？?\n]")
_REPORTED = re.compile(r"(?:他说|她说|听说|转述|听到.{0,6}说|告诉我|原话|他问|她问)[，,：:]")
_PAST = re.compile(r"(?:去过|走过|看过|见过|去的|去了|走了|去过了)")


def _destinations(world, routes, words):
    matches = []
    for place, name in world["locations"].items():
        labels = [name, *world.get("place_aliases", {}).get(place, []), *routes.get(place, {}).get("mentions", [])]
        for label in labels:
            if label:
                matches.extend((m.start(),m.end(),place) for m in re.finditer(re.escape(label),words))
    # "礼拜堂地窖" is one destination even if "礼拜堂" is itself a place.
    return {place for start,end,place in matches
            if not any(left <= start and right >= end and right-left > end-start for left,right,_ in matches)}


def _offers(world, history):
    present = {p["id"] for p in world["player"]["npcs"]}
    last_player = next((i for i in range(len(history)-1, -1, -1) if history[i]["kind"] == "player"), None)
    if last_player is None:
        return set()
    results = set()
    for entry in history[last_player+1:]:
        who = entry.get("npc_id")
        routes = world.get("companions", {}).get(who, {})
        if entry["kind"] != "npc" or who not in present or not routes:
            continue
        line = entry["text"].strip()
        # A character quoting someone else's words has not volunteered.
        if _REPORTED.search(line) or any(mark in line for mark in ('“', '”', '「', '」', '"', '：', ':')):
            continue
        clauses = _SPLIT.split(line)
        direct = [s.strip() for s in clauses if _OFFER.match(s.strip()) and not _PAST.search(s)]
        if any(_REFUSAL.match(s.strip()) for s in clauses):
            results = {(person,place) for person,place in results if person != who}
            continue
        if not direct:
            continue
        destinations = (_destinations(world, routes, "，".join(direct)) or
                        _destinations(world, routes, line) or
                        _destinations(world, routes, history[last_player]["text"]))
        if len(destinations) == 1 and destinations <= routes.keys():
            results.add((who, destinations.pop()))
    return results


def reply(world, history, words):
    words = words.strip()
    choice = _REPLY.match(words)
    if not choice:
        return None
    offers = _offers(world, history)
    journey = _JOURNEY.search(words)
    # "答应" can also settle loans and agreements unrelated to this journey.
    bare = re.fullmatch(r"(?:[他她你]|对方)?(?:的(?:提议|邀请))?[。！!，, ]*",words[choice.end():])
    if not journey and not (offers and bare):
        return None
    intro = words[choice.end():journey.start()] if journey else ""
    named = [people for name, people in character_labels(world).items() if name in intro]
    if named:
        named_people = set.union(*named)
        offers = {(who, place) for who, place in offers if who in named_people}
    if journey:
        onward = words[journey.start():]
        if choice["choice"] not in ("不答应","不接受","不同意","婉拒","谢绝","拒绝"):
            if re.search(r"(?:不(?:想|要|用|必|会|打算)?|别)(?:再|和[你他她])?$",words[:journey.start()]):
                return {"action":"companion_reply", "mode":"unmatched"}
            offers = {(who, place) for who, place in offers
                      if _destinations(world,world["companions"][who],onward) == {place} or _DIRECTION_ONLY.fullmatch(onward)}
    if len(offers) != 1:
        return {"action":"companion_reply", "mode":"unmatched"}
    who, place = offers.pop()
    route = world["companions"][who][place]
    declining = choice["choice"] in ("不答应","不接受","不同意","婉拒","谢绝","拒绝")
    if declining:
        declined = {"action":"companion_reply", "mode":"decline", "target":who}
        solo = re.search(r"(?:我)?(?:自己|独自|一个人)(?:先)?(?:去|走到|下到?|上到?|到|回)([^，。；！？]+)", words)
        if solo and _destinations(world, world["companions"][who], solo[1]) == {place}:
            return {"action":"sequence", "steps":[(words[:solo.start()], declined),
                    (solo[0], {"action":"move", "destination":place})]}
        return declined
    invite = {"action":"invite", "target":who, "trip":place}
    if journey:
        labels = [world["locations"][place], *world.get("place_aliases",{}).get(place,[]), *route.get("mentions",[])]
        destination = re.search("|".join(map(re.escape,sorted(set(labels),key=len,reverse=True))),onward)
        if destination:
            after = onward[destination.end():].strip("，,。；;！! ")
            if after and not re.match(r"(?:我)?(?:暂时?|先)?(?:别|不|没|如果|假如|打算|准备)",after):
                arrival = words[:journey.start()+destination.end()]
                for job in route.get("tasks", []):
                    verb = "|".join(map(re.escape,job["verbs"]))
                    item = "|".join(map(re.escape,job["objects"]))
                    if re.fullmatch(r"(?:我)?(?:再|先|顺手|顺便)?(?:"+verb+r")(?:一[把束件]|那[把束件])?(?:"+item+r")",after):
                        return {"action":"sequence", "steps":[(arrival,invite),(after,job["action"])]}
                if re.match(r"(?:我)?(?:再|先|顺手|顺便)?(?:看|问|检查|打开|取出|拿|找|读|翻)",after):
                    return {"action":"sequence", "steps":[(arrival,invite),(after,None)]}
    return invite


def settle_reply(world, proposal):
    who = proposal.get("target")
    if proposal.get("mode") == "decline" and who in world.present:
        line = "你向"+world.name(who)+"道了谢，婉谢了这趟同行。"
        world.state["memories"][who].append({"speaker":"亲历","at":world.clock,"text":line})
        return line, "success"
    return "眼前这趟路还没说定。你想同谁去哪儿？", "blocked"
