"""Ask another person to inspect a particular physical exhibit."""
import re

from intent import character_labels, direct_trip, via_route


_VERIFY = r"(?:验(?:一下|一验|看|明|完)|辨认|认一认|过目|查验|检验|鉴定|核验|看(?:一眼|一下|看)|(?:看|认).{0,16}(?:是不是|是否|认得))"
_RESTRICTED = re.compile(r"如果|假如|要是|打算|心想|假装|听说|转述|已经|刚才|能不能|能否|可不可以|"
                         r"(?:没(?:有)?|不(?:打算|要|用|想)?|别)(?:再)?(?:把|将|给|交|递|验)|[“「]")


def named_exhibits(world, words):
    choices = []
    for key, exhibit in world.get("exhibits",{}).items():
        item = world["items"].get(exhibit["item"],{})
        terms = [*exhibit["mentions"],*exhibit.get("review_aliases",[]),item.get("name"),*item.get("aliases",[])]
        if any(term and term in words for term in terms):
            choices.append(key)
    return choices


def review_with_disposition(world, words):
    # The identity test and its consequence belong to one physical inspection.
    # The clerk may recognise a mark without being able to identify the original.
    condition = re.search(r"(?:若|如果|只要|待|等)?(?:她|他|对方)?(?:确认|核实|验明|认出|辨认|核验)"
                          r"(?:无误|属实|(?:确实)?是(?:原件|原物|本人失物|[他她](?:的|丢的)(?:那件)?))"
                          r"[后，,\s]*(?:才|就|再|便)?(?:把(?:原件|东西|它))?(?:交还|归还|还)(?:给)?([^。；;，,！？?]+)[。！]?$",words)
    keep = re.search(r"只(?:展示|给[^，,。；;]{1,12}看)|不松手|不离手|不(?:会|要)?交(?:出去|给)|不递出去",words)
    if not condition and not keep:
        return None
    instruction = words[:condition.start()] if condition else words
    if re.search(r"如果|假如|要是|打算|心想|听说|转述|[？?“「]|(?:不|别|不要)(?:请|让|验|辨认|确认)",instruction):
        return None
    labels = character_labels(world)
    reviewer = re.search(r"(?:请|让|麻烦|拿给|递给|交给|展示给|出示给)([^，,。；;！？?]{1,24}?)"
                         r"(?:当面|帮我|替我|亲自)?"+_VERIFY,instruction)
    if not reviewer:
        return None
    trip = re.search(r"(?:^|[，,。；;])(?:我)?(?:先|再)?(?:(?:带|拿|抱|捧|提|背)着[^，,。；;]+?)?"
                     r"(?:赶到|赶往|前往|走到|回到|去|到)([^，,。；;]+)[，,。；;]",instruction[:reviewer.start()])
    destination = None
    if trip:
        places = [key for key,name in world["locations"].items()
                  if trip[1] in [name,*world.get("place_aliases",{}).get(key,[])]]
        destination = places[0] if len(places)==1 else None
    if reviewer[1] not in ("她","他"):
        people = labels.get(reviewer[1],set())
    elif trip:
        # A named shop gives the pronoun a public antecedent even from a distance.
        people = {who for label,ids in labels.items() if label in trip[1] for who in ids}
    else:
        people = {who for label,ids in labels.items() if label in instruction[:reviewer.start()] for who in ids}
        if not people:
            people = {npc["id"] for npc in world["player"]["npcs"]}
    who = next(iter(people)) if len(people)==1 else None
    if condition and condition[1].strip() not in ("她","他","对方") and labels.get(condition[1].strip())!={who}:
        who = None
    exhibits = named_exhibits(world,instruction)
    key = exhibits[0] if len(exhibits)==1 else None
    plan = {"action":"witness","exhibit":key,"target":who,"inspection":"show" if keep else "return_if_confirmed"}
    if trip and not destination:
        plan["unclear_place"] = True
    elif destination and key and world["items"].get(world["exhibits"][key]["item"],{}).get("holder")=="player":
        plan["destination"] = destination
    return plan


def request(world, words):
    conditional = review_with_disposition(world,words)
    if conditional:
        return conditional
    own = re.search(r"(?:自己|亲自)(?:检查|辨认|查看|核对)([^，,。；;]+)",words)
    if own and re.match(r"(?:我)?(?:把|将)手里[的那这]",words) and not _RESTRICTED.search(words[:own.end()]):
        subjects = [key for key,entry in world.get("exhibits",{}).items()
                    if any(mark in own[1] for mark in entry.get("reading",{}).get("marks",[]))
                    and any(label in words[:own.end()] for label in [*entry["mentions"],*entry.get("review_aliases",[])])]
        if len(subjects)==1 and re.fullmatch(r"[，,]?(?:(?:暂|先)?不(?:递|交)给[^，,。；;]+)?[。！]?",words[own.end():]):
            return {"action":"read_exhibit","exhibit":subjects[0],"in_hand":True}
    if not re.search(_VERIFY,words) or _RESTRICTED.search(words):
        return None
    if re.search(r"抄条|拓片|抄本|有人说|原话|谁(?:给|交|递)|(?:留下|收下|收着)(?:用来|来)?(?:打|做|装|制|锻)",words):
        return None
    # Resolve travel before the examination. An interruption can leave the
    # player at the waypoint with the object still in hand.
    first,*following = re.split(r"[，,。]",words,maxsplit=1)
    rest = following[0] if following else ""
    if rest and re.match(r"(?:我)?(?:从|经由|经过|取道|穿过|绕经|先去|去|前往|回|走到)",first):
        origin = world["player"]["location"]["id"]
        labels = [world["locations"][origin],*world.get("place_aliases",{}).get(origin,[])]
        prefix = r"^(?:我)?从(?:"+"|".join(map(re.escape,sorted(labels,key=len,reverse=True)))+r")(?:上楼|下楼|出门|出来)?"
        trip = re.sub(prefix,"",first)
        route = via_route(world,trip)
        dest = direct_trip(trip,world) if not route else None
        follow = request(world,rest) if route or dest else None
        if follow and follow["action"]=="witness":
            steps = route["steps"] if route else [(first,{"action":"move","destination":dest})]
            return {"action":"sequence","steps":[*steps,(rest,follow)]}
        return None
    if re.search(r"带着.{0,16}(?:回到|前往|去找|回)|先拿|先取|先抄",words):
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    # A name in a place or in the player's theory is not the inspector.
    given = re.search(r"(?:交到|递到|放到|送到|递给|交给|还给|拿给|展示给|出示给|(?:(?:把|将)[^，,。；;]{1,20}?)给)("+names+r")(?!的?(?:铺|家|柜台))",words)
    spoken = re.search(r"(?:请|让|麻烦)("+names+r")(?:当面|帮我|替我)?"+_VERIFY,words)
    if not spoken:
        spoken = re.search(r"^("+names+r")[，,：:]\s*(?:麻烦|请)?你(?:当面|帮我|替我)?"+_VERIFY,words)
    candidates = [labels[m[1]] for m in (given,spoken) if m]
    if not candidates or any(len(ids)!=1 or ids!=candidates[0] for ids in candidates):
        return None
    who = next(iter(candidates[0]))
    exhibits = named_exhibits(world,words)
    if len(exhibits)!=1:
        return None
    if not given and re.search(r"请.+(?:作证|登记)|当时|取出|拿起",words):
        return None
    if given and not spoken and not re.search(_VERIFY,words[given.end():]):
        return None
    mode = "show"
    if given and not re.search(r"展示给|出示给|拿给|只给.{1,9}看|不松手|我拿着|我举着",words):
        mode = "pass"
    if given and (re.search(r"(?:验完|认完|看完|验过|辨认后)(?:后|就|再)?(?:留下|收下|收着)",words)
                  or "还给"+given[1] in words):
        mode = "leave"
    if re.search(r"还我|还给我|我收回|还到我手里",words):
        mode = "pass" if given else "show"
    return {"action":"witness","exhibit":exhibits[0],"target":who,"inspection":mode}


def settle(world, proposal, words):
    actual = request(world.dm_view(),words or "")
    if not actual or any(actual.get(k)!=proposal.get(k) for k in ("action","target","exhibit","inspection","destination")):
        return "递验的对象还没说清，东西留在原处。","blocked"
    if actual.get("unclear_place") or actual.get("destination",world.location)!=world.location:
        return "还没到你说的交还地点。","blocked"
    who = actual["target"]
    if not who:
        return "你要请谁当面辨认这件东西？","blocked"
    if not actual.get("exhibit"):
        return "你要拿哪件原物给对方看？","blocked"
    exhibit = world.seed["exhibits"][actual["exhibit"]]
    item = exhibit["item"]
    if world._holder(item)!="player":
        return "你手里没有这件实物，这次没能递过去。","blocked"
    if who not in world.present:
        return world.name(who)+"没在跟前，东西没有递出去。","blocked"
    examiner = exhibit.get("witnesses",{}).get(who)
    if not examiner or not world.matches(examiner.get("if",{})):
        refusal = (examiner or {}).get("otherwise",world.name(who)+"摇头。“这件我认不准，你还是先拿着吧。”")
        return refusal,"blocked"
    witness = {k:v for k,v in actual.items() if k!="inspection"}
    line,outcome = world.examine_together(witness)
    if outcome not in ("success","already") or actual["inspection"]=="show":
        return line,outcome
    if actual["inspection"]=="return_if_confirmed" and not examiner.get("confirmation"):
        return line+"这次只能认到这处特征，原物还在你手里。","unconfirmed"
    if actual["inspection"]=="return_if_confirmed" and outcome=="already":
        # Keep the first testimony intact and record this in-person recheck.
        line = examiner["yes"]
        world.state["memories"][who].append({"at":world.clock,"speaker":"亲历","text":line})
    if actual["inspection"] in ("leave","return_if_confirmed"):
        kept,kept_outcome = world.keep_reviewed_item(item,who)
        return line+kept,kept_outcome
    world._give(item,who)
    world._give(item,"player")
    end = world.name(who)+"验过，把东西递回你手里。"
    world.state["memories"][who].append({"at":world.clock,"speaker":"亲历","text":end})
    return line+end,"success"
