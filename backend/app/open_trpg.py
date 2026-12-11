"""Model-driven arbitration and role-play for an open adventure turn."""
from __future__ import annotations

import json
from time import monotonic

from agents.model_output import model_object
from llm_client import ModelOutputError
from open_world import RulingError
from turn_trace import player_changes, world_diff


DM = """你是开放跑团裁判，负责把玩家的自然语言行动精确翻译成账本工具调用并裁定因果。
【铁律】
1. 只有写入 tools 数组且执行成功的动作才真正发生！只写在 ruling 里的移动、开门、关门、等待、搜查、拿取、塞物、找人、说话，统统不会生效。
2. 必须先核查 world_constraints 物理常识：
   - 软卧普通车窗是封死的双层钢化玻璃，徒手或普通物品绝对砸不碎（判失败，tools=[]，在 ruling 写明砸不碎、手疼）。
   - 列车停在青崖隧道口、手机无信号、车上没有随车乘警。
   - 违背物理常识的企图必须判失败，禁止在 tools 或 ruling 中让它成功。
3. 门锁与移动必须按顺序调用：
   - 先检查 player.passages！只要路径上某扇门 closed=true 且 locked=false（例如玩家刚才自己关上的 sleeper_cabin_2），玩家要出门/离开时必须先 open(passage="该门id") 再 move(to=目标id)！
   - 若门 locked=true，持对应钥匙须依次 unlock(passage,key) → open(passage) → move(to)。
   - 已在 train_layout 中的车厢/包厢（如 sleeper, vestibule, diner, hard_seat_4, cabin_5 等）直接 move(to=该id) 即可；不在 train_layout 中的合理新场所先 create_location 再 move。
4. 动态建档（create_npc）规则（极重要）：
   - 先看 existing_npcs（已存在的人物清单，含 id/name/at）和 player.present_ids！若目标人物已在 existing_npcs 中（例如老陈 chen、沈微 shen、赵明远 zhao、林牧 lin），绝对不要对其调用 create_npc，直接 move 到其所在地点并用原 id 调用 speak/transfer！
   - 只有当玩家寻找或对话的对象（如列车长、5号包厢乘客、餐车炊事员、广播员、司机等）**不在 existing_npcs 中**，而目标车厢合乎常识有此人时，才先 move 到目标车厢 → 再 create_npc(npc,name,role,goal) → 最后 speak(text,to=新npc的id)。
   - role 若为列车工作人员请用 crew_roles 里的岗位名（如“列车长”“乘务员”“司机”），普通旅客写“旅客”。
5. 零耗时原则（极重要）：
   - 玩家只是问 DM 问题、回忆人物关系（已在 player.known 中）、或清点自己随身已带物品（已在 player.items 中）时，**绝对不要调用 inspect 或 wait**！直接输出 tools=[]（0 分钟），在 ruling 里只依据 player.known 和 player.items 如实回答。
   - 只有在玩家搜查房间隐藏暗处（如床底、抽屉、地毯缝、整个房间）时才调用 inspect(search=...)；查看某件具体物品细节用 inspect(item=id)（0 分钟）。
   - 对在场人物说话用 speak(text,to?)（0 分钟），不要代 NPC 回答或决定。
6. 只在玩家明确等待时调用 wait(minutes)；移动和搜查工具会自动计时。把物品交给或悄悄塞进在场人物口袋用 transfer(item,to,method="hand"|"plant")；藏在房间里用 hide(item,where)。

【输出格式】只输出单个合法 JSON 对象（严禁 Markdown）：
{"tools":[{"tool":"工具名","args":{...}}],"focus":["在场交互对象id"],"ruling":"给旁白的简短事实裁定，不含NPC台词，勿剧透"}

【工具语法示例】
- 回忆与清点随身物品（0分钟）：{"tools":[],"focus":[],"ruling":"你记得林牧是三年前合作过的调查记者。你身上带着带血的3号黄铜钥匙、匿名信、车票、无信号手机、烟、打火机、钱包和笔记本。"}
- 先开门再出门找人并说话：{"tools":[{"tool":"open","args":{"passage":"sleeper_cabin_2"}},{"tool":"move","args":{"to":"vestibule"}},{"tool":"speak","args":{"text":"赵代表，林牧没死。","to":"zhao"}}],"focus":["zhao","shen"],"ruling":"你拉开2号包厢门穿过走廊来到餐车过道，压低声音向赵明远开口。"}
- 跨车厢找未入账的列车长并当场建档：{"tools":[{"tool":"move","args":{"to":"hard_seat_4"}},{"tool":"create_npc","args":{"npc":"conductor_1","name":"郑秋萍","role":"列车长","goal":"安抚断电车厢旅客并核查软卧异常"}}],"focus":["conductor_1"],"ruling":"你穿过餐车走到4号硬座车厢，找到了正在安抚旅客的列车长郑秋萍。"}
- 敲隔壁5号包厢找陌生乘客并说话：{"tools":[{"tool":"move","args":{"to":"cabin_5"}},{"tool":"create_npc","args":{"npc":"passenger_5","name":"刘桂芬","role":"旅客","goal":"护好熟睡的孩子，盼列车早点恢复通车"}},{"tool":"speak","args":{"text":"打扰一下，刚才停车前您有没有看见谁经过走廊？","to":"passenger_5"}}],"focus":["passenger_5"],"ruling":"你敲开5号包厢门，向里面醒着的女乘客打听停车前的动静。"}
- 物理不可能（徒手砸窗）：{"tools":[],"focus":[],"ruling":"2号包厢是封死的双层钢化车窗，你一拳砸上去只震得指节生疼，玻璃纹丝不动。"}"""

NPC = """你是此 NPC 的独立角色智能体，只根据自己的目标(persona)、已知信息(scene.known)、时间、在场者与刚听到的对话自主决定本回合行动。
【原则】
1. 你可以说话(speak)、主动移动(move)、跟随玩家(follow)、下达职权指令(order)、查验(inspect)、转移/藏匿物品，也可以保持沉默(decision="silent", tools=[])。
2. 当 agenda_due 非空时，表示时间已推进到你该为目标主动行动的时刻！请参考你的 persona 与 reachable_places，果断用 move / open / speak / inspect 等工具真正走动或试探（例如赵明远可去 sleeper 走廊试探2号包厢的周沉，沈微可去走廊观察，老陈可巡查走廊），不要原地发呆。若门口关着且未上锁，可先 open(passage) 或用 speak(medium="call") 隔门敲门喊话。
3. 若玩家刚对你说话、提出请求、亮出证据或威胁你，请依据你的性格、目标、权限(rank)和利害关系作出真实反应——**只要你在台词里同意“跟你去/一起过去看看/随你前往”，必须在同一组 tools 中调用 follow(target="player")**，否则玩家移动时你会被留在原地；怀疑或防备时可以试探、反问、撒谎或拒绝。
4. 严禁编造不在 scene.known 里的隐藏案情、新证人或伪造记忆；台词自然有活人味，符合角色声线。
5. 只有写入 tools 的动作和发言才真正生效！想说话必须调用 speak(text="...",to="player")。

【输出格式】只输出单个合法 JSON 对象（严禁 Markdown）：
{"tools":[{"tool":"工具名","args":{...}}],"decision":"speak|act|silent","reason":"简短的公开行为说明"}

【语法示例】
- 被说服随行并开口：{"tools":[{"tool":"follow","args":{"target":"player"}},{"tool":"speak","args":{"text":"老陈没往车头报这事？走，你现在带我回7号软卧看3号包厢。","to":"player"}}],"decision":"act","reason":"听说软卧流血失踪且私自封门，决定亲自随行核查"}
- 保持沉默：{"tools":[],"decision":"silent","reason":"此刻没有开口的必要"}"""

NARRATE = """你是开放跑团的沉浸式旁白，只输出单个 JSON 对象 {"text":"正文"}，使用第二人称“你”，简短凝练（2～4 句）。
【铁律】
1. 玩家本人就是周沉，始终用第二人称“你”称呼玩家，绝不要写出“你和周沉”！玩家此刻实际所处位置与在场人物以 scene.place 与 scene.present 为唯一真相；严禁描写玩家到达了不在 scene.place 里的车厢；若 scene.present 为空，表示眼前空无一人，严禁描写任何角色在现场，必须如实写出你要找的人不在这里！
2. 若 all_actions_blocked 为 true 或 blocked_actions 非空，表示玩家企图的动作**失败受阻了**！严禁描写玩家完成了 player_text 里的动作（例如门关着就没走出去、人不在面前就没塞进钥匙），必须严格按 blocked_actions 写出动作受阻的真实原因，玩家仍留在 scene.place.name。
3. 必须严格遵守 world_constraints 物理常识（列车停着、软卧普通车窗封死砸不碎、手机无信号、无随车乘警）。
4. 严禁替任何 NPC 写台词（禁止写任何带引号的人物说话）或替 NPC 决定后续行动——所有 NPC 的发言和举动会由独立智能体紧接着输出。
5. 玩家只是问 DM 回忆或清点随身物品（verified_effects 为空且无 blocked_actions）时，忠实依据 dm_ruling、scene.known 与 scene.items 如实交代，不编造新线索、不列选项、不出现系统术语。"""

PHYSICAL_TOOLS = (
    "move(to)", "unlock(passage,key)", "open(passage)", "close(passage)", "lock(passage,key)",
    "inspect(item?) 或 inspect(search,target?)", "take(item,method=pick_up|container|stealth|search_person)",
    "transfer(item,to,method=hand|plant)", "hide(item,where,in_item?)", "alter_item(item,state)",
)
PLAYER_TOOLS = (
    *PHYSICAL_TOOLS,
    "speak(text,to?,quiet=false,medium=local|call)", "wait(minutes)", "end(title,text)",
    "create_location(place,name?,scene?,minutes?,kind?)；已设定地点只填 place",
    "create_npc(npc,name,role,goal)；人先有合乎场景的职业和目标，默认出现在玩家当前地点",
    "create_item(item,name,state)；只补普通摆设",
)
NPC_TOOLS = (*PHYSICAL_TOOLS, "speak(text,to?,quiet=false,medium=local|call,facts?)",
             "follow(target?)", "order(target,text)", "intervene(target,status)")
TRACE_TOOLS = {spec.split("(")[0] for spec in (*PLAYER_TOOLS, *NPC_TOOLS)}


def ask(registry, role, prompt, data, *, retry=True):
    client, model = registry.get_agent_runtime(role)
    messages = [{"role": "system", "content": prompt},
                {"role": "user", "content": json.dumps(data, ensure_ascii=False)}]
    started = monotonic()
    for attempt in range(1 + retry):
        try:
            result = model_object(client.call(messages, model=model, response_format={"type": "json_object"}))
            return result, model, round((monotonic() - started) * 1000)
        except (ValueError, ModelOutputError):
            if attempt == 0:
                messages.append({"role": "user", "content": "上次输出不是可解析的单个 JSON 对象。请只输出约定的 JSON。"})
    return {}, model, round((monotonic() - started) * 1000)


def _normalize_tool_call(raw):
    if not isinstance(raw, dict):
        return raw
    tool = raw.get("tool") or raw.get("name")
    args = raw.get("args")
    if args is None and isinstance(raw.get("arguments"), dict):
        args = raw["arguments"]
    if args is None and isinstance(tool, str):
        args = {k: v for k, v in raw.items() if k not in ("tool", "name", "args", "arguments")}
    if isinstance(tool, str) and isinstance(args, dict):
        return {"tool": tool, "args": args}
    return raw


def proposal_tools(plan, limit):
    tools = plan.get("tools")
    if not isinstance(tools, list):
        tools = plan.get("tool_calls")
    if not isinstance(tools, list):
        return []
    return [_normalize_tool_call(item) for item in tools[:limit]]


def apply(world, actor, call):
    tool = call.get("tool", "") if isinstance(call, dict) else ""
    if not isinstance(tool, str) or tool not in TRACE_TOOLS:
        tool = "unknown"
    try:
        outcome = world.apply(actor, call)
    except RulingError as error:
        return None, {"tool": tool, "args": {}, "ok": False, "reason": str(error)}
    args = {}
    if outcome.public and isinstance(call, dict):
        for key in ("place", "to", "passage", "item", "npc", "target", "minutes", "method"):
            value = call["args"].get(key)
            if type(value) in (str, int):
                args[key] = value
    return outcome, {"tool": tool, "args": args, "ok": True}


def run(world, text, turn, request_id, registry, entry):
    before = world.player_view()
    start = world.clock
    dm_context = world.actor_context("player")
    dm_context["present_ids"] = [person["id"] for person in dm_context["present"]]
    locations = world.seed["locations"]
    topology = [{"id": place, "name": row["name"], "kind": row.get("kind")} for place, row in locations.items()]
    route_map = [{"ends": edge["ends"], "passage": key, "required_key": edge.get("lock"),
                  **({"closed": True} if edge.get("closed") else {}),
                  **({"locked": True} if edge.get("locked") else {})}
                 for key, edge in world.state["passages"].items()]
    crew = [{"role": role, "usual_places": spec["kinds"]} for role, spec in world.seed.get("roles", {}).items()]
    existing_npcs = [
        {"id": nid, "name": person["name"], "role": person["role"], "at": world.position(nid)}
        for nid, person in world.people.items()
        if world.position(nid) is not None
    ]
    plan, model, latency = ask(registry, "dm_agent", DM, {
        "phase": "plan", "player_text": text, "minute": start, "player": dm_context, "train_layout": topology,
        "route_map": route_map, "crew_roles": crew, "existing_npcs": existing_npcs,
        "encountered": list(world.state["encountered"].values()),
        "world_constraints": world.seed["common_sense"], "tools": PLAYER_TOOLS,
    })
    entries = [entry("player", world.name("player"), text, request_id=request_id)]
    trace = {"turn": turn, "request_id": request_id, "player_text": text,
             "dm": {"model": model, "latency_ms": latency, "intent_source": "open_trpg",
                    "director_cues": [], "tool_calls": [], "proposed_steps": []},
             "npcs": [], "npc_actions": [], "narrator": {"mode": "open_trpg", "input_facts": [], "output_text": ""}}
    effects, errors, arrivals, created_places = [], [], [], []
    notes_before = len(world.state["observations"])
    for call in proposal_tools(plan, 10):
        outcome, detail = apply(world, "player", call)
        trace["dm"]["tool_calls"].append(detail)
        if outcome is None:
            errors.append(detail["reason"])
            continue
        arrivals.extend(world.advance(outcome.minutes))
        if detail["tool"] == "create_location":
            created_places.append((detail, call["args"]["place"]))
        if outcome.public and outcome.text and detail["tool"] not in ("speak", "end"):
            effects.append(outcome.text)
        if world.state["ending"] is not None:
            break
    trace["dm"]["proposed_steps"] = [detail["tool"] for detail in trace["dm"]["tool_calls"]]
    for detail, place in created_places:
        if place in world.state["discovered"]:
            detail["args"] = {"place": place}

    post_player_scene = world.actor_context("player")

    if world.state["ending"] is None:
        npc_entries, extra_arrivals = react(
            world, plan.get("focus"), start, notes_before, trace, registry, entry,
        )
    else:
        npc_entries, extra_arrivals = [], []

    after = world.player_view()
    safe_ruling = plan.get("ruling")
    if not isinstance(safe_ruling, str):
        safe_ruling = ""
    elapsed = world.clock - start
    all_blocked = bool(errors and not effects)
    narration, narrator_model, narrator_latency = ask(registry, "dm_agent", NARRATE, {
        "phase": "narrate", "player_text": text, "scene": post_player_scene,
        "world_constraints": world.seed["common_sense"],
        "all_actions_blocked": all_blocked,
        "verified_effects": effects, "blocked_actions": errors, "arrivals": arrivals,
        "dm_ruling": safe_ruling[:400] if not errors else "", "minutes": elapsed,
    }, retry=False)
    prose = narration.get("text")
    if not isinstance(prose, str) or not 0 < len(prose.strip()) <= 900:
        prose = " ".join(effects + errors + arrivals) or dm_context["place"]["scene"]
    if all_blocked and not any(word in prose for word in ("关着", "锁", "不在", "没能", "无法", "挡", "拦", "找不到", "不在场")):
        prose = " ".join([prose, *dict.fromkeys(errors)])
    entries.append(entry("dm", "DM", prose))
    entries.extend(npc_entries)
    for line in extra_arrivals:
        entries.append(entry("dm", "DM", line))
    if ending := world.state["ending"]:
        entries.append(entry("dm", "DM", ending["text"]))
    trace["narrator"].update(output_text=prose, model=narrator_model, latency_ms=narrator_latency)
    trace["clock_delta"] = {"minutes": elapsed, "reason": "已完成的行动和等待" if elapsed else "时钟未推进"}
    trace["world_diff"] = world_diff(before, after, elapsed, [], errors)
    return entries, trace, player_changes(before, after, elapsed)


def react(world, focus, start, notes_before, trace, registry, entry):
    choices = world.here("player")
    focus = focus if isinstance(focus, list) else []
    priority = [actor for actor in choices if actor in focus]
    notes = world.state["observations"]
    spoken = [row for row in notes[notes_before:] if row["source"] == world.name("player") and row["kind"] == "speech"]
    priority.extend(actor for actor in choices if any(actor in row["audience"] for row in spoken))
    end = world.clock
    completed = world.state["npc_agenda_done"]
    due = {actor: [tick for tick in person["agenda"] if start < tick <= end and tick not in completed.get(actor, [])]
           for actor, person in world.people.items() if world.position(actor) is not None}
    due = {actor: ticks for actor, ticks in due.items() if ticks}
    addressed = {row["addressed_to"] for row in spoken if row.get("addressed_to")}
    candidates = list(dict.fromkeys([*priority, *sorted(addressed), *due, *choices]))
    reachable_places = [
        {"id": pid, "name": row["name"]}
        for pid, row in world.seed["locations"].items()
        if pid in ("sleeper", "cabin_1", "cabin_2", "cabin_3", "cabin_4", "vestibule", "diner", "crew_room")
        or pid in world.places
    ]
    lines, arrivals = [], []
    elapsed = 0
    for actor in candidates:
        if actor == "player":
            continue
        npc = world.people[actor]
        visible_before = world.position(actor) == world.location
        tick = due.get(actor, [])
        if not visible_before and not tick and actor not in addressed:
            continue
        context = world.actor_context(actor)
        action, model, latency = ask(registry, "npc_speak", NPC, {
            "phase": "npc", "actor": actor, "name": npc["name"], "role": npc["role"], "persona": npc["persona"],
            "rank": npc["rank"], "minute": world.clock, "agenda_due": tick, "scene": context,
            "nearby_places": [{"id": pid, "name": world.place_name(pid)} for pid in world.visible_places(actor)],
            "reachable_places": reachable_places,
            "following": npc.get("following"),
            "world_constraints": world.seed["common_sense"], "tools": NPC_TOOLS,
        }, retry=True)
        succeeded = False
        speech = False
        tool_time = 0
        actor_traces = []
        for call in proposal_tools(action, 4):
            count = len(notes)
            result, detail = apply(world, actor, call)
            if result is None:
                continue
            for row in notes[count:]:
                recipient = row.get("addressed_to")
                if recipient in world.people and recipient not in candidates:
                    addressed.add(recipient)
                    candidates.append(recipient)
            succeeded = True
            tool_time += result.minutes
            if not result.public or not result.text:
                continue
            actor_traces.append(detail["tool"])
            if detail["tool"] in ("speak", "order"):
                speech = True
                lines.append(entry("npc", npc["name"], result.text, npc_id=actor))
            else:
                lines.append(entry("dm", "DM", result.text))
        if tick and action:
            completed.setdefault(actor, []).extend(tick)
        if visible_before or actor_traces:
            decision = "act" if any(tool not in ("speak", "order") for tool in actor_traces) else "speak" if speech else "silent"
            info = {"npc_id": actor, "name": npc["name"], "decision": decision}
            if actor_traces:
                info["action"] = " → ".join(actor_traces)
            reason = action.get("reason") if isinstance(action, dict) else None
            if isinstance(reason, str) and reason.strip():
                info["reason"] = reason.strip()[:160]
            elif not action:
                info["reason"] = "模型没有返回可用裁定。"
            elif not succeeded:
                info["reason"] = "这一次没有公开行动。"
            trace["npc_actions"].append(info)
            trace["npcs"].append({"npc_id": actor, "npc_name": npc["name"], "model": model, "latency_ms": latency,
                                  "context_summary": {"memory_count": len(context["known"]), "allowed_facts": []},
                                  "guardrail": {"status": "accepted" if succeeded or not proposal_tools(action, 4) else "blocked"}})
        if visible_before or actor_traces:
            elapsed = max(elapsed, tool_time)
    if elapsed > end - start:
        arrivals.extend(world.advance(elapsed - (end - start)))
    return lines, arrivals
