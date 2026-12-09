"""A player may leave a written receipt for an actual pickup before travelling."""
import re

from evidence_journey import public_workplace
from intent import character_labels


def recall(world,words):
    if (not re.search(r"取物收据|取物收条|我(?:刚才|之前)?(?:留|开|写)给.{0,8}(?:收条|收据)",words)
            or not re.search(r"写.{0,3}什么|怎么写|念.{0,4}(?:听|遍)|复述",words)):
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    target = re.match(r"(?:我)?(?:再)?(?:向|问|请|找)?("+names+r")",words)
    if not target or len(labels[target[1]])!=1:
        return None
    return {"action":"recall_note","target":next(iter(labels[target[1]])),"note_type":"pickup"}


def sequence(world,words):
    parts = [p.strip() for p in re.split(r"[，,。；;]",words) if p.strip()]
    if len(parts) not in (2,3) or re.search(r"假如|如果|要是|假装|听说|打算|已经|[？?“「]",words):
        return None
    take = re.fullmatch(r"(?:我)?(?:先|亲手)?(?:取出|提起|拿起|拿出|取走)(.+)",parts[0])
    if not take:
        return None
    choices = [(key,e) for key,e in world.get("exhibits",{}).items() if e.get("take_rule")
               and any(t in take[1] for t in [*e["mentions"],*e.get("review_aliases",[]),
                                               world["items"].get(e["item"],{}).get("name") or e["label"]])]
    if len(choices)!=1:
        return None
    key,exhibit = choices[0]
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    receipt = re.fullmatch(r"(?:我)?(?:用(?:空白)?(?:便笺|抄录纸|纸))?(?:给|向)("+names+r")"
                           r"(?:留|写|开)(?:下|一)?(?:张|份)?(?:收据|收条|取物凭据)",parts[1])
    steps = [(parts[0],{"action":"story_rule","rule":exhibit["take_rule"]})]
    if receipt:
        if len(labels[receipt[1]])!=1:
            return None
        steps.append((parts[1],{"action":"issue_pickup_receipt","exhibit":key,
                                "target":next(iter(labels[receipt[1]])),"_clause_source":"，".join(parts[:2])}))
    last = 2 if receipt else 1
    if len(parts)>last:
        visit = re.fullmatch(r"(?:我)?(?:亲自|自己|再)?(?:带|拿|抱)(?:着它?|它)?(?:回去|过去|回到|前往|回|到|去)"
                             r"(.*?)(?:找|让|请)("+names+r")(?:当面)?(?:辨认|指认|验看|核验|认领)",parts[last])
        if not visit or len(labels[visit[2]])!=1:
            return None
        dest = public_workplace(world,visit[2],visit[1])
        if not dest:
            return None
        steps.append((parts[last],{"action":"witness","target":next(iter(labels[visit[2]])),
                                   "exhibit":key,"destination":dest}))
    return {"action":"sequence","steps":steps}


def issue(world,proposal,words):
    parsed = sequence(world.dm_view(),words)
    allowed = next((p for _,p in parsed["steps"] if p["action"]=="issue_pickup_receipt"),None) if parsed else None
    if not allowed or any(allowed[k]!=proposal.get(k) for k in ("exhibit","target")):
        return "这张纸还没有落字。","blocked"
    exhibit = world.seed["exhibits"][allowed["exhibit"]]
    item,who = exhibit["item"],allowed["target"]
    moves = world.state["items"][item].get("transfers",[])
    source = exhibit.get("handoff",{}).get("from")
    if (not moves or world._holder(item)!="player" or moves[-1]["to"]!="player"
            or source and moves[-1]["from"]!=source):
        return "你没办过这笔取物，不能写这张收据。","blocked"
    if who not in world.present:
        return world.name(who)+"没在跟前，收据没有交出去。","blocked"
    move = moves[-1]
    # Old transfers need not contain a place. Never backfill it from today's scene.
    record = {"item":item,"ordinal":len(moves),"at":move["at"],"from":move["from"],
              "to":"player","place":move.get("place"),"site":move.get("site")}
    previous = next((n for n in world.state["items"].values() if n.get("pickup")==record
                     and n.get("receipt_to")==who),None)
    if previous:
        return "这笔取物已经给"+world.name(who)+"留过收据。","already"
    label = next(row["name"] for row in world.inventory_view() if row["id"]==item)
    time = move["at"]%1440
    place = world.seed["locations"].get(record["place"],{}).get("name","")
    site = world.seed.get("landmarks",{}).get(record["site"],{}).get("name","")
    where = "在"+(site or place) if site or place else ""
    statement = f"{time//60:02d}:{time%60:02d}，我{where}取走{label}。　{world.name('player')}"
    paper = next((k for k in world.seed.get("stationery",[]) if world._holder(k)=="player"),None)
    if not paper:
        return "你手里没有空纸，没能留下取物收据。","blocked"
    world.write_personal_note(statement,name="取物收据",made_from=paper,pickup=record,receipt_to=who)
    note_key = "note_"+paper
    world.written_action({"action":"deliver_note","item":note_key,"target":who},words)
    return world.name(who)+"接过取物收据，收好这张纸。上面写着：“"+statement+"”","success"
