"""Player-visible references for open turns. Never infer authority from a reference."""
from __future__ import annotations

import re

from open_world import folded, unsupported_clue


_GROUPS = ("items", "npcs", "places")
_WINDOW = 3


def visible_focus(world, focus, tool=None):
    """Recheck the chosen turn, never substitute an older target when it disappears."""
    items = world.visible_items("player")
    if tool == "take":
        items = {i for i, obj in items.items() if obj["holder"] == world.location and not obj.get("fixed")}
    elif tool in ("drop", "hide", "show", "transfer"):
        items = {i for i, obj in items.items() if obj["holder"] == "player"}
    local = world.here("player")
    audible = set(world.visible_places("player")) if tool in (None, "speak") else set()
    places = {world.location}
    for key, other, _ in world.neighbors(world.location):
        if world.known_passage("player", key):
            places.update((key, other))
    return {
        "items": [i for i in focus["items"] if i in items],
        "npcs": [a for a in focus["npcs"] if a in local or world.position(a) in audible],
        "places": [p for p in focus["places"] if p in places],
    }


def _frames(world, turn):
    for frame in world.state.get("focus_history") or ():
        if isinstance(frame, dict) and type(frame.get("turn")) is int and 0 < turn - frame["turn"] <= _WINDOW:
            yield frame


def recent_focus(world, turn, *, opening=False):
    focus = {key: [] for key in _GROUPS}
    for frame in reversed(list(_frames(world, turn))):
        for key in _GROUPS:
            if not focus[key] and isinstance(frame.get(key), list) and all(isinstance(i, str) for i in frame[key]):
                focus[key] = frame[key]
        # An unqualified "open it" can mean a door or an object. Only compare
        # candidates from the most recent turn that actually involved either.
        if opening and (focus["items"] or focus["places"]):
            break
    if opening:
        focus["places"] = [p for p in focus["places"] if p != world.location]
    return visible_focus(world, focus)


def opening_choices(world, focus):
    if not (focus["items"] and focus["places"]):
        return ()
    doors = [edge["name"] for key, other, edge in world.neighbors(world.location)
             if edge.get("name") and (key in focus["places"] or other in focus["places"])]
    if not doors:
        return ()
    return (*doors, *(world.state["items"][key]["name"] for key in focus["items"]))


def move_focus(world, outcome):
    """A partial move can leave the player facing a specific barrier."""
    barriers = {key for key, _, edge in world.neighbors(world.location)
                if (edge.get("closed") or edge.get("locked")) and edge.get("name")
                and edge["name"] in outcome.text and world.known_passage("player", key)}
    return barriers or {world.location}


def remember_turn(world, turn, first_note, places, tools):
    """Persist one unordered set per category. No proposals, ambient cast or unseen actions."""
    items = {t["args"]["item"] for t in tools if t["ok"] and "item" in t["args"]}
    npcs = set()
    for row in world.state["observations"][first_note:]:
        if "player" not in row["audience"]:
            continue
        items.update(row.get("holdings", ()))
        if row.get("item"):
            items.add(row["item"])
        if row["kind"] == "speech":
            other = row["addressed_to"] if row["speaker"] == "player" else row["speaker"]
            if other:
                npcs.add(other)
        elif "action" in row:
            npcs.update(a for a in (row.get("actor"), row.get("target")) if a in world.people)
    # Keep the latest witnessed IDs even if they just went out of reach. Otherwise
    # handing something away would silently switch the pronoun to an older item.
    frame = {"items": sorted(items), "npcs": sorted(npcs), "places": sorted(places)}
    if any(frame.values()):
        history = [f for f in _frames(world, turn) if turn - f["turn"] < _WINDOW]
        world.state["focus_history"] = history + [{"turn": turn, **frame}]


def _options(world, names):
    """Only snapshot visible operands. Compare IDs and custody again after a reload."""
    options = {key: {} for key in _GROUPS}
    for key, item in world.visible_items("player").items():
        if item["name"] in names:
            options["items"][key] = [item["name"], item["holder"], bool(item.get("hidden"))]
    for actor in world.here("player"):
        if world.name(actor) in names:
            options["npcs"][actor] = [world.name(actor)]
    for key, other, edge in world.neighbors(world.location):
        if world.known_passage("player", key) and edge.get("name") in names:
            options["places"][key] = [edge["name"], bool(edge.get("locked")), bool(edge.get("closed"))]
    return options


def pending_question(world, turn, text, names, focus):
    # Never park a model call. On resumption the original action is parsed afresh
    # and can only bind to one of the displayed choices.
    options = _options(world, names)
    if len(set(names)) != sum(map(len, options.values())) or len(text) > 240:
        return None
    return {"turn": turn, "location": world.location, "text": text, "options": options,
            "names": list(names), "focus": focus, "present": sorted(world.here("player"))}


def pending(world, turn):
    question = world.state.get("turn_context", {}).get("pending")
    if question and question["turn"] == turn - 1 and question["location"] == world.location:
        return question
    return None


def resolve_choice(world, question, text):
    """A bare answer can supply one operand. No new verbs, quotes or extra instructions."""
    if not question or "options" not in question:
        return None
    answer = text.strip().rstrip("。！!").strip()
    if not re.fullmatch(r"[\w ·]+", answer):
        return None
    answer = re.sub(r"^(?:就选|我选|选|就要|我要|就)", "", answer).replace(" ", "").removesuffix("吧")
    matches = []
    for group, options in question["options"].items():
        for key, (label, *_) in options.items():
            name = label.replace(" ", "")
            if answer == name or (len(answer) >= 2 and name.endswith(answer)):
                matches.append((group, key))
    if len(matches) != 1 or question["options"] != _options(world, question["names"]):
        return None
    group, key = matches[0]
    focus = question["focus"]
    if question["present"] != sorted(world.here("player")) or focus != visible_focus(world, focus):
        return None
    narrowed = {**focus, group: [key]}
    if group in ("items", "places"):
        narrowed["places" if group == "items" else "items"] = []
    return narrowed, key


def recent_block(world, turn):
    block = world.state.get("turn_context", {}).get("blocked")
    if block and block["location"] == world.location and 0 < turn - block["turn"] <= _WINDOW:
        return block
    return None


def remember_block(world, turn, text, reason, previous, feedback=""):
    # The previous public response is only a repetition hint. It grants no facts
    # or actions and is deliberately absent from every NPC's context.
    world.state["turn_context"] = {"blocked": {
        "turn": turn, "location": world.location, "attempt": text[:100], "reason": reason[:160],
        "last_reply": feedback[:360],
        "consecutive": previous["consecutive"] + 1 if previous and previous["turn"] == turn - 1 else 1,
    }}


def clarification(candidates):
    names = list(dict.fromkeys(candidates))
    if len(names) < 2:
        return "你指的是哪一个？"
    return f"你指的是{'、'.join(names[:-1])}，还是{names[-1]}？"


# Match complete questions. Never promote a substring of an action or an
# in-character question to a read-only command.
_INVENTORY = re.compile(
    r"(?:我(?:的)?)?(?:看看|查看|检查)?(?:身上|手里|随身|背包|物品栏|行囊|口袋)(?:里|中|现在|还|都|带着|带了|拿着|有|些)*"
    r"(?:什么|啥|哪些)(?:东西|物品|道具|装备|线索)?|(?:我想|我)?(?:查看|检查|清点|看看)(?:一下)?(?:我的?)?(?:背包|物品栏|随身物品)|我有(?:什么|哪些)(?:物品|道具|装备)"
)
_UTTERANCE = re.compile(
    r"(?:(?:我想|我)?(?:回忆|回想|想想|回顾)(?:一下)?)?"
    r"(?P<who>[\w·]{1,10}?)(?:刚才|刚刚|刚|之前|上次|最后|当时)?(?:都|还)?(?:跟我|对我)?"
    r"(?:说|讲|提到|告诉我|问)(?:过|了|的|过了)?(?:我)?(?:什么|啥|哪句话)了?"
)
_CLUES = re.compile(
    r"(?:这是|是|有|还有|这算|(?:我们?)?(?:都|还)?(?:有|知道|掌握|发现|找到|获得)(?:了|过)?)?"
    r"(?:什么|哪些|啥)?(?:新的?|已知的?)?(?:线索|证据|发现|收获|情报)(?:是什么|有哪些|呢|吗)?"
    r"|(?:我们?)?(?:都|还)?(?:发现|找到|看到|看见|听到|查到|翻出)了?些?什么"
    r"|(?:回顾|总结|梳理|整理|回忆|想想)(?:一下)?(?:目前|已知|刚才|所有|新|的|见到|看到)*(?:线索|证据)"
    r"|把(?:我|我们)?(?:知道的|目前的|现有的)?(?:线索|证据)(?:捋|理|整理|梳理)一下"
    r"|(?:我想知道|我知道的|我发现的)(?:有哪些|有什么)?(?:线索|证据)(?:有哪些|有什么)?"
)
_PLACES = re.compile(
    r"(?:我|咱)?(?:想|先)?(?:看看|看一看|瞧瞧|思考一下|想一想|想想|确认一下|知道|了解)?"
    r"(?:(?:我)?(?:现在|目前|从这里|从这儿|从这)?(?:能|可以|还能|还可以|能够|应该|该)?(?:去|走到|走向|走去|到|通往|通向|前往|往|逃到|逃往|离开去)"
    r"(?:哪里|哪儿|哪|哪些地方|什么地方|什么位置|哪几个地方)(?:去)?(?:呢|呀|啊|吗)?"
    r"|(?:这里|这儿|周围|附近|外面|门外)?(?:有|还有)(?:什么|哪些)(?:路|出口|通道|地方|去处|房间|车厢)(?:可以走|能走|能去|吗|呢)?"
    r"|(?:我|自己)(?:现在|目前)?(?:在哪(?:里|儿)?|在什么(?:地方|位置)|在几号(?:包厢|车厢))(?:呢|呀|啊|吗)?)"
    r"|(?:我)?(?:观察|看看|查看|确认)(?:一下)?(?:我|自己)?(?:现在|当前|所在|的)*(?:位置|地点|方位)"
    r"|(?:我)?(?:环顾|看看)(?:一下)?(?:四周|周围环境)|(?:这里|附近|身边|眼前|周围|我身边)(?:都|还)?有谁"
)
_SITUATION = re.compile(
    r"(?:我)?(?:想|先|快速[的地]?|仔细|再)*(?:整理|理清|理一理|梳理|分析|想想|想一想|回顾|复盘|捋一捋)"
    r"(?:一下)?(?:自己|我|当前|目前|眼下|现在|当下|的)*(?:思路|处境|情况|局面|形势|现状)"
)
_MEMORY = re.compile(
    r"我们?(?:都|还)?(?:想起|记得|知道)了?些?什么"
    r"|(?:我)?(?:回忆|想一想|回想|梳理|总结|回顾)(?:一下)?(?:刚才|目前|已知|之前|的|所有|线索|证据|对话|事情|情况|记忆)*"
)
_DOCUMENT = re.compile(r"(?:我记得|回忆一下|刚才|之前|那张|那封|这张|这封|的)*([\w·]{1,10}?)(?:上面?|里|里面)?写(?:着|的|了)?什么(?:内容|字)?")
_ACTION = re.compile(r"去|出门|出去|走|进|听|拿|给|找|叫|喊|问|请|看|跟|对|告诉|冲|向|打开|开门|关门|偷|搜|翻|探|推|拉|放|等|再|和|把|想|你|您|然后|检查|阅读|查看|敲|捡|取|藏|递|丢|试试|砸|询|读")


def read_requests(text):
    """Return all requested read types and subjects, or none if any clause is actionable."""
    query = re.sub(r"^(?:(?:我想问|请问)?(?:DM|主持人|旁白)|请问)[，,：: ]*", "", text.strip(), flags=re.IGNORECASE)
    requests = []
    for part in re.split(r"[，,。；;！？!?]+", query):
        if not part.strip():
            continue
        part = re.sub(r"^(我们?)?(?:刚才|刚刚|刚|之前|目前|现在|到目前为止|到底|那(?![张封])|所以)+", r"\1", part.strip())
        if _PLACES.fullmatch(part):
            request = ("places", "")
        elif _INVENTORY.fullmatch(part):
            request = ("inventory", "")
        elif _CLUES.fullmatch(part):
            request = ("clues", "")
        elif _SITUATION.fullmatch(part):
            request = ("situation", "")
        elif _MEMORY.fullmatch(part):
            request = ("memory", "")
        elif part in ("谁说的", "谁在说谎", "谁在撒谎", "他们都说了什么", "他们说了什么"):
            request = ("dialogue", "")
        elif match := _UTTERANCE.fullmatch(part):
            who = match["who"]
            if _ACTION.search(who):
                return ()
            request = ("dialogue", "我" if who == "自己" else who)
        elif re.fullmatch(r"(?:请)?(?:直接)?(?:剧透|揭晓|告诉我)(?:凶手|真凶|结局|真相)[\w/、 ]*", part) and not re.search(
                r"然后|顺便|再|移动|出门|走|开门|拿|问|检查|搜|交给|喊", part):
            request = ("spoiler", "")
        elif match := _DOCUMENT.fullmatch(part):
            if _ACTION.search(match[1]):
                return ()
            request = ("document", match[1])
        else:
            return ()
        if request not in requests:
            requests.append(request)
    # A compound question may include an attempt to read a physical document.
    if len(requests) > 1 and any(kind in ("document", "spoiler") for kind, _ in requests):
        return ()
    return tuple(requests)


def recall_kind(text):
    requests = read_requests(text)
    return requests[0][0] if requests else None


def _excerpt(world, note):
    if note["kind"] in ("speech", "claim"):
        speaker = note.get("speaker")
        if speaker not in world.people and speaker != "player":
            return None
        who = "你" if speaker == "player" else world.known_name("player", speaker)
        return f"{who}说过「{note['text']}」"
    text = note["text"]
    # The inspection was witnessed, not the object's subsequent custody or state.
    if _inspection(note):
        name = world.state["items"].get(note["item"], {}).get("name")
        if name and name not in text:
            if text.startswith("拼得出"):
                return f"从{name}上{text}"
            return f"你查看{name}时发现，{text}"
    return text


def _inspection(note):
    return (note["kind"] == "observation" and note.get("item") is not None
            and "holdings" in note and not note.get("action"))


def _places(world, view):
    name = view["location"]["name"]
    people = "、".join(n["name"] for n in view["npcs"])
    exits = []
    for key, other, edge in world.neighbors(world.location):
        if world.known_passage("player", key):
            status = "（锁着）" if edge.get("locked") else "（关着）" if edge.get("closed") else ""
            exits.append(world.place_name(other) + status)
    return {
        "here": f"你现在在{name}。",
        "present": f"这里还有{people}。" if people else "眼下这里只有你一个人。",
        "exits": ("眼前可见的去处有" + "、".join(exits) + "。") if exits else "眼前暂时没有已知的出口。",
    }


def _spoken(world, notes, subject, text):
    for n in reversed(notes):
        if n["kind"] not in ("speech", "claim"):
            continue
        speaker = n.get("speaker")
        if subject == "我":
            if speaker != "player":
                continue
            if "问" in text and not re.search(r"[？?]|吗|呢|哪|谁|什么|怎么|能否|有没有", n["text"]):
                continue
        elif speaker not in world.people:
            continue
        elif subject and subject not in ("他", "她", "对方"):
            aliases = world.seed["npcs"].get(speaker, {}).get("aliases", ())
            if subject not in (world.known_name("player", speaker), world.people[speaker]["role"], *aliases):
                continue
        yield n
        if subject and re.search(r"刚|最后|上次", text):
            break


def document_notes(world, notes, subject):
    return (n for n in reversed(notes) if _inspection(n)
            and subject in world.state["items"].get(n["item"], {}).get("name", ""))


def _evidence(note, scenes):
    # The public timeline also contains actions and unsuccessful searches.
    if note["kind"] != "observation" or note["source"] == "开场前已知":
        return False
    if note["text"] in scenes and not unsupported_clue(note["text"]):
        return False
    if "action" in note:
        return bool(note.get("holdings") and "发现" in note["text"])
    # A change the player dictated to an object's state isn't a discovery.
    return not note.get("item") or _inspection(note)


def recall_sources(world, requests, view, text):
    """Build the complete turn-local citation namespace from the player's own projection."""
    sources, required = {}, []
    if any(k == "spoiler" for k, _ in requests):
        return {}, []
    notes = world.knows("player")
    scenes = {place.get("scene") for place in world.places.values()}
    items = view["inventory"]
    for kind, subject in requests:
        if kind == "inventory":
            names = "、".join(i["name"] for i in items)
            sources["inventory"] = f"你身上有{names}。" if names else "你身上没带东西。"
            required.append("inventory")
            continue
        if kind == "places":
            places = _places(world, view)
            sources.update(places)
            required.extend(places)
            if scene := world.places[world.location].get("scene"):
                sources["scene"] = scene
            continue
        if kind == "situation":
            sources["now"] = f"现在是{view['time']}，你在{view['location']['name']}。"
            required.append("now")
            # A known time constraint can fall outside the recent window.
            deadline = next((n for n in reversed(notes) if n["source"] == "开场前已知"
                             and n["kind"] == "observation" and re.search(r"\d{1,2}[:：]\d{2}", n["text"])), None)
            if deadline:
                sources[deadline["id"]] = deadline["text"]
                required.append(deadline["id"])
        if kind == "dialogue":
            selected = _spoken(world, notes, subject, text)
        elif kind == "document":
            selected = document_notes(world, notes, subject)
        elif kind == "clues":
            selected = (n for n in reversed(notes) if _evidence(n, scenes))
        else:
            selected = (n for n in reversed(notes) if n.get("speaker") != "player" and
                        (n["source"] == "开场前已知" or _evidence(n, scenes) or n["kind"] in ("speech", "claim")))
        lines, speakers = {}, {}
        for note in selected:
            line = _excerpt(world, note)
            if not line or line in lines.values():
                continue
            lines[note["id"]] = line
            if note.get("speaker"):
                speakers.setdefault(note["speaker"], note["id"])
            if len(lines) >= 16:
                break
        if kind in ("dialogue", "document"):
            if not lines:
                # Opening summaries are not transcripts. Never attribute invented words.
                summary = next((n["text"] for n in notes if subject and n["source"] == "开场前已知"
                                and n["text"].startswith(subject + "通知")), None)
                if kind == "dialogue" and summary:
                    sources["notice"] = "通知的大意是，" + summary
                    required.append("notice")
                elif len(requests) > 1:
                    sources["missing_speech"] = "你还没有这段对话的记录。"
                    required.append("missing_speech")
                continue
            if kind == "dialogue" and not subject:
                required.extend(list(speakers.values())[:3])
            else:
                required.append(next(iter(lines)))
        if kind == "clues":
            required.extend(list(lines)[:2])
            if not lines and len(requests) > 1:
                sources["no_clues"] = "你还没发现新的线索。"
                required.append("no_clues")
        sources.update(lines)
        if kind in ("memory", "situation"):
            for i, item in enumerate(items):
                # Don't amplify an improvised description into an independent clue.
                row = world.state["items"][item["id"]]
                if world._improvised(row):
                    continue
                detail = f"（{item['state']}）" if item.get("state") and not row.get("altered") else ""
                sources[f"item_{i}"] = f"你身上有{item['name']}{detail}。"
            if kind == "situation":
                latest = next((n["id"] for n in reversed(notes) if n["id"] in lines and _evidence(n, scenes)), None)
                anchor = latest or next((f"item_{i}" for i, item in enumerate(items)
                                         if item.get("state") and f"item_{i}" in sources), None)
                if anchor:
                    required.append(anchor)
    return sources, list(dict.fromkeys(required))


def answer_excerpts(world, text, kind, refs, inventory):
    """Compatibility entry for callers that need individual verified lines."""
    view = {**world.player_view(), "inventory": inventory}
    requests = read_requests(text)
    if not requests or requests[0][0] != kind:
        return []
    sources, required = recall_sources(world, requests, view, text)
    chosen = [r for r in refs if isinstance(r, str) and r in sources] if isinstance(refs, (list, tuple)) else []
    return [sources[k] for k in dict.fromkeys(required + chosen)]


def obstacle(world, text):
    # Use only public constraints that match the attempted action. Never copy
    # the planner's private world constraints, guesses or unseen routes.
    for rule in world.seed.get("public_obstacles", ()):
        if "places" in rule and world.location not in rule["places"]:
            continue
        if "requires" in rule and rule["requires"] not in world.visible_items("player"):
            continue
        if any(term in text for term in rule["terms"]):
            return rule["reason"]
    return "试过这一回，眼前的情形没有改变。"


def attempt_feedback(world, turn, text, candidate, previous):
    reason = obstacle(world, text)
    reply = candidate or reason
    if previous and previous["reason"] == reason:
        if folded(reply) == folded(previous["last_reply"]):
            reply = reason if reply != reason else "再试一遍，结果还是一样。" + reason
    remember_block(world, turn, text, reason, previous, reply)
    return reply
