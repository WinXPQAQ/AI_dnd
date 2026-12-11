"""Model-driven arbitration and role-play for an open adventure turn."""
from __future__ import annotations

import json
from time import monotonic

from agents.model_output import model_object
from llm_client import ModelOutputError
from open_world import RulingError
from turn_trace import player_changes, world_diff


DM = """你是开放跑团裁判。玩家可以提出任意行动。按地点距离、实物、门锁、在场人物和现实因果
判成败或代价。用账本工具落实真的动作。已存在的地点和人物用原 id。没有预设选项与故事分支。
不要代 NPC 决定，不要替玩家改写行动、补说服理由或追加动作。人物会在裁定后各自反应。
将玩家实际说的话交给 speak；问 DM、内心独白或只想看一眼不用 speak 或等待。尝试找人时
可以先走到合理地点。只在玩家想等、或动作确实持续一段时间时使用 wait。短谈、思考和环顾是 0 分钟。
持钥匙开门需 unlock、open、move。可通过 create_location 扩展场景但不凭空绕开封锁。
玩家搜查具体部位用 inspect 的 search；全面搜索用“整个房间”。事态真正收束时可以 end。
输出一个 JSON 对象 {"ruling":"给写旁白的简短裁定，勿剧透", "focus":["在场交互对象的id"], "tools":[
{"tool":"工具名", "args":{}}]}。最多 10 步，按执行顺序。不要输出 Markdown。"""

NPC = """你是此 NPC 的角色智能体，只按自己的目标、记忆、时间、在场者和刚刚感知的事作决定。
允许你沉默，不需要回应每一句。也可以主动移动、跟随、给出命令、查验、交出或藏匿物品、
提出交易、说话、撒谎、试探他人。对你的请求与命令按身份、证据和动机自己作出选择。
知道的是自己看到的或听到的，传闻不能当亲历；别编造新证人、道具或关于隐藏事实的“记忆”。
台词用角色声线写，玩家原话若未出现在你听到的对话里就没听见。事实 ID 可随台词传给听众，
只填台词实际披露的已知事实。移动时遵守连接、门锁与空间，必要时可先走过去再进入下一步。
输出一个 JSON 对象 {"decision":"silent|speak|act","reason":"简短的公开行为说明","tools":[
{"tool":"工具名","args":{}}]}。沉默时 tools=[]，最多 4 步。"""

NARRATE = """用简短中文当开放跑团 DM。只输出 {"text":"正文"}，第二人称。根据玩家输入、公开场景及
工具已核实结果写发生的事。可以写感官和自然的受阻原因，已有的门锁、物品与人物状态严格以
账本为准。拒绝的动作保持原状态；分清传闻和观察。NPC 的发言由其智能体单独播报，不替其发言。
列车停着。别编造证据、人物动作、持有变化、结果、地点转移或已过去的时间。
玩家只是想或问时答已有的线索或人物记忆，别让他凭空发现东西。别列选项、写系统术语或复述账本。"""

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


def proposal_tools(plan, limit):
    tools = plan.get("tools")
    return tools[:limit] if isinstance(tools, list) else []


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
    locations = world.seed["locations"]
    topology = [{"id": place, "name": row["name"], "kind": row.get("kind")} for place, row in locations.items()]
    route_map = [{"ends": edge["ends"], "passage": key, "required_key": edge.get("lock")}
                 for key, edge in world.state["passages"].items()]
    crew = [{"role": role, "usual_places": spec["kinds"]} for role, spec in world.seed.get("roles", {}).items()]
    plan, model, latency = ask(registry, "dm_agent", DM, {
        "phase": "plan", "player_text": text, "minute": start, "player": dm_context, "train_layout": topology,
        "route_map": route_map, "crew_roles": crew, "encountered": list(world.state["encountered"].values()),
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
    narration, narrator_model, narrator_latency = ask(registry, "dm_agent", NARRATE, {
        "phase": "narrate", "player_text": text, "scene": world.actor_context("player"),
        "verified_effects": effects, "blocked_actions": errors, "arrivals": arrivals,
        "dm_ruling": safe_ruling[:400] if not errors else "", "minutes": elapsed,
    }, retry=False)
    prose = narration.get("text")
    if not isinstance(prose, str) or not 0 < len(prose.strip()) <= 900:
        prose = " ".join(effects + errors + arrivals) or dm_context["place"]["scene"]
    if errors and not any(error in prose for error in errors):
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
            "nearby_places": world.visible_places(actor), "following": npc.get("following"),
            "world_constraints": world.seed["common_sense"], "tools": NPC_TOOLS,
        }, retry=False)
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
            if not action:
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
