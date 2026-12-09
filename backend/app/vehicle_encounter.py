"""A stopped vehicle gives access to its operator, not possession of its cargo."""
import re

from intent import addressed_actor, declares_rule, enforce_scope


_STOP = re.compile(r"(?:拦|截|叫|喊)(?:下|住|停)|(?:请|让|等)[^，,。；;]{0,10}(?:停一下|停车|停一停|停稳|停下|停了)|示意.{0,6}停|^停车")
_TAKE = ("取出","取回","取走","拿走","拿回","夺下","夺回","抢下","卸下","扣下","带走","抱走","收回")
_LOOK = ("翻看","查看","检查","揭开","掀开","扯开","验看","看清","看一眼","看看")
_OPEN = ("揭开","掀开","扯开","撩开","打开","翻开","撬开")


def _requests_cargo(world,words,vehicle):
    inspect = world.get("rules",{}).get(vehicle.get("inspect_rule"),{}).get("examine",{})
    names = list(inspect.get("item_names",[]))
    if inspect.get("take_rule"):
        for exhibit in world.get("exhibits",{}).values():
            if exhibit.get("take_rule")==inspect["take_rule"]:
                names.extend(exhibit["mentions"])
    if not names:
        names = vehicle["cargo_terms"]
    for part in re.split(r"[，,。；;！？?]",words):
        if re.search(r"问|能否|能不能|收条|假如|如果|已经|刚才|听说|转述|谁|想知道|打算|别|不|没有|[“「]|(?:他|她|车夫)(?:说|声称)",part):
            continue
        if declares_rule(part,[_TAKE,names]):
            return True
    return False


def sequence(world,words):
    """Open the named container, then take its described contents, in that order."""
    parts = [part for part in re.split(r"[，,。；;]",words) if part]
    if len(parts)<3 or re.search(r"假如|如果|听说|打算|[“「]",words):
        return None
    for key,vehicle in world.get("vehicles",{}).items():
        rule = vehicle.get("inspect_rule")
        opening = world.get("rules",{}).get(rule,{}).get("examine",{})
        if not opening.get("take_rule"):
            continue
        for i,part in enumerate(parts[1:-1],1):
            if not declares_rule(part,[opening["verbs"],opening["objects"]]):
                continue
            before = "，".join(parts[:i])
            after = "，".join(parts[i+1:])
            first = intent(world,before)
            if (first and first.get("vehicle")==key and first["mode"]=="stop"
                    and _requests_cargo(world,after,vehicle)):
                return {"action":"sequence","steps":[(before,first),(part,{"action":"story_rule","rule":rule}),
                        (after,{"action":"story_rule","rule":opening["take_rule"]})]}
    return None


def intent(world,words):
    for key,vehicle in world.get("vehicles",{}).items():
        if not any(term in words for term in vehicle["mentions"]):
            continue
        # Following a trail, asking an accomplice to do the job, or negotiating
        # a real shipment all have their own adjudication paths.
        stop = _STOP.search(words)
        who = vehicle["operator"]
        person = world.get("characters",{}).get(who,{})
        names = [person.get("name"),*person.get("aliases",[])]
        addressed = any(n and re.search(r"(?:问|请问|向|对)"+re.escape(n),words) for n in names)
        addressee = addressed_actor(world,words)
        if addressee and addressee!=who:
            continue
        vocative = any(n and re.match(re.escape(n)+r"[，,：:]",words) for n in names)
        ride = vehicle.get("ride_reply") and (addressed or vocative) and re.search(
            r"(?:能不能|能否|可以|可不可以|愿不愿意)(?:让我)?(?:搭(?:个|你的|这趟|这班)?(?:顺风)?[车船]|捎我|载我)",words)
        source = any(term in words for term in vehicle.get("source_terms",[]))
        employer = any(term in words for term in vehicle.get("employer_terms",[]))
        if not (stop or ride or addressed and (source or employer)):
            continue
        if stop and re.search(r"(?:请|托|让)[^，,。；;]{1,8}(?:帮我|替我)(?:拦|截|叫)",words):
            continue
        if re.search(r"不(?:拦|截|叫|让车停)|别(?:拦|截|叫)|假如|如果|打算|只是想象",words):
            return {"action":"vehicle_stop","vehicle":key,"mode":"consider"}
        if _requests_cargo(world,words,vehicle):
            continue
        mode = "stop"
        if ride:
            mode = "ride"
        elif source or employer:
            mode = "source" if source else "employer"
        elif declares_rule(words,[_OPEN,vehicle["cargo_terms"]]):
            mode = "inspect"
        elif declares_rule(words,[_LOOK,[*vehicle["cargo_terms"],"车上","车里","车斗"]]):
            mode = "look"
        elif re.search(r"问|打听|谈|说|谁|听听",words):
            mode = "ask"
        plan = {"action":"vehicle_stop","vehicle":key,"target":who,"mode":mode}
        return enforce_scope(plan,world,words) if "locations" in world else plan
    return None


def guard(world,plan,words):
    vehicles = world.seed.get("vehicles",{})
    if not any(term in words for v in vehicles.values() for term in v["mentions"]):
        if plan.get("action")=="vehicle_stop":
            return {"action":"vehicle_stop","mode":"consider","vehicle":plan.get("vehicle")}
        return None
    grounded = intent(world.dm_view(),words)
    if not grounded:
        if plan.get("action")=="vehicle_stop":
            return {"action":"vehicle_stop","mode":"consider","vehicle":plan.get("vehicle")}
        return None
    if grounded["mode"]=="inspect" and plan.get("action")=="story_rule":
        rule = vehicles[grounded["vehicle"]].get("inspect_rule")
        approach = world.seed.get("rules",{}).get(rule,{}).get("examine",{}).get("approach",{}).get("rule")
        if plan.get("rule") in (rule,approach):
            return None
    return grounded


def settle(world,plan,words):
    vehicle = world.seed.get("vehicles",{}).get(plan.get("vehicle"))
    if not vehicle:
        return "眼前没有你要找的那辆车。","blocked"
    if plan.get("mode")=="consider":
        return "你还没有上前拦车。","quiet"
    who = vehicle["operator"]
    if world.location!=vehicle["place"] or world.positions().get(who)!=world.location:
        return vehicle["absent"],"missed"
    site = vehicle.get("site")
    arrival = ""
    if site and world.state.get("site")!=site:
        arrival = world.reach_landmark(site) or ""
    if who not in world.present:
        return vehicle["absent"],"missed"
    line = vehicle["stop"]
    mode = plan.get("mode")
    if mode=="look":
        opened = vehicle.get("inspect_rule") in world.state.get("completed_rules",[])
        line += vehicle.get("opened_view" if opened else "outside_view","")
    if mode=="inspect" and vehicle.get("inspect_rule"):
        seen,outcome = world.enact(vehicle["inspect_rule"],words=words)
        return arrival+line+seen,outcome
    reply = vehicle.get(mode) if mode in ("employer","source") else None
    if mode=="ride":
        line += vehicle["ride_reply"]
    elif reply:
        line += reply["text"]
        if reply.get("claim"):
            key = reply["claim"]
            world.learn(key,"player","听"+world.name(who)+"自述，未经核实")
            world.state["facts"][key]["truth"] = "自述，待核实"
    elif mode=="ask":
        line += world.topical_reply(who,words) or vehicle.get("ask","")
    offered = vehicle.get("receipt_offer")
    if offered and any(term in words for term in offered["mentions"]):
        line += offered["text"]
    world.state["memories"][who].append({"at":world.clock,"speaker":"亲历","text":line})
    return arrival+line,"success"
