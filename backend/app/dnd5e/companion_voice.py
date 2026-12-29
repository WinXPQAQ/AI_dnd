"""One visible speaker per beat. Recent public transcript lines survive reloads."""
from __future__ import annotations

from . import kernel, narrator

_PARTY = {
    "顾砚": ("守夜老兵，短句断开，先站位后护人，不用感叹号", "稳住。后背交给我。", "别抢这半步。让我先上。"),
    "沈清和": ("医者，从呼吸和手心谈起，从容温和", "先把气喘匀，我跟着你。", "手别攥得太紧，留些力气。"),
    "夜雀": ("快嘴盗贼，用价钱掩饰关心，末句翻转", "这趟亏了。算了，你平安就抵账。", "别逞能，抬你出去可得另加钱。"),
    "江弦": ("吟游诗人，听节拍与尾音，自问自答", "听见没？咱俩的脚步合上拍子了。", "别急着收尾，我还欠你一段和声。"),
}
_BOSSES = {
    "forge_hobgoblin": ("治军严整，只讲军令和条件", "报上来。谁准你踏进锻厅？", "且慢。各退半步，听听我的条件。"),
    "frost_fanatic": ("寒鸦祭司，低声布道，以冰雪喻信仰", "收声。雪正在听你说话。", "先让风歇一歇。你肯听个条件么？"),
    "crypt_wight": ("古老领主，以旧誓与债务论生死", "生者，谁许你惊扰长眠？", "旧债未必要用血偿。可愿听我一言？"),
}
_ENEMIES = {
    "goblin_1": ("胆小的斥候，嘴硬", "站住！我可没说我怕你！"),
    "goblin_2": ("抱怨差事的守卫", "偏挑我当值的时候来！"),
    "bellows_goblin": ("嫌热又嫌工钱少的炉工", "这点工钱还得挨打？"),
    "tower_cultist_a": ("紧张地背祷词", "寒鸦在上，别、别过来！"),
    "tower_cultist_b": ("冷静的守望者", "脚步放轻也没用。"),
    "crypt_ghoul_a": ("断续短词，只有饥饿", "热的……肉。"),
    "crypt_ghoul_b": ("断续短词，争食", "我的……别抢。"),
}


def speak(previous, result, rules, models, entries):
    if result.status != "committed" or result.state.get("ending"):
        return None
    facts = narrator.public_facts(result, rules)
    events = facts.get("events", [])
    if not events:
        return None
    state = result.state
    actors = {row["id"]: row["name"] for row in facts["visible_actors"]}
    kinds = {e["kind"] for e in events}
    start = "encounter_started" in kinds
    recent = entries[-12:]
    lines = [e for e in recent if e["kind"] == "npc"]
    party = actors.get("ally")
    hurt = any(a["id"] == "pc" and 0 < a["hp"] * 3 <= a["max_hp"] for a in facts["visible_actors"])
    change = previous["actors"]["pc"].get("zone") != state["actors"]["pc"].get("zone")
    critical = any(e.get("critical") for e in events)
    beat = ("发现机关" if "trap_discovered" in kinds else "险些撑不住" if hurt else "凌厉的一击" if critical
            else "遭遇敌手" if start else "踏入新区域" if change or previous["state_version"] == 0 else "")
    candidates = []
    for key in actors:
        row = state["actors"][key]
        if (row["hp"] <= 0 or kernel.actor_silenced(state, key)
                or kernel.conditions_for(state, key) & {"unconscious", "incapacitated", "paralyzed", "stunned", "dead"}):
            continue
        if key in _BOSSES:
            style, opening, offer = _BOSSES[key]
            before = previous["actors"].get(key, {})
            if (row["hp"] * 2 <= row["max_hp"] < before.get("hp", 0) * 2
                    and any(e.get("target_id") == key and e.get("amount") for e in events)):
                candidates.append((4, key, "试探议和，尚未停战", style, offer))
            elif start or not any(e.get("npc_id") == key for e in entries):
                candidates.append((3, key, "初次相遇", style, opening))
        elif key == "ally" and party in _PARTY and beat:
            style, first, second = _PARTY[party]
            candidates.append((2, key, beat, style, second if hurt or any(e["text"] == first for e in lines) else first))
        elif key in _ENEMIES and start:
            candidates.append((1, key, "迎敌", *_ENEMIES[key]))
    if not candidates:
        return None
    priority, key, beat, style, fallback = max(candidates)
    if priority < 3 and (len(lines) >= 2 or any(e["kind"] == "npc" for e in entries[-4:])):
        return None
    memory = [e["text"] for e in lines if e.get("npc_id") == key][-2:]
    if key == "ally" and beat == "发现机关":
        fallback = {"顾砚": "停。脚别落下去。", "沈清和": "先别伸手，慢慢退回来。",
                    "夜雀": "这活归我。工钱回头算。", "江弦": "慢一拍，听听脚下。"}[party]
    elif key == "ally" and critical:
        fallback = {"顾砚": "行。稳住脚下。", "沈清和": "好险，先松一松肩。",
                    "夜雀": "这一笔，够本。", "江弦": "好重的拍子，余音还在呢。"}[party]
    draft = narrator.propose(models, "npc", (
        '你只扮演指定角色。按节拍用一句中文接话，输出 JSON {"line":"…"}，最多三十五字。'
        '可称呼眼前的人，不写旁白、规则数值、未见事物或过去台词，不许承诺改变战局。'),
        {"speaker": actors[key], "voice": style, "beat": beat, "recent_lines": memory,
         "location": facts["location_name"], "visible_names": list(actors.values())})
    line = draft.get("line")
    if not narrator.safe(line, 35, state=state, facts=facts, role="npc") or line in memory:
        line = fallback
    if line in memory:
        return None
    return {"kind": "npc", "speaker": actors[key], "npc_id": key,
            "faction": "party" if key == "ally" else "hostile", "text": line}
