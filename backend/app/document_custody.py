"""Custody of the actual sheet a player wrote, copied or received."""
import re

from intent import character_labels, enforce_scope, handover_address


def _named_sheet(world, words, keeper=None):
    sheets = [key for key,note in world["items"].items()
              if note.get("written") and note["name"] in words]
    if not sheets and re.search(r"(?:把|将|取回|要回|领回|讨回|还我|还给我)(?:这张|那张)?抄条(?:当面|亲手)?[。！\s]*$",words):
        # A bare noun refers to a copy the player carries or previously deposited.
        # An unrelated copy somewhere else in the world cannot resolve that reference.
        sheets = [key for key,note in world["items"].items() if note.get("copied_from")
                  and (note["holder"]=="player" or
                       (note.get("deposit") and (keeper is None or note["deposit"]["keeper"]==keeper)))]
    return sheets[0] if len(sheets)==1 else None


def resolve(world, words):
    offer = handover_address(world["characters"],words)
    if offer and offer[2]:
        who,before,_ = offer
        item = _named_sheet(world,before,who)
        if not item:
            return None
        if re.search(r"仅供|过目|给.{1,8}看一眼|看完还我",words):
            return None
        deposit = re.search(r"保管|收好|代存|暂存|收着|留存",words)
        plan = {"action":"deposit_note" if deposit else "deliver_note","item":item,"target":who}
        if deposit:
            labels = character_labels(world)
            names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
            compare = re.search(r"(?:找|跟|同)("+names+r")(?:当面)?(?:核对|对照|对账)",words)
            if compare and len(labels[compare[1]])==1:
                plan["requested_peer"] = next(iter(labels[compare[1]]))
        return enforce_scope(plan,world,before)
    if re.search(r"如果|假如|要是|明天|打算|别|不|问.{0,6}能否|[？?“「]",words):
        return None
    if not re.search(r"取回|要回|领回|讨回|还给我|还我",words):
        return None
    item = _named_sheet(world,words)
    if not item:
        return None
    deposit = world["items"][item].get("deposit")
    if not deposit:
        return None
    names = character_labels(world)
    named = set().union(*(ids for name,ids in names.items() if name in words))
    if named and deposit["keeper"] not in named:
        return None
    return {"action":"recover_note","item":item,"target":deposit["keeper"]}


def change_holder(world, proposal, words):
    actual = resolve(world.dm_view(),words)
    if not actual or any(actual.get(k)!=proposal.get(k) for k in ("action","item","target","requested_peer")):
        return "纸还在原处。","blocked"
    item,who = actual["item"],actual["target"]
    sheet = world.state["items"][item]
    name = sheet["name"]
    keeper = world.name(who)
    if who not in world.present:
        return keeper+"不在这里，这张"+name+"没有换手。","blocked"
    deposit = sheet.get("deposit")
    if actual["action"]=="recover_note":
        if not deposit or sheet["holder"]!=who or deposit["keeper"]!=who:
            return keeper+"手边没有替你收着的"+name+"。","blocked"
        world._give(item,"player")
        line = keeper+"把先前收着的"+name+"还给你。"
    else:
        if sheet["holder"]==who and deposit and deposit["keeper"]==who:
            return keeper+"还收着刚才那张"+name+"。","already"
        if sheet["holder"]!="player":
            return name+"不在你手里，这次没有交出去。","blocked"
        world._give(item,who)
        sheet["deposit"] = {"keeper":who,"at":world.clock,"place":world.location}
        line = keeper+"接过"+name+"，将纸折好收下。"
        peer = actual.get("requested_peer")
        if peer:
            sheet["deposit"]["requested_peer"] = peer
            if peer not in world.present:
                line += world.name(peer)+"不在跟前，"+keeper+"记下了你要核对的事。"
            else:
                line += keeper+"记下了你要同"+world.name(peer)+"核对的事。"
    world.state["memories"][who].append({"at":world.clock,"speaker":"亲历","custody":item,"text":line})
    world.state.setdefault("receipts",{})[item] = {"item":item,"at":world.clock,"text":line}
    return line,"success"
