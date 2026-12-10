"""Answer direct questions about the player's situation from public story data."""
import re


_WHO = r"我(?:现在|到底)?是谁"
_WHERE = r"(?:我(?:现在|目前|到底)?在(?:哪儿|哪里|哪|什么地方)|这是(?:哪儿|哪里|哪|什么地方))"
_GOAL = (r"(?:(?:我)?(?:现在|接下来|下一步)?(?:要|该|应该|得)(?:干嘛|干什么|做什么)"
         r"|(?:我)?(?:现在|接下来|下一步)?怎么办|我(?:来|到)这(?:里|儿)?(?:干嘛|干什么|做什么)"
         r"|我为什么(?:来|到)这(?:里|儿)?|我有什么任务)")
_QUESTION = rf"(?:{_WHO}|{_WHERE}|{_GOAL})"
_ORIENTATION = re.compile(rf"(?:请问|我想知道|我不知道)?{_QUESTION}(?:(?:然后|那)?{_QUESTION}){{0,2}}")


def player_orientation(text, player_name, view, public_setup):
    normalized = re.sub(r"[\s，,。.!！？?、；;]+", "", text)
    if not _ORIENTATION.fullmatch(normalized):
        return None

    identity = f"你是{player_name}"
    if public_setup.get("role"):
        identity += f"，{public_setup['role']}"
    hour, minute = divmod(view["minute"], 60)
    day = f"第{view['day']}天 " if view["day"] > 1 else ""
    paragraphs = [f"{identity}。现在是{day}{hour:02d}:{minute:02d}，你在{view['location']['name']}。"]

    appointment = view.get("appointment")
    if appointment:
        label = appointment["label"]
        goal = public_setup.get("goals", {}).get(label, "记得在{when}前到{where}，留意{label}。")
        when = appointment["when"].replace(" ", "").replace("今日", "今天")
        paragraphs.append(goal.format(when=when, where=appointment["where"], label=label))

    step = public_setup.get("first_step")
    connections = view["location"]["connections"]
    known_facts = {fact["id"] for fact in view["clues"]}
    if (step and appointment and appointment["label"] == step["appointment"]
            and view["location"]["id"] == step["from"]
            and any(place["id"] == step["destination"] for place in connections)
            and not known_facts.intersection(step.get("hide_after_facts", ()))):
        paragraphs.append(step["text"])
    elif view["npcs"]:
        paragraphs.append(f"{view['npcs'][0]['name']}就在你面前。你可以先问问眼下的情况。")
    elif connections:
        nearby = "、".join(place["name"] for place in connections[:2])
        paragraphs.append(f"从这里可以去{nearby}。")

    return "\n\n".join(paragraphs)
