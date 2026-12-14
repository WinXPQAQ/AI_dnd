"""Player-visible references for open turns. Never infer authority from a reference."""
from __future__ import annotations

import re

from open_world import folded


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


# Only standalone requests for existing knowledge. Questions to another character
# and inspections of physical objects must stay on the normal action path.
_INVENTORY = re.compile(
    r"(?:我(?:的)?)?(?:身上|手里|随身|背包|物品栏|行囊|口袋)(?:里|中|现在|还|都|带着|带了|拿着|有)*"
    r"(?:什么|啥|哪些)(?:东西|物品|道具|装备|线索)?|(?:查看|检查|清点|看看)(?:一下)?(?:我的?)?(?:背包|物品栏|随身物品)"
)
_DIALOGUE = re.compile(
    r".{1,12}?(?:说|讲|提到|告诉我|问)(?:过|了|的|过了)?(?:什么|啥|哪句话)了?|谁说的"
)
_CLUES = re.compile(
    r"(?:这是|是|有|还有|这算|(?:我们?)?(?:都|还)?(?:有|知道|掌握|发现|找到|获得)(?:了|过)?)?"
    r"(?:什么|哪些|啥)?(?:新的?|已知的?)?(?:线索|证据|发现|收获|情报)(?:是什么|有哪些|呢|吗)?"
    r"|(?:我们?)?(?:都|还)?(?:发现|找到|看到|看见|听到|查到|翻出)了?些?什么"
)
_PLACES = re.compile(
    r"(?:(?:我|咱)?(?:想|先)?(?:看看|看一看|瞧瞧|思考一下|想一想|想想|确认一下|问一下|知道|了解)?)?"
    r"(?:(?:现在|目前|从这里|从这儿|出门|出去)?(?:能|可以|还能|还可以|能够|应该|该)?(?:去|走到|走向|走去|到|通往|通向|前往|往|逃到|逃往|离开去)"
    r"(?:哪里|哪儿|哪|哪些地方|什么地方|什么位置|哪几个地方)(?:去)?(?:呢|呀|啊|吗)?"
    r"|(?:这里|这儿|周围|附近|外面|门外)?(?:有|还有)(?:什么|哪些)(?:路|出口|通道|地方|去处|房间|车厢)(?:可以走|能走|能去|吗|呢)?"
    r"|(?:我|自己)(?:现在|目前)?(?:在哪(?:里|儿)?|在什么地方)(?:呢|呀|啊|吗)?)"
)
_PLACE_FALLBACK = re.compile(r"(?:能|可以|还能|还可以)(?:去|走到|走去|到|通往|通向)哪|(?:有|还有)(?:什么|哪些)(?:路|出口|通道|地方|去处)|(?:我|自己)(?:现在|目前)?在哪")


def is_place_query(text):
    return bool(_PLACE_FALLBACK.search(text or ""))


def recall_kind(text):
    query = text.strip().rstrip("。！？?! ")
    query = re.sub(r"^(?:我想问|请问)?(?:DM|主持人|旁白)[，,：: ]*", "", query, flags=re.I)
    if re.search(r"[，,。；;！!？?：:「」“”\"\n]|然后|接着|顺便", query):
        return None
    query = re.sub(r"^(我们?)?(?:刚才|刚刚|刚|之前|目前|现在|到目前为止|到底|那|所以)+", r"\1", query)
    if _PLACES.fullmatch(query):
        return "places"
    if _INVENTORY.fullmatch(query):
        return "inventory"
    if _DIALOGUE.fullmatch(query) and not re.search(r"你|您|^(?:我)?(?:问|对|向|请|告诉|跟)", query):
        return "dialogue"
    if _CLUES.fullmatch(query):
        return "clues"
    if re.fullmatch(r"我们?(?:都|还)?(?:想起|记得|知道)了?些?什么", query):
        return "memory"
    if re.fullmatch(r"(?:我)?(?:回忆|想一想|回想|梳理|总结)(?:一下)?(?:刚才|目前|已知|之前|的|所有|线索|证据|对话|事情|情况|记忆)*", query):
        return "memory"
    return None


def _excerpt(world, note):
    if note["kind"] in ("speech", "claim"):
        speaker = note.get("speaker")
        if speaker not in world.people and speaker != "player":
            return None
        who = "你" if speaker == "player" else world.known_name("player", speaker)
        return f"{who}说过「{note['text']}」"
    return note["text"]


def answer_excerpts(world, text, kind, refs, inventory):
    """Resolve IDs against the listener's projection, never the seed or raw fact texts."""
    if kind == "places":
        loc = world.player_view()["location"]
        scene = (world.places.get(world.location) or {}).get("scene", "")
        lines = [f"你现在在{loc['name']}。{scene}".strip()]
        exits, direct_ids = [], {world.location}
        for key, other, edge in world.neighbors(world.location):
            if not world.known_passage("player", key):
                continue
            direct_ids.add(other)
            place = world.places.get(other) or world.seed.get("locations", {}).get(other) or {}
            name = place.get("name") or edge.get("name") or other
            if edge.get("locked"):
                exits.append(f"{name}（锁着）")
            elif edge.get("closed"):
                exits.append(f"{name}（关着）")
            else:
                exits.append(name)
        if exits:
            lines.append("眼前可见的去处有：" + "、".join(exits) + "。")
        else:
            lines.append("眼前暂时没有已知的可通行出口。")
        others = [
            world.places[pid]["name"]
            for pid in world.state.get("discovered", ())
            if pid in world.places and pid not in direct_ids
        ]
        if others:
            lines.append("此外，你已到过或知道的其他地方还有：" + "、".join(others) + "。")
        return lines
    notes = world.knows("player")
    inventory = {i["id"]: i for i in inventory}
    if kind == "inventory":
        names = "、".join(i["name"] for i in inventory.values())
        return [f"你随身带着{names}。" if names else "你身上没带东西。"]
    if kind == "dialogue":
        notes = [n for n in notes if n["kind"] in ("speech", "claim")]
        names = {a for a in world.state["encountered"] if a in world.people and world.name(a) in text}
        if names:
            notes = [n for n in notes if n.get("speaker") in names]
        elif re.search(r"我(?:刚才|刚刚|之前|刚)?(?:说|讲|问)", text):
            notes = [n for n in notes if n["speaker"] == "player"]
        else:
            notes = [n for n in notes if n["speaker"] != "player"]
        inventory = {}
    by_id = {n["id"]: n for n in notes}
    lines = []
    for ref in refs[:8] if isinstance(refs, list) else ():
        if not isinstance(ref, str):
            continue
        if ref in by_id:
            line = _excerpt(world, by_id[ref])
        elif ref in inventory:
            line = f"你随身带着{inventory[ref]['name']}。"
        else:
            continue
        if line and line not in lines:
            lines.append(line)
    if not lines:
        # A failed selection must not send the player back to the room description.
        scenes = {place.get("scene") for place in world.places.values()}
        for note in reversed(notes):
            if kind != "dialogue" and (note.get("speaker") == "player" or note["text"] in scenes):
                continue
            if kind == "clues" and note["source"] == "开场前已知":
                continue
            line = _excerpt(world, note)
            if line:
                lines.append(line)
                break
    return lines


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
