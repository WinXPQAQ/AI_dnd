"""Export a saved player transcript with stable turn numbers for independent review."""
import argparse
import json
from pathlib import Path


def notebook(view):
    if not view:
        return ""
    place = view["location"]
    heading = "收场时的现场" if view["finished"] else "现场手记"
    return (heading + " · " + view["time"] + " · " + place["name"] +
            "\n\n相连的路：" + "、".join(p["name"] for p in place["connections"]) +
            "。在场：" + "、".join(p["name"] for p in view["npcs"]) +
            "。携带：" + "、".join(p["name"] for p in view["inventory"]) +
            "。已知：" + " ".join(c["text"] for c in view["clues"]) +
            ("\n\n见证：" + "；".join(v["text"] for v in view["witnesses"]) if view.get("witnesses") else "") +
            ("\n\n经手：" + "；".join(v["text"] for v in view["receipts"]) if view.get("receipts") else "") +
            ("\n\n约见：" + "；".join(v["status"] + " · " + v["text"] for v in view["meetings"]) if view.get("meetings") else "") +
            ("\n\n约定：" + "；".join(v["status"] + " · " + v["text"] + (" → "+v["followup"] if v.get("followup") else "") for v in view["agreements"]) if view.get("agreements") else ""))


def transcript(snapshot):
    lines = []
    turn = 0
    world = snapshot["world"]
    views = {t["turn"]:t["public_view"] for t in world.get("turn_log",[]) if "public_view" in t}
    views[0] = world.get("initial_public")
    for entry in snapshot["entries"]:
        if entry["kind"] == "player":
            if views.get(turn):
                lines.append(notebook(views[turn]))
            turn += 1
            lines.append(f"## 第 {turn} 回合")
        elif not lines:
            lines.append("## 开场")
        ending = world.get("ending") or {}
        if entry is snapshot["entries"][-1] and ending.get("afterword") and entry["text"]==ending["text"]:
            lines.extend([f'**{entry["speaker"]}**', ending["scene"],
                          f'### {ending["afterword"]["label"]}', ending["afterword"]["text"]])
        else:
            lines.extend([f'**{entry["speaker"]}**',entry["text"]])
    if views.get(turn):
        lines.append(notebook(views[turn]))
    if turn != snapshot["turn"]:
        raise ValueError("公开行动数与存档回合不一致")
    return "\n\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("save",type=Path)
    parser.add_argument("output",type=Path)
    args = parser.parse_args()
    snapshot = json.loads(args.save.read_text(encoding="utf-8"))
    args.output.write_text(transcript(snapshot),encoding="utf-8")
