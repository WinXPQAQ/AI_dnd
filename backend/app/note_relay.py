"""A character can undertake to carry the original sheet until meeting its addressee."""
import re

from intent import character_labels, handover_address


def request(view, words):
    if not re.search(r"捎给|带给|转交|转递|递交",words):
        return None
    handoff = handover_address(view["characters"],words)
    if not handoff or not handoff[2]:
        return None
    carrier, before, _ = handoff
    tail = words[len(before):]
    labels = character_labels(view)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    receive = re.search(r"(?:捎给|带给|转交给?|转递给?|递交给?)("+names+r")",tail)
    if not receive:
        receive = re.search(r"(?:见到|见着|遇到|碰到|碰见)("+names+r")(?:时|以后|之后)?[，, ]*(?:再)?(?:捎给|带给|转交给?|转递给?)(?:他|她)",tail)
    recipient = next(iter(labels[receive[1]])) if receive and len(labels[receive[1]])==1 else None
    if re.search(r"别|不要|不必|不用|暂不|能否|能不能|是否|可以吗|[？?“「]",tail):
        return None
    # Bare 便条 identifies a physical sheet you hold, or the same one just entrusted.
    sheets = [key for key,sheet in view["items"].items() if sheet.get("written") and
              (sheet["name"] in before or ("便条" in before and sheet["name"]=="手写便条"))]
    available = [key for key in sheets if view["items"][key]["holder"]=="player"]
    if len(available)==1:
        sheets = available
    if not sheets and not re.search(r"便条|便笺|字条|抄条|签条|凭据|信",before):
        return None
    return {"action":"entrust_note","item":sheets[0] if len(sheets)==1 else None,
            "target":carrier,"recipient":recipient}


def accept(world, proposal, words):
    declared = request(world.dm_view(),words)
    if not declared or any(proposal.get(k)!=v for k,v in declared.items()):
        return "你还没交待清楚要托谁把哪张纸带给谁。","blocked"
    item,carrier,recipient = (declared[k] for k in ("item","target","recipient"))
    if carrier not in world.present:
        return world.name(carrier)+"不在跟前，这封信没交出去。","blocked"
    if recipient not in world.seed["npcs"] or recipient==carrier:
        return world.name(carrier)+"没接过纸。“要我捎给哪一个人？”","blocked"
    sheet = world.state["items"].get(item,{})
    route = world.state.get("note_routes",{}).get(item)
    if route and route["carrier"]==carrier and route["recipient"]==recipient and sheet.get("holder")!="player":
        return world.name(carrier)+"先前收过这一张了。","already"
    if sheet.get("holder")!="player" or not sheet.get("written"):
        return "你手里得有一张指得清、写好了的纸，才能托人捎带。","blocked"
    if recipient not in world.seed["npcs"][carrier].get("carries_notes_to",[]):
        return world.name(carrier)+"没接这张纸。“我应不下这趟差事。”","blocked"
    world._give(item,carrier)
    route = {"carrier":carrier,"recipient":recipient,"at":world.clock,"place":world.location,
             "accepted_transfer":len(sheet["transfers"]),
             "delivery_fact":f"note_delivery:{item}/{len(sheet['transfers'])}"}
    world.state.setdefault("note_routes",{})[item] = route
    line = world.name(carrier)+"把"+sheet["name"]+"折好收下。“碰到"+world.name(recipient)+"，我就把这张纸递过去。”"
    world.state["memories"][carrier].append({"at":world.clock,"speaker":"亲历","custody":item,"text":line})
    world.state.setdefault("receipts",{})[item] = {"item":item,"at":world.clock,"text":line}
    beats=[line]
    encounter(world,beats)
    return "\n".join(beats),"success"


def pending(world):
    return [(item,route) for item,route in world.state.get("note_routes",{}).items()
            if "delivered_at" not in route and world._holder(item)==route["carrier"]
            and len(world.state["items"][item].get("transfers",[]))==route["accepted_transfer"]]


def encounter(world, beats, *, observable=True):
    routes = pending(world)
    if not routes:
        return
    positions = world.positions()
    for item,route in routes:
        carrier,recipient = route["carrier"],route["recipient"]
        place = positions.get(carrier)
        if place not in world.seed["locations"] or place!=positions.get(recipient):
            continue
        site = world.station(carrier,place)
        if recipient not in world.people_at(place,site):
            site = world.station(recipient,place)
        if carrier not in world.people_at(place,site) or recipient not in world.people_at(place,site):
            continue
        seen = observable and {carrier,recipient}.issubset(world.present)
        world._give(item,recipient,where=(place,site))
        route.update(delivered_at=world.clock,delivered_where=place,delivered_site=site)
        sheet = world.state["items"][item]
        line = world.name(carrier)+"把先前收下的"+sheet["name"]+"递给"+world.name(recipient)+"。"
        for who in (carrier,recipient):
            world.state["memories"][who].append({"at":world.clock,"speaker":"亲历","custody":item,"text":line})
        world.state["memories"][recipient].append({"at":world.clock,"speaker":world.name(carrier)+"转交，亲手展读",
                                                 "note":item,"text":sheet["written"]})
        delivery = route["delivery_fact"]
        world.testimony_fact(delivery,line,carrier,"亲手转交")
        world.learn(delivery,recipient,"亲自收下")
        if seen:
            world.learn(delivery,"player","在场看到转交")
            world.state.setdefault("receipts",{})[item] = {"item":item,"at":world.clock,"text":line}
            beats.append(line)


def before(world, stop, beats, *, observable=True):
    """Between world events the clock alone can change a character's shift or visit."""
    if not pending(world) or stop<=world.clock:
        return
    start = world.clock
    try:
        for minute in range(start,stop):
            world.state["clock"] = minute
            encounter(world,beats,observable=observable)
            if not pending(world):
                break
    finally:
        world.state["clock"] = start


def closing(world):
    lines = []
    carrying = dict(pending(world))
    for item,route in world.state.get("note_routes",{}).items():
        sheet=world.state["items"][item]
        carrier,recipient = route["carrier"],route["recipient"]
        if world.knows("player",route["delivery_fact"]):
            source = world.state["facts"][route["delivery_fact"]]["sources"]["player"]["source"]
            onset = "你亲眼见" if source=="在场看到转交" else "你后来得知"
            lines.append(onset+world.name(recipient)+"收下了托"+world.name(carrier)+"转交的"+sheet["name"]+"。")
        elif item in carrying and carrier in world.present:
            lines.append(world.name(carrier)+"按了按装着"+sheet["name"]+"的衣袋。“还在我这儿。见到"+world.name(recipient)+"就给。”")
        elif world._holder(item)=="player":
            lines.append("先前托带的"+sheet["name"]+"又在你手里了。")
        else:
            lines.append("临分别前，你还没听到"+world.name(recipient)+"收到"+sheet["name"]+"的回话。")
    return lines
