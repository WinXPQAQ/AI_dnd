"""Sign a record of a specific handoff, with the signer's actual basis for saying so."""
import re

from intent import carrying_trip, character_labels, direct_trip


def _attestation(words):
    clauses = [part.strip() for part in re.split(r"[，,。；;]",words) if part.strip()]
    qualifier = re.fullmatch(r"(?:证明|注明|写明|说明)(.+)",clauses[-1]) if len(clauses)>1 else None
    return (clauses[:-1],qualifier[1]) if qualifier else (clauses,"")


def intent(world, words):
    if not re.search(r"签字|签名|签个字",words):
        return None
    if re.search(r"如果|假如|要是|打算|不(?:用|要|想)?请|别请|不用签|别签|不签|没签|[“「]",words):
        return None
    clauses,qualifier = _attestation(words)
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    request = re.fullmatch(r"(?:我)?(?:再)?(?:请|让|麻烦)("+names+r"|她|他|你)(.{0,55}(?:签字|签名|签个字).{0,30})",clauses[-1])
    if not request:
        return None
    report = (re.fullmatch(r"(?:我)?(?:告诉|告知|转告)("+names+r")(.+)",clauses[-2])
              if len(clauses)>1 else None)
    signer = request[1]
    if signer in ("她","他","你"):
        if report:
            signer = report[1]
        elif len(world["player"]["npcs"])==1:
            signer = world["player"]["npcs"][0]["name"]
    people = labels.get(signer,set())
    if len(people)!=1:
        return None
    who = next(iter(people))
    if report and labels[report[1]]!={who}:
        return None
    subject = ((report[2]+"，") if report else "")+request[2]+qualifier
    known = [row["id"] for row in world["player"]["clues"] if row["id"].startswith("receipt:")]
    evidence = []
    for fact in known:
        item = world["items"].get(fact.rsplit("/",1)[-1],{})
        if any(n and n in subject for n in [item.get("name"),*item.get("aliases",[])]):
            evidence.append(fact)
    fact = evidence[0] if len(evidence)==1 else None
    sign = {"action":"sign_handover","target":who,"fact":fact,"_clause_source":words}
    prefix = "，".join(clauses[:-2] if report else clauses[:-1])
    steps = []
    if prefix:
        trip = carrying_trip(world,prefix)
        stop = direct_trip(prefix,world)
        if trip:
            steps.extend(trip["steps"] if trip["action"]=="sequence" else [(prefix,trip)])
        elif stop:
            steps.append((prefix,{"action":"move","destination":stop}))
        else:
            return None
    if report and fact and not _unverifiable(subject):
        steps.append((clauses[-2],{"action":"share","target":who,"fact":fact}))
    steps.append((clauses[-1],sign))
    return {"action":"sequence","steps":steps} if len(steps)>1 else sign


def _unverifiable(words):
    return bool(re.search(r"签空白|空白.{0,4}(?:签上|签了再填)|代签|冒签|(?:替|代).{1,8}签|"
                          r"已(?:经)?(?:到岸|抵达|收到|送到|签收)|确认到货|证明到货|可替.{0,5}作证",words))


def _supports_qualifier(words, item, signer_received):
    """A handoff can establish a transfer, and the recipient's own act of accepting it."""
    if not words:
        return True
    names = "|".join(re.escape(n) for n in [item["name"],*item.get("aliases",[])] if n)
    cargo = "(?:"+names+")"
    if re.fullmatch(r"(?:这次|这笔|此次)?"+cargo+r"(?:的)?(?:当面)?(?:交接|交运|交收)(?:经过|记录|情况)?",words):
        return True
    if not signer_received:
        return False
    accept = r"(?:亲手|亲自|当面)?(?:接走|接过|接下|收下|接手)(?:了)?"
    return bool(re.fullmatch(r"(?:是)?你"+accept+ cargo,words)
                or re.fullmatch(cargo+r"(?:是)?由你"+accept,words))


def sign(world, proposal, words):
    # A model-proposed signature must pass the same authorization as a typed request.
    parsed = intent(world.dm_view(),words)
    bound = parsed["steps"][-1][1] if parsed and parsed["action"]=="sequence" else parsed
    who,fact = proposal.get("target"),proposal.get("fact")
    if not bound or (who,fact)!=(bound["target"],bound["fact"]):
        return "这张纸还没有人落款。","blocked"
    if who not in world.present:
        return world.name(who)+"不在跟前，纸上还没有签名。","blocked"
    policy = world.seed["npcs"][who].get("sign_handover",{})
    if not policy:
        return world.name(who)+"把纸推了回来，没有签名。","blocked"
    if _unverifiable(words):
        return world.name(who)+"没有落笔。“这不是我能在这张纸上作证的事。”","blocked"
    if not fact or not world.knows(who,fact):
        return world.name(who)+"没落笔。“哪一次交接？先把经手的事说清，我不签空纸。”","blocked"
    entry = world.state["facts"][fact]
    hand = entry.get("handover",{})
    cargo = world.state["items"][fact.rsplit("/",1)[-1]]
    if not _supports_qualifier(_attestation(words)[1],cargo,hand.get("recipient")==who):
        return world.name(who)+"没有落笔。“这一笔交接不能替那件事作证。”","blocked"
    source = entry["sources"][who]["source"]
    witnessed = hand.get("recipient")==who or source=="在场见到交接"
    reported_here = parsed["action"]=="sequence" and any(
        step.get("action")=="share" and step.get("fact")==fact and step.get("target")==who
        for _,step in parsed["steps"])
    if not witnessed and source not in ("玩家当面转告","听来访者转告") and not reported_here:
        return world.name(who)+"没有签字。“我听别人提过，你还没当面跟我讲过这一笔。”","blocked"
    mode = "witnessed" if witnessed else "reported"
    speech = policy.get(mode)
    if not speech or (not witnessed and re.search(r"亲眼|亲手|亲自经手",words)):
        return world.name(who)+"摇头。“我没亲眼见那次交接，不能这么签。”","blocked"
    for item in world.state["items"].values():
        if (item.get("signed_fact"),item.get("author"),item.get("basis"))==(fact,who,mode):
            return world.name(who)+"说：“这笔我已经落过款了。”","already"
    paper = next((key for key in world.seed.get("stationery",[]) if world._holder(key)=="player"),None)
    if not paper:
        return "你摊开手，已经没有可供落款的空纸了。","blocked"
    at = hand.get("at",entry["sources"]["player"]["at"])
    clock = f"{at%1440//60:02d}:{at%60:02d}"
    label = "交接见证" if witnessed else "口述记录"
    basis = "亲见" if witnessed else "据来人口述"
    text = f"{basis}，{clock}，{entry['text']}　{world.name(who)}"
    key = "signed_"+paper
    world._give(paper,"used")
    world.state["items"][key] = {"holder":"player","portable":True,"name":world.name(who)+"签名的"+label,
                                "author":who,"written":text,"signed_fact":fact,"basis":mode,"made_from":paper,
                                "signed_at":world.clock,"signed_where":world.location}
    world.state["memories"][who].append({"at":world.clock,"note":key,"speaker":"本人落款","text":text})
    world.testimony_fact("signature:"+key,world.name(who)+"签下了"+label+"。",who,"亲笔落款")
    world.learn("signature:"+key,"player","在场收到了签名")
    return speech+"纸上写着：“"+text+"”","success"
