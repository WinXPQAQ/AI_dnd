"""Answer direct questions about the player's situation from public story data."""
import re


_WHO = r"我(?:现在|到底)?是谁"
_WHERE = r"(?:我(?:现在|目前|到底)?在(?:哪儿|哪里|哪|什么地方)|这是(?:哪儿|哪里|哪|什么地方))"
_GOAL = (r"(?:(?:我)?(?:现在|接下来|下一步)?(?:到底)?(?:要|该|应该|得)(?:干嘛|干吗|干什么|做什么)"
         r"|(?:我)?(?:现在|接下来|下一步)?怎么办|我(?:来|到)这(?:里|儿)?(?:干嘛|干什么|做什么)"
         r"|我为什么(?:来|到)这(?:里|儿)?|我有什么任务)")
_CONFUSION = (r"(?:(?:我)?(?:刚才|还是|完全)?没(?:有)?(?:听懂|看懂)|我(?:还|还是)?不明白"
              r"|我有点懵|能(?:再)?说清楚一点吗)")
_STAKES = (r"(?:关我什么事[啊呀吗]?|为什么(?:非要|要)我(?:来)?管(?:这两件货|这件事)?"
           r"|(?:我)?不管(?:这两件货|这件事)?(?:会)?(?:怎样|怎么样|有什么后果))")
_QUESTION = rf"(?:{_WHO}|{_WHERE}|{_GOAL}|{_CONFUSION}|{_STAKES})"
_ORIENTATION = re.compile(rf"(?:请问|我想知道|我不知道)?{_QUESTION}(?:(?:然后|那)?{_QUESTION}){{0,5}}")


def player_orientation(text, player_name, view, public_setup):
    normalized = re.sub(r"[\s，,。.!！？?、；;]+", "", text)
    if not _ORIENTATION.fullmatch(normalized):
        return None
    return orientation_text(player_name, view, public_setup, include_stakes=bool(re.search(_STAKES, normalized)))


def orientation_text(player_name, view, public_setup, *, include_stakes=False):
    identity = f"你是{player_name}"
    if public_setup.get("role"):
        identity += f"，{public_setup['role']}"
    hour, minute = divmod(view["minute"], 60)
    day = f"第{view['day']}天 " if view["day"] > 1 else ""
    paragraphs = [f"{identity}。现在是{day}{hour:02d}:{minute:02d}，你在{view['location']['name']}。"]

    appointment = view.get("appointment")
    reviewed_goal = None
    if appointment:
        label = appointment["label"]
        if appointment.get("reviewed"):
            reviewed_goal = public_setup.get("reviewed_goals", {}).get(label)
        goal = reviewed_goal or public_setup.get("goals", {}).get(label, "记得在{when}前到{where}，留意{label}。")
        when = appointment["when"].replace(" ", "").replace("今日", "今天")
        paragraph = goal.format(when=when, where=appointment["where"], label=label)
        if include_stakes:
            paragraph += public_setup.get("stakes", {}).get(label, "")
        paragraphs.append(paragraph)

    step = public_setup.get("first_step")
    connections = view["location"]["connections"]
    known_facts = {fact["id"] for fact in view["clues"]}
    if (step and appointment and appointment["label"] == step["appointment"]
            and view["location"]["id"] == step["from"]
            and any(place["id"] == step["destination"] for place in connections)
            and not known_facts.intersection(step.get("hide_after_facts", ()))):
        paragraphs.append(step["text"])
    elif view["npcs"] and not reviewed_goal:
        paragraphs.append(f"{view['npcs'][0]['name']}就在你面前。你可以先问问眼下的情况。")
    elif connections:
        nearby = "、".join(place["name"] for place in connections[:2])
        paragraphs.append(f"从这里可以去{nearby}。")

    return "\n\n".join(paragraphs)


def scene_stalled(before, after, changes, trace):
    if (after["finished"] or trace["dm"].get("completed_story_rule") or trace["dm"].get("published_shortcut_reply")
            or any(change["kind"] != "time" for change in changes)):
        return False
    for field in ("location", "appointment", "meetings", "witnesses", "receipts"):
        if before.get(field) != after.get(field):
            return False
    usable_reply = any(window.get("guardrail", {}).get("status") in {"passed", "retried"}
                       and (window.get("committed_text") or window.get("raw_output", "")).strip()
                       for window in trace["npcs"])
    if usable_reply:
        return False
    deliberate_wait = any(step in {"wait", "attend"} for step in trace["dm"]["proposed_steps"])
    return not deliberate_wait or bool(trace["world_diff"]["rejected_actions"])
