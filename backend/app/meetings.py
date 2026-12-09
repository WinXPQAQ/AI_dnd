"""Meetings that a player arranges with an available character."""
def arrange(world, proposal):
    who, place, at = (proposal.get(k) for k in ("target","venue","at"))
    offer = world.seed.get("meeting_hours",{}).get(who,{})
    if who not in world.present or place not in offer.get("places",[]):
        return "地点和当事人还没当面说定。","blocked"
    if type(at) is not int or not offer["earliest"]<=at<=offer["latest"] or at-world.clock<offer["travel"]:
        return offer["unavailable"],"blocked"
    for check in offer.get("requires",[]):
        if not world.matches(check["if"]):
            return check["otherwise"],"blocked"
    meetings = world.state.setdefault("meetings",{})
    key = who+"/"+str(at)
    if key in meetings and meetings[key]["place"]==place:
        return "这个时辰和地点已经说定。","already"
    for old in meetings.values():
        if old["who"]==who and at-offer["travel"]<old["until"]+old["travel"] and old["at"]-old["travel"]<at+offer["stay"]+offer["travel"]:
            return world.name(who)+"摇头。两个地方赶不及，得另挑个时辰。","blocked"
    day = "今天" if at//1440==world.clock//1440 else "明天"
    time = f"{at%1440//60:02d}:{at%60:02d}"
    label = world.seed["locations"][place]["name"]
    words = world.name(who)+"应下了。“"+day+" "+time+"，"+label+"见。我能留"+str(offer["stay"])+"分钟。”"+offer.get("scope","")
    meetings[key]={"who":who,"place":place,"at":at,"until":at+offer["stay"],"travel":offer["travel"],
                   "home":offer["home"],"label":"第"+str(at//1440+1)+"天 "+time+" · "+label+" · "+world.name(who)}
    world.state["memories"][who].append({"speaker":"亲历","at":world.clock,"text":words})
    return words,"success"


def positions(world, scheduled):
    for meeting in world.state.get("meetings",{}).values():
        who, at, until, travel = (meeting[k] for k in ("who","at","until","travel"))
        if scheduled.get(who) not in (meeting["home"],meeting["place"]):
            continue
        if at<=world.clock<until:
            scheduled[who]=meeting["place"]
        elif at-travel<=world.clock<at or until<=world.clock<until+travel:
            scheduled[who]="in_transit"
    return scheduled


def encounter(world):
    lines = []
    for meeting in world.state.get("meetings",{}).values():
        who=meeting["who"]
        if (not meeting.get("met") and meeting["at"]<=world.clock<meeting["until"]
                and world.location==meeting["place"] and who in world.present):
            meeting["met"]=True
            line=world.name(who)+"在说定的地方等你，隔着人招了招手。"
            world.state["memories"][who].append({"speaker":"亲历","at":world.clock,"text":"在约好的地方见到来访者。"})
            lines.append(line)
    return "\n".join(lines)


def notes(world):
    return [{"id":key,"text":row["label"],"status":"已碰面" if row.get("met") else "已过约定时段" if world.clock>=row["until"] else "已约好"}
            for key,row in world.state.get("meetings",{}).items()]
