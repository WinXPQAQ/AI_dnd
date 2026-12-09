"""Bind observations to people and objects at the player's current location."""
import re

from intent import character_labels, declares_rule


_LOOK = ("观察", "翻看", "查看", "检查", "看看", "看一眼", "看清", "细看", "盯着", "打量", "端详", "仔细看", "瞧", "扫过", "查验")
_COLLECT = ("包起", "包好", "捡起", "拾起", "收起", "拿起", "取走", "带走")
ACTIONS = {"observe_scene", "collect_scene"}


def resolve(world, words):
    head = re.split(r"[，,。；;！？?]", words, maxsplit=1)[0]
    if re.search(r"假如|要是|如果|等会|过会|打算|准备|明天|已经|昨天|想问|问|能否|能不能|要不要|(?:不(?:想|要|用)?|别)(?:再|去)?(?:看|查|捡|包|收)|[“「]", head):
        return None
    if re.search(r"(?:我|先|再)(?:去|回|前往|走到|赶到|走进|沿|循)|(?:请|让|托).{1,8}(?:查|看|捡|收)", head):
        return None
    subjects = world.get("scene_observations", {})
    matches = [(key, subject) for key, subject in subjects.items()
               if any(label in head for label in subject["mentions"])]
    if len(matches) != 1:
        return None
    key, subject = matches[0]
    if subject.get("collect") and declares_rule(head, [_COLLECT, subject["mentions"]]):
        return {"action": "collect_scene", "subject": key}
    if re.search(r"(?:带给|拿给|递给|给).{1,12}(?:瞧|看|验|辨认)", head):
        return None
    if any(verb in head for verb in _LOOK) or re.match(r"(?:我)?(?:就地|先|只|低头|抬眼)?看", head):
        return {"action": "observe_scene", "subject": key}
    return None


def _people(world, key, subject, words):
    labels = character_labels({"characters": world.seed["npcs"]})
    head = re.split(r"[，,。；;]", words, maxsplit=1)[0]
    named = {person for name, people in labels.items() if name in head for person in people}
    people = [person for person in world.present if not named or person in named]
    if not people:
        return "眼前见不到你要端详的人。", "blocked"
    lines = []
    for who in people:
        line = subject["people"].get(who)
        if line:
            lines.append(line)
            world.testimony_fact("sight:"+key+"/"+who+"@"+world.location_name(), line, "player",
                                 "在"+world.location_name()+"亲眼观察")
        else:
            lines.append(world.name(who)+"身上那一处从这个角度看不清。")
    for who in sorted(named - set(people)):
        lines.append(world.name(who)+"不在眼前。")
    return "".join(lines), "success"


def _visible(world, subject):
    item = subject.get("collect", {}).get("item")
    record = world.state["items"].get(item, {})
    if "found_at" in record and record["holder"] in ("player", world.location):
        return True
    return world.matches(subject.get("visible", {}))


def _collect(world, subject, words):
    spec = subject["collect"]
    item = spec["item"]
    held = world._holder(item)
    stock = world.state["items"][item]
    if held == "player":
        lines = [stock["name"]+"已经在你手上。"]
        outcome = "already"
    elif held != world.location or not _visible(world,subject):
        return spec["unavailable"], "blocked"
    else:
        wrap = spec.get("wrap")
        wrapped = wrap and declares_rule(words, [("包起", "包好", "裹起", "裹好"), wrap["mentions"]])
        if wrapped and world._holder(wrap["item"]) != item:
            if world._holder(wrap["item"]) != "player":
                return wrap["missing"], "blocked"
            world._give(wrap["item"], item)
        world._give(item, "player")
        world.state.get("placed_items", {}).pop(item, None)
        if "found_at" in stock:
            lines = ["你收回了留在"+world.location_name()+"的"+stock["name"]+"。"]
        else:
            stock["found_at"] = world.clock
            stock["found_where"] = world.location_name()
            world.testimony_fact("found:"+item, spec["finding"], "player", "本人在"+stock["found_where"]+"取到")
            lines = [wrap["text"] if wrapped else spec["text"]]
        outcome = "success"
    inquiry = re.search(r"(?:带给|拿给|请|给)([^，。！？；]{1,12}?)(?:查验|辨认|看看|验看|过目)", words)
    if inquiry:
        labels = character_labels({"characters": world.seed["npcs"]})
        named = labels.get(inquiry[1], set())
        if len(named) == 1 and spec.get("exhibit"):
            who = next(iter(named))
            if who in world.present:
                answer, witness_outcome = world.examine_together({"action":"witness", "exhibit":spec["exhibit"], "target":who})
                lines.append(answer)
                if witness_outcome == "success":
                    outcome = "success"
            else:
                lines.append(world.name(who)+"不在这里，你把它留在手里，等见面再拿出来。")
    return "".join(lines), outcome


def apply(world, proposal, words):
    key = proposal.get("subject")
    subject = world.seed.get("scene_observations", {}).get(key)
    actual = resolve(world.seed, words)
    if not actual or actual.get("subject") != key or actual["action"] != proposal["action"]:
        return "你还没动手。", "blocked"
    if proposal["action"] == "collect_scene":
        return _collect(world, subject, words)
    if "people" in subject:
        return _people(world, key, subject, words)
    if not _visible(world,subject):
        return subject["unavailable"], "blocked"
    lines = [subject["text"]]
    for fact in subject.get("facts", []):
        world.learn(fact, "player", "在"+world.location_name()+"亲自检视")
    tool = subject.get("instrument")
    if tool and declares_rule(words, [tool["verbs"], tool["mentions"]]):
        lines.append(tool["finding"] if world._holder(tool["item"]) == "player" else tool["missing"])
    sketch = subject.get("sketch")
    if sketch and declares_rule(words, [("画在","画到","画下","画出来","画出"), ("纸","图")]):
        if sketch.get("unmarked") and re.search(r"(?:可疑痕迹|撬痕|划痕).{0,6}画|画.{0,9}(?:可疑痕迹|撬痕|划痕)", words):
            lines.append(sketch["unmarked"])
        else:
            paper = next((p for p in world.seed.get("stationery", []) if world._holder(p)=="player"), None)
            if not paper:
                lines.append("手里没有空纸，图没画成。")
            else:
                world._give(paper, "used")
                world.state["items"]["drawing_"+paper] = {
                    "name":sketch["name"], "written":sketch["description"], "holder":"player",
                    "portable":True, "author":"player", "drawn_from":key,
                    "drawn_at":world.clock, "drawn_where":world.location_name(),
                }
                lines.append(sketch["text"])
    return "".join(lines), "success"
