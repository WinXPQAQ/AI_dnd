"""At a receiving desk, separate the carrier's copy from the desk's register."""
import re

from intent import addressed_actor, character_labels, clock_wait, desk_items, inspect_receipts


def copy_times(world, words):
    desk = world.get("receipt_desk")
    if not desk or world["player"]["location"]["id"]!=desk["place"]:
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    copying = re.fullmatch(r"(?:我)?(?:在(?:便笺|便条|纸)上)?(?:给("+names+r"))?(?:抄下|誊写|记下)"
                          r"(?:(两|二|这两|全部|所有|各)(?:张|笔|件)?|已经核过的)(?:签收|到件|收件)(?:的)?(?:时间|时辰)[。！]?", words)
    if not copying:
        return None
    who = labels.get(copying[1],set())
    if copying[1] and len(who)!=1:
        return None
    return {"action":"copy_checked_times","for_reader":next(iter(who),None),
            "count":2 if copying[2] in ("两","二","这两") else None}


def write_checked(world, proposal, words):
    request = copy_times(world.dm_view(),words)
    if not request or any(proposal.get(k)!=v for k,v in request.items()):
        return "纸还空着。","blocked"
    checked = world.state["follow_through"]["checked"]
    facts = dict.fromkeys(key.rsplit("/",1)[0] for key in checked)
    if not facts:
        return "你还没有核过签收时辰，没法照抄。","blocked"
    if request["count"] and len(facts)>request["count"]:
        return "你核过的收件记录超过两笔。要抄哪两笔？","blocked"
    sources = [next(key for key in checked if key.rsplit("/",1)[0]==fact) for fact in facts]
    lines = []
    for fact,source in zip(facts,sources):
        receipt = world.state.get("arrival_receipts",{}).get(fact)
        signatory = source.rsplit("/",1)[1]
        if receipt:
            h,m = divmod(receipt["at"]%1440,60)
            basis = "我当面核对交班簿" if signatory=="register" else "我听"+world.name(signatory)+"当面核实"
            lines.append(f"{h:02d}:{m:02d}，{world.state['facts'][fact]['text']}（{basis}）")
        else:
            # Entries from older registers can predate the arrival-receipt ledger.
            lines.append(checked[source].removeprefix("你"))
    if request["count"] and len(facts)<request["count"]:
        lines.append("另一笔尚待核对。")
    recipient = request["for_reader"]
    content = (world.name(recipient)+"，" if recipient else "")+" ".join(lines)
    return world.write_personal_note(content,copied_receipts=sources,intended_reader=recipient)


def thanked_people(world, words):
    thanks = re.fullmatch(r"(?:跟|向)(.+?)(?:说声谢谢|道谢|致谢)",words)
    if not thanks:
        return []
    labels = character_labels(world)
    people = [labels.get(name,set()) for name in re.split(r"和|与|、",thanks[1])]
    return [next(iter(ids)) for ids in people] if all(len(ids)==1 for ids in people) else []


def parting_plan(world, parts):
    first = copy_times(world,parts[0])
    if not first:
        return None
    if len(parts)==1:
        return first
    steps = [(parts[0],first)]
    for index,clause in enumerate(parts[1:],1):
        thanked = thanked_people(world,clause)
        if thanked:
            steps.append((clause,{"action":"thank","people":thanked}))
            continue
        closing = re.fullmatch(r"(?:收好|合上)(.+)",clause)
        if closing and closing[1] in world["receipt_desk"]["subjects"] and index+1<len(parts):
            continue
        wait = clock_wait(world,clause.removesuffix("交班"))
        if not wait or index!=len(parts)-1:
            return None
        steps.append((clause,wait))
    return {"action":"sequence","steps":steps}


def accompanied_offer(world, words):
    desk = world.get("receipt_desk")
    if not desk:
        return None
    names = character_labels(world)
    people = "|".join(map(re.escape,sorted(names,key=len,reverse=True)))
    trip = re.fullmatch(r"(?:再|然后|接着)?(?:和|跟|同)("+people+r")(?:一道|一起)(?:把|将)(.+?)(?:交给|递给)(.+?)[。！]?",words)
    if not trip or trip[3] not in desk.get("recipients",[]) or len(names[trip[1]])!=1:
        return None
    items = [key for key in desk["items"] if key in world["items"] and
             trip[2] in [world["items"][key]["name"],*world["items"][key].get("aliases",[])]]
    if len(items)==1:
        return {"action":"offer_at_desk","target":next(iter(names[trip[1]])),"item":items[0]}


def unload_request(world, words):
    desk = world.get("receipt_desk")
    if not desk or world["player"]["location"]["id"]!=desk["place"]:
        return None
    if re.search(r"如果|假如|打算|等到|不搬|不抬|别搬|[“「？?]",words):
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    offer = re.match(r"(?:我)?(?:和|跟|同)("+names+r")(?:一道|一起)?(?:把|将)([^，,。；;]+?)(?:抬进|搬进|卸到|送进)([^，,。；;]+)",words)
    if not offer or len(labels[offer[1]])!=1 or not any(title in words for title in desk.get("recipients",[])):
        return None
    items = [key for key in desk["items"] if key in world["items"] and
             offer[2] in [world["items"][key]["name"],*world["items"][key].get("aliases",[])]]
    if len(items)!=1 or not all(s in words for s in ("清点","签收")):
        return None
    return {"action":"offer_at_desk","target":next(iter(labels[offer[1]])),"item":items[0],"ask_copy":True}


def counter_request(world, words):
    desk = world.get("receipt_desk")
    if not desk or world["player"]["location"]["id"]!=desk["place"]:
        return None
    if re.search(r"如果|假如|要是|打算|过会|明天|先别|不要|不必|不想|别再|[“「？?]",words):
        return None
    items = desk_items(world,words)
    if len(items)!=1:
        return None
    clerk = any(name in words for name in desk.get("recipients",[]))
    who = addressed_actor(world,words)
    check = re.search(r"核对|核验|查验|清点|验收|对一对",words)
    tender = re.search(r"交给|交到|交进|提交|递交|递给|递进|请.{1,12}(?:签收|收下)",words)
    take = re.search(r"取出|取回|拿出|拿回|拿上来|搬出|卸下",words)
    container = next((k for k,c in world.get("cargo_holds",{}).items() if take and c.get("receiving_place")==desk["place"]
                      and any(t in words for t in c["terms"])),None)
    if not (clerk and (check or tender) or container):
        return None
    return {"action":"offer_at_desk","item":items[0],"target":who,
            "counter":bool(clerk and (check or tender)), "container":container}


def offer(world, words):
    return accompanied_offer(world,words) or unload_request(world,words) or counter_request(world,words)


def resolve_offer(world, proposal):
    desk = world.seed["scenario"]["follow_through"]["receipt_desk"]
    item, who = proposal["item"], proposal.get("target")
    stock = world.state["items"][item]
    container = proposal.get("container")
    lines = []
    if container:
        hold = world.seed["cargo_holds"][container]
        if hold.get("access") and not world.matches(hold["access"]):
            lines.append("你没能打开"+hold["name"]+"。")
        elif stock["holder"]==container:
            lines.append(stock["name"]+"还在"+hold["name"]+"里。")
        else:
            lines.append(hold["name"]+"里没有"+stock["name"]+"。")
    if who or proposal.get("counter"):
        line, outcome = world.inspect_receipts({"item":item,"target":who})
        lines.append(line)
        if who and outcome!="success" and proposal.get("counter"):
            line,outcome = world.inspect_receipts({"item":item})
            lines.append(line)
        if outcome=="success":
            lines.append("这是原先那笔签收。")
            if proposal.get("ask_copy"):
                lines.append(desk.get("filed_copies",{}).get(item,desk.get("filed_slip","")))
            return "".join(lines),"already"
        if outcome=="unconfirmed" and stock["holder"]=="player":
            lines.append(stock["name"]+"还在你手里。")
        return "".join(lines),outcome
    lines.append("收件时辰可以到跟前查簿。")
    return "".join(lines),"success"


def sequence(world, words):
    if not world.get("receipt_desk"):
        return None
    inquiries = re.split(r"[；;。]\s*(?=(?:我)?(?:同时|另外|再|接着)?(?:向|找|请|问|麻烦))|[，,]\s*(?=(?:同时|另外|再|接着)(?:向|找|请|问|麻烦))",words)
    if len(inquiries)>1:
        steps = []
        for phrase in inquiries:
            request = offer(world,phrase) or inspect_receipts(world,phrase)
            if not request or (steps and not request.get("target")):
                break
            steps.append((phrase,{**request,"_separate_question":bool(steps)}))
        if len(steps)==len(inquiries):
            return {"action":"sequence","steps":steps}
    unload = unload_request(world,words)
    if unload:
        return unload
    parts = [s.strip() for s in re.split(r"[，,。；;]",words) if s.strip()]
    if not parts:
        return None
    copied = parting_plan(world,parts)
    if copied:
        return copied
    if len(parts) not in (2,3):
        return counter_request(world,words)
    first = inspect_receipts(world,parts[0])
    last = inspect_receipts(world,parts[-1])
    if not first or not first.get("target") or not last or last.get("target"):
        return counter_request(world,words)
    steps = [(parts[0],first)]
    if len(parts)==3:
        middle = accompanied_offer(world,parts[1])
        if not middle:
            return None
        steps.append((parts[1],middle))
    elif first.get("item") and not last.get("item") and "对照" in parts[-1] and not re.search(r"都|所有|逐项|两件",parts[-1]):
        last = {**last,"item":first["item"],"_clause_source":parts[0]+"，"+parts[-1]}
    steps.append((parts[-1],last))
    return {"action":"sequence","steps":steps}
