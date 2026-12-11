"""Keep quoted plans, observation and actual commitments distinct in every story."""
import re


_MOVE = re.compile(r"(?:折返|返回|去|走到|走进|走向|走回|赶往|前往|赶到|回到|回|来到|进入|进|抵达|绕到|下到|到|往)(?:那座|那个)?$")
_LOOK = re.compile(r"看看?|观察|检查|查看|核对|看清|辨认|查验|打量|摸清")
_COMMIT = re.compile(r"夺|扣下|截下|拿走|拿回|取走|带走|取出|收下|没收|拦下|交给|交还|装(?:上|船)|搬上|捆上|卸下|盖章|照抄|抄下|放进")
_NEGATION = re.compile(r"(?:不|别|不用|不要|不想|不必|不打算|不急着|能否|能不能)$")
_SIGHT = re.compile(r"见过|看见|看到|见到|目睹|撞见|听见|听到|看没看见|见没见过|听没听到")
_DIRECTIONS = re.compile(r"怎么(?:去|走|到|过|回)|往哪(?:里|边|儿)|哪条(?:路|道)|从哪(?:里|儿|边)|多(?:久|长时间)|能不能走|路.{0,4}通不通")
_EVIDENCE_SOURCE = r"[^，,。！？!?；;\n]{0,36}?(?:拿|取|找|捡|拾|撕|摘|搜|发现|看到|看见|见到|拍|抄)(?:下|出|到|过|见|走|回|来|起来)?的"
_PROJECT_OBJECT = r"扔|丢|掷|投|抛|塞|伸|洒|照"


def asks_for_recollection(words):
    """A past sight or sound needs a witness even when no date was specified."""
    for clause in re.split(r"[，,。；;！？?：:]",words):
        if re.search(r"听说|听人说|听谁说|有没有人说|打算|等会|待会|明天|明晚|下次|陪我看|想不想|喜不喜欢",clause):
            continue
        if re.search(r"我(?:那时|当时|昨晚|昨天|曾经|亲眼|亲耳|也|没(?:有)?)*(?:看见|看到|见过|听见|听到)",clause):
            continue
        if not (_SIGHT.search(clause) or "所见" in clause):
            continue
        past = re.search(r"见过|亲眼|亲耳|昨|那[天晚夜时]|当时|刚才|此前|之前|曾经|过没有|[见到]了|了吗|可曾|(?:有没有|是否|你|您)(?:亲眼|亲耳)?(?:看到|看见|听见|听到|见到|见过|撞见|目睹)|看没看|见没见|听没听",clause)
        if past and re.search(r"是否|有没有|可曾|谁|什么|哪个|哪位|哪辆|哪边|看没看|听没听|见没见|没有|吗|么",clause):
            return True
    return False


def declares_rule(words, groups, *, questions=()):
    """Find an affirmative instruction, without treating discussion as execution."""
    if questions and re.search(r"(?:在)?心里(?:想|问|说)|心想|暗想|默想", words):
        return False
    if questions and not re.search(r"如果|假如|要是|别问|不问|不想问|不必问|没(?:有)?问|听说|[“「]", words):
        question = re.sub(r"[，,\s]", "", words.strip().rstrip("？?。"))
        if any(question.endswith(phrase) for phrase in questions):
            return True
    for match in re.finditer(r"([^。！？!?；;]+)([。！？!?；;]?)",words):
        sentence,punctuation = match.groups()
        if punctuation in ("？","?") or re.search(r"(?:吗|行不行|好不好|可否)\s*$",sentence) or re.search(
                r"如果|假如|要是|会不会|能否|能不能|可不可以|要不要|想问|想知道|怎么|该不该|打算",
                sentence):
            continue
        if not all(any(term in sentence for term in group) for group in groups):
            continue
        clauses = re.split(r"[，,：:]",sentence)
        if any(any(action in clause for action in groups[0]) and (re.search(
                r"千万别|别|昨天|上回|已经|不(?:要|准|许|让|必|用|能|想|愿|在|拆|包|改|换|封)|没有让",clause)
                or any(re.search(r"(?:不|没(?:有)?)" + re.escape(action), clause) for action in groups[0]))
               for clause in clauses):
            continue
        return True
    return False


_RITUAL_LEAD = re.compile(
    r"(?:我(?:把|将|按|向|对|冲|朝|握|凑)[^。！？!?：:“「『]{1,48}?[，,]?)?"
    r"(?:我)?(?:低声|大声|轻声|缓缓|慢慢|当面|开口)?"
    r"(?P<verb>说(?:道|出)?|念(?:出|道)?|叫(?:出|道|她)?|喊(?:出|道|她)?|唤(?:道|她)?|读(?:出|道)?)"
    r"(?:(?:那句)?(?:旧誓|誓句|誓词)|(?:守钟人|黛薇)的名字)?"
    r"\s*(?:(?P<delimiter>[：:，,])\s*|(?=[“「『‘\"]))"
)
_RITUAL_QUOTE = re.compile(r'“([^”]+)”|「([^」]+)」|『([^』]+)』|‘([^’]+)’|"([^"]+)"')


def ritual_utterance(words, speech):
    """Use the spoken text verbatim when it performs the authored ritual."""
    spoken = words.strip()
    lead = _RITUAL_LEAD.match(spoken)
    if lead:
        last_clause = re.split(r"[，,]", spoken[:lead.start("verb")])[-1]
        if re.search(r"(?:别|不(?:再)?|没(?:有)?|并未|心里|心中|暗自|默)(?:低声|大声|轻声|开口)?\s*$", last_clause):
            return None
        spoken = spoken[lead.end():].strip()
    if quote := _RITUAL_QUOTE.match(spoken):
        spoken = next(value for value in quote.groups() if value is not None).strip()
    bare = re.sub(r"[\s，,。！!、；;：:]", "", spoken)
    if bare.replace("请", "") in speech.get("phrases", ()):
        return spoken
    address = speech.get("address")
    if address and (bare == address or re.match(re.escape(address) + r"\s*[，,。！!：:、]", spoken)):
        return spoken
    return None


def matches_rule_intent(words, declaration):
    if speech := declaration.get("speech"):
        words = words.strip()
        # Quoting a record or planning a ritual is different from speaking it here.
        if re.match(r"(?:我)?(?:如果|假如|要是|先别|别|不|打算|想|准备|等会|待会|刚才|之前)", words):
            return False
        if ritual_utterance(words, speech):
            return True
        if (lead := _RITUAL_LEAD.match(words)) and (
            lead["delimiter"] not in ("，", ",") or _RITUAL_QUOTE.match(words[lead.end():])
        ):
            return False
    if words.strip().rstrip("。！!") in declaration.get("phrases", ()):
        return True
    return declares_rule(words, declaration["terms"], questions=declaration.get("questions", ()))


def declared_destination(text, locations):
    # A reported journey is inside the question. Only the approach to its
    # speaker can authorize travel; later explicit actions are separate steps.
    speech = re.search(r"询问|打听|问|(?:你|您|有没有)(?:昨天|昨晚|以前|是否|有没有)?(?:看见|看到|见过|听见|听到)",text)
    if speech and (asks_for_recollection(text[speech.start():]) or _DIRECTIONS.search(text[speech.start():])):
        text = text[:speech.start()]
    places = {label: key for key, label in locations.items()}
    if not places:
        return None
    names = "|".join(map(re.escape, sorted(places, key=len, reverse=True)))
    for place in re.finditer(names, text):
        prefix = text[:place.start()]
        motion = _MOVE.search(prefix) or re.search(r"(?:去|回|到|赶往)[^，。；]{1,12}(?:边|侧|旁|面)的$",prefix)
        if motion:
            suffix = text[place.end():]
            if re.match(r"(?:东|南|西|北|旁|对面|里面|外面).{0,3}的|(?:的)?(?:门口|门外|门前|窗外)|(?:吗|么|行不行|好不好)[。！？!?]*$", suffix):
                continue
            clause = re.split(r"[，,。！？；;]",prefix[:motion.start()])[-1]
            if (motion[0] in ("进", "到", "往", "回")
                    and (re.search(rf"(?:{_PROJECT_OBJECT})$", clause)
                         or re.match(rf"(?:里|内)?(?:{_PROJECT_OBJECT})", suffix))):
                continue
            if (_NEGATION.search(clause) or re.search(
                    r"如果|要是|假如|能否|能不能|可不可以|打算|考虑|有没有人|谁(?:刚|偷偷)?$|问.{0,16}|(?:让|托|叫|请).{1,14}$", clause)):
                continue
            return places[place[0]]
    return None


def _travel_context(world, text):
    """Keep a completed act's named source out of present-tense travel."""
    labels = dict(world["locations"])
    for key, aliases in world.get("place_aliases", {}).items():
        for alias in aliases:
            labels[key + "|" + alias] = alias
    sources = set()
    if not labels or not re.search(_EVIDENCE_SOURCE, text):
        return text, labels, sources
    names = "|".join(map(re.escape, sorted(labels.values(), key=len, reverse=True)))
    sources_by_name = {name: key.split("|", 1)[0] for key, name in labels.items()}

    def mark_source(match):
        sources.add(sources_by_name[match[1]])
        return " "

    text = re.sub(r"(?:从|在|自)\s*(" + names + r")(?=" + _EVIDENCE_SOURCE + ")", mark_source, text)
    return text, labels, sources


def _mentions_crossing(edge, words, labels):
    # A named place requires a travel instruction. A passage can also declare
    # a specific way of crossing (for example, 走过旧石堤).
    return any(term not in labels.values() and term in words for term in edge.get("mentions", ()))


def observing(text):
    if not _LOOK.search(text):
        return False
    return not any(not _NEGATION.search(text[:verb.start()]) for verb in _COMMIT.finditer(text))


def follow_trace(world, words):
    if not re.search(r"顺(?:着|路)|循(?:着|迹)|沿(?:着|路)|追去|追着|追到|跟着",words):
        return None
    if re.search(r"如果|假如|要是|准备|别去|不追|能否|要不要|不知道|问|撬|掀|开箱|拦|截|抢|扣|夺|收回|取回|拿回|拿走|带走|取钢|擒|绑|[？?“「]",words):
        return None
    if re.search(r"(?:请|让|托|叫).{0,8}(?:带我|领我|追过去)",words):
        return None
    for clue in world.get("traces",[]):
        if not any(term in words for term in clue["cues"]):
            continue
        local = enforce_scope({"action":"inspect","fact":clue["observation"],"follow":True},world,words)
        if local.get("destination")==clue["location"] or world["player"]["location"]["id"]==clue["location"]:
            return local
    return None


def convoy_invitation(world, words):
    """Ask a named driver to travel with a load. The destination belongs to the request."""
    labels = character_labels(world)
    if not labels:
        return None
    names = "|".join(map(re.escape, sorted(labels, key=len, reverse=True)))
    request = re.match(r"^(?:我)?(?:邀请|请)("+names+r")(?:一起|一道|帮我)?(?:连箱|整车|连车带货|驾车|赶车|拉车|把(?:货箱|货物|整车货))"
                       r"(?:拉|运|送|赶|带)?(?:去|到|回)([^，,。；;！？?]+)", words.strip())
    if not request or len(labels[request[1]]) != 1:
        return None
    if not re.search(r"(?:我(?:们)?|我们俩|我和[^，,。；;]{1,8})(?:一起|也|会)?(?:跟车|随车|同行)|和我(?:一起)?跟车", words[request.end():]):
        return None
    for place, name in world["locations"].items():
        if any(alias in request[2] for alias in [name, *world.get("place_aliases", {}).get(place, [])]):
            return {"action":"invite", "target":next(iter(labels[request[1]])), "trip":place, "with_load":True}
    return None


def invitation_intent(plan, world, words):
    if not re.search(r"(?:陪我|跟我.{0,4}(?:去|一起)|和我.{0,4}(?:一起|去)|请.{0,8}(?:同行|一道|一块|一起)|(?:请|能否|能不能).{0,8}(?:带我|领我))",words):
        return None
    if re.search(r"不(?:要|用|让|想|愿|必)|别跟|假如|如果|心想",words):
        return None
    characters = world["characters"]
    target = plan.get("target")
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    # In “问甲能不能陪我去找乙”, 乙 is the person to visit, not the invitee.
    addressee = re.search(r"("+names+r")[，,：:“「\s]*(?:你|您|能不能|愿不愿意|能否|可否|可不可以|可以|要不要|愿意|肯不肯|能|肯|请|先)*(?:陪我|跟我|同我|和我|带我|领我|同行|一道|一块|一起)",words)
    if addressee:
        candidates = labels[addressee[1]]
        if len(candidates)!=1:
            return None
        target = next(iter(candidates))
    if target not in characters:
        return None
    movement = re.search(r"(?:陪我|跟我|同我|和我|带我|领我|一道|一起|一块)[^，,。；;！？?]{0,5}?"
                         r"(?:去|到|回|走|赶往|进)|同行|带路",words)
    if not movement:
        return None
    journey = re.split(r"[，,。；;！？?]",words[movement.start():],maxsplit=1)[0]
    for key,rule in world.get("rules",{}).items():
        if rule.get("guide") and rule.get("speaker")==target and any(x in journey for x in rule["guide"]):
            return {"action":"story_rule","rule":key}
    routes = world.get("companions",{}).get(target,{})
    for dest,route in routes.items():
        if any(alias in journey for alias in route["mentions"]):
            return {"action":"invite","target":target,"trip":dest}
    for dest,label in sorted(world["locations"].items(),key=lambda pair:-len(pair[1])):
        if label in journey or any(x in journey for x in world.get("place_aliases",{}).get(dest,[])):
            return {"action":"invite","target":target,"trip":dest}
    return {"action":"invite","target":target,"trip":None}


def character_labels(world):
    labels = {}
    for who, person in world["characters"].items():
        for label in [person["name"], person["name"].split("·")[0], *person.get("aliases",[])]:
            labels.setdefault(label,set()).add(who)
    return labels


def travel_inquiry(world, words):
    """Bind an addressed question about someone's journey or directions."""
    after = re.fullmatch(r"(.+?[？?。；;])\s*(?:听完(?:答复)?[，,]?\s*)?(?:然后|随后|接着|再)?(我(?:自己|先)?(?:去|到|回|走到|前往|返回).+)",words)
    if after:
        destination = direct_trip(after[2],world)
        inquiry = travel_inquiry(world,after[1])
        if destination and inquiry:
            return {"action":"sequence","steps":[(after[1],inquiry),(after[2],{"action":"move","destination":destination})]}
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    solicitation = re.search(r"(?:询问|请问|问问|问)\s*("+names+r")|向("+names+r")(?:打听|询问)",words)
    if solicitation:
        prefix = words[:solicitation.start()]
        addressee = solicitation[1] or solicitation[2]
        question = words[solicitation.end():]
    else:
        call = re.match(r"("+names+r")[，,：:]\s*(.+)",words)
        if not call:
            return None
        prefix, addressee, question = "", call[1], call[2]
    question = question.strip(" ，,：:“”「」")
    if not question or len(labels[addressee])!=1:
        return None
    # Refuse to consume another independent action in the same input.
    if re.search(r"[。！？?；;]\s*[”」]?\s*\S|[，,]\s*(?:然后|随后|接着|再去|我(?:便|就|自己|转身)?(?:去|走|到|拿|查|取|把|交|等))",question):
        return None
    locations = [label for place,name in world["locations"].items()
                 for label in [name,*world.get("place_aliases",{}).get(place,[])]]
    if not (any(label in question for label in locations) or re.search(r"去|往|路|步行|走|经过",question)):
        return None
    recollection = asks_for_recollection(question)
    if not (recollection or _DIRECTIONS.search(question)):
        return None
    prefix = re.sub(r"(?:[，,。；;]\s*)?(?:然后|随后|接着|再)?(?:我)?(?:当面|单独|低声|悄悄|私下|先)?$","",prefix).strip()
    approach = direct_trip(prefix,world) if prefix else None
    if prefix and not approach:
        return None
    target = next(iter(labels[addressee]))
    plan = {"action":"ask", "target":target, "utterance":question.strip("？?。！!")}
    if approach:
        plan["destination"] = approach
    if not recollection:
        # The rulebook may distinguish a person's route knowledge from a
        # receipt or destination mentioned in the same sentence.
        route = route_question(world,words)
        if route and route["target"]==target:
            plan["fact"] = route["fact"]
        else:
            plan["inquiry"] = "directions"
    return plan


def addressed_question(world, words):
    """Use the person named immediately at the question, or the person at one's side."""
    if re.search(r"如果|假如|心想|不问|别问|我(?:想|打算)问|我问.{1,12}(?:能不能帮|可以帮|愿不愿意|愿意替)",words):
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    pronoun = re.match(r"(?:我)?(?:蹲|坐|站|走|靠)到?在?("+names+r")(?:身边|旁边|跟前|面前|旁)[，,]\s*(?:单独|私下|悄悄|低声)?问(?:她|他)(.+)",words)
    if not pronoun:
        return None
    targets = labels[pronoun[1]]
    if len(targets)!=1:
        return None
    return {"action":"ask","target":next(iter(targets)),"utterance":pronoun[2].strip("，,：:。！？?")}


def question_to_focus(words, who):
    speech = re.match(r"(?:(?:我)?(?:私下|单独|悄悄|低声)?问)(?:他|她)([^。！？]+)",words)
    if speech and not re.search(r"帮我|替我|愿不愿意",speech[1]):
        return {"action":"ask","target":who,"utterance":speech[1].strip("，,：: ")}
    return None


def separate_addressed_question(world, words):
    """A new sentence can address a second person after a completed physical act."""
    parts = re.split(r"[。；;]\s*(?=我(?:蹲|坐|站|走|靠))",words,maxsplit=1)
    if len(parts)!=2 or re.search(r"[“「『]|如果|要是|打算|心想|据说",parts[0]):
        return None
    question = addressed_question(world,parts[1])
    if question:
        return parts[0],(parts[1],question)


def requests_named_performer(words, declaration, people):
    """Bind an immediate request to the person asked to carry it out."""
    if re.search(r"要是|假如|如果|回头|下次|过会儿|明天|到时候|先别|不要|不必|不想|[？?“「]", words):
        return False
    labels = character_labels({"characters":people})
    request = re.match(r"(?:我)?(?:现在|再|当场)?(?:请|让|叫|麻烦)(.+)", words)
    if not request:
        direct = re.match(r"^([^，,：:]+)[，,：:]\s*(.+)", words)
        if not direct or labels.get(direct[1]) != {declaration["request_to"]}:
            return False
        verbs = "|".join(map(re.escape, declaration["terms"][0]))
        return bool(re.match(rf"(?:(?:请你|麻烦(?:你)?|劳驾|帮我|你来|你先)\s*)?(?:把[^，,。]{{1,18}})?(?:{verbs})", direct[2]))
    if re.search(r"问|转告|告诉|提起|谈谈|说说|讲讲|回忆|记得|提醒",request[1]):
        return False
    name = next((label for label in sorted(labels,key=len,reverse=True)
                 if request[1].startswith(label)),None)
    if name:
        return labels[name] == {declaration["request_to"]}
    return (re.match(r"(?:他们|她们|他俩|她俩|她|他)",request[1]) is not None
            and any(role in request[1] for role in declaration.get("role_cues",[])))


def requested_demonstration(world, words):
    for key,rule in world.get("rules",{}).items():
        declaration = rule.get("declaration",{})
        if (declaration.get("request_to") and declares_rule(words,declaration["terms"])
                and requests_named_performer(words,declaration,world["characters"])):
            return {"action":"story_rule","rule":key,"target":declaration["request_to"]}
    return None


def addressed_actor(world, words):
    """Carry forward only the explicitly named actor in the preceding clause."""
    direct = addressed_question(world,words)
    if direct:
        return direct["target"]
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    named = {who for match in re.finditer(r"(?:去找|找|问|告诉|请|向)("+names+r")",words)
             for who in labels[match[1]]}
    return next(iter(named)) if len(named)==1 else None


def lending_clause(words):
    return re.search(r"(?:^|[，,。；]\s*)(?:我)?(?:再|接着|然后|随后|就|先)?(?:把|拿出|摘下|递上)?([^，。？；！？]{1,22}?)借给",words)


def addressed_lending(world, words, *, recipient=None):
    match = lending_clause(words)
    if not match or re.search(r"告诉|想|打算|准备|答应|听说|问|不是|没",match[1]):
        return None
    if re.search(r"如果|假如|要是|心想|不借|不把|别借|能不能|可不可以|能否|行不行|好不好|答应.{0,3}以后|[？?“「]",words):
        return None
    labels = character_labels(world)
    spoken = words[match.end():]
    label = next((name for name in sorted(labels,key=len,reverse=True) if spoken.startswith(name)),None)
    if match.start() and words[:match.start()].strip() not in labels:
        return None
    if label:
        if len(labels[label])!=1:
            return None
        who = next(iter(labels[label]))
    elif recipient and re.match(r"(?:他|她|他们|她们)(?:[，。！？、\s]|$|用|拿|当|试|先|一会)",spoken):
        who = recipient
    else:
        return None
    items = [key for key, stock in world.get("loans",{}).items() if any(term in match[1] for term in stock["aliases"])]
    if len(items)!=1:
        return None
    item = items[0]
    trial = trial_intent({"target":who},world,words)
    return {"action":"lend","target":who,"item":item,
            **({"trial":trial["rule"]} if trial and world["rules"][trial["rule"]].get("transfer",{}).get(item)==who else {})}


def loan_with_trial(world, words):
    """Keep an offered loan and its immediate demonstration in one physical action."""
    parts = re.split(r"[，,；;。]\s*(?=(?:我)?问)",words,maxsplit=1)
    if len(parts)!=2:
        return None
    declaration, question = parts
    loan = addressed_lending(world,declaration)
    if not loan:
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape, sorted(labels,key=len,reverse=True)))
    request = re.match(r"(?:我)?问("+names+r"|他|她|他们|她们)(?:要不要|能不能|愿不愿意|可不可以|能否|可否)"
                       r"(?:就|先|现在|当场|马上|立刻)*(?P<trial>试试|试一试|试一下|试一次|试一遍|试用)",question)
    if not request or (request[1] in labels and labels[request[1]]!={loan["target"]}):
        return None
    # An independent next instruction or question still needs its own turn step.
    if re.search(r"[。；;！？?]\s*\S|然后|接着|随后|再(?:去|问|查|拿|把)|(?:谁|何时|为什么|哪里)",question):
        return None
    trial = trial_intent(loan,world,declaration+"，"+question[request.start("trial"):])
    if trial and world["rules"][trial["rule"]].get("transfer",{}).get(loan["item"])==loan["target"]:
        # Only the first clause authorizes transfer. The question describes its use.
        return {"action":"sequence","steps":[(declaration,{**loan,"trial":trial["rule"]})]}
    return None


def assist_person(world, words):
    if re.search(r"如果|假如|要是|能不能|能否|不扶|别扶|我想|准备|[？?“「]",words):
        return None
    for key,rule in world.get("rules",{}).items():
        assistance = rule.get("assist")
        if not assistance:
            continue
        person = world["characters"][assistance["person"]]
        names = [person["name"],*person.get("aliases",[])]
        choices = "|".join(map(re.escape,sorted(names,key=len,reverse=True)))
        verbs = "|".join(map(re.escape,assistance.get("verbs",["扶","搀","领"])))
        match = re.match(r"(?:我)?(?:先)?(?:"+verbs+r")("+choices+r")([^，。！？；]*)",words)
        if match and any(term in match[2] for term in assistance["toward"]):
            return {"action":"story_rule","rule":key,"target":assistance["person"]}
    return None


def addressed_reclaim(world, words):
    if re.search(r"如果|假如|要是|打算|不取|不想|不拿|不要|别|能否|能不能|[“「]",words):
        return None
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    claim = re.match(r"(?:我)?(?:向|跟|找|从)("+names+r")(?:那儿|手里)?(?:要回|取回|讨回)([^，。！？；]+)[。！]?$",words)
    if not claim or len(labels[claim[1]])!=1:
        return None
    items = [item for item, stock in world.get("loans",{}).items() if any(n in claim[2] for n in stock["aliases"])]
    if len(items)!=1:
        return None
    return {"action":"reclaim","target":next(iter(labels[claim[1]])),"item":items[0]}


def trial_intent(plan, world, words):
    # A request to *try* a named material includes its purpose. Merely asking
    # what might work, remembering an experiment, or declining it changes nothing.
    if (re.search(r"要是|如果|假如|心想|想象|不借|不给|别用|不要|不打算|昨天|上回|会不会|可行吗",words)
            or not re.search(r"借给|交给|递给|拿来|摘下|拿出|用|把|当作",words)):
        return None
    for key,rule in world.get("rules",{}).items():
        trial = rule.get("trial")
        if not trial or not all(any(w in words for w in trial[field]) for field in ("material","purpose")):
            continue
        if plan.get("target") not in (None,trial["speaker"]):
            continue
        # "能不能试" requests permission; handing something over to test it commits.
        if re.search(r"(?:我能|能否|能不能|可不可以|可以).{0,10}(?:借|用|拿|把|交)",words):
            continue
        dest = declared_destination(words,world["locations"])
        return {"action":"story_rule","rule":key, **({"destination":dest} if dest else {})}
    return None


def attach_for_trial(world, words):
    if not re.match(r"(?:我)?(?:想|先)?把",words) or re.search(r"借给|交给|递给|送给|如果|要是|怎么|能不能|吗|[？?]",words):
        return None
    plan = trial_intent({},world,words)
    if plan:
        trial = world["rules"][plan["rule"]]["trial"]
        if any(term in words for term in trial.get("attachment",[])):
            return plan
    return None


def handover_address(characters, words):
    """Return the named recipient, preceding words and whether the player commits."""
    labels = character_labels({"characters":characters})
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    spoken = re.split(r"[：“「]",words,maxsplit=1)[0]
    give = re.search(r"(交给|递给|送给|(?<![借还寄留带拿写念读])给)("+names+r")",spoken)
    if not give or len(labels[give[2]])!=1:
        return None
    before = spoken[:give.start()]
    instruction = re.split(r"[。；;！!?？]",before)[-1]
    if give[1]=="给" and not re.search(r"(?:把|将)[^。；！？]*$",instruction):
        return None
    denied = re.search(r"如果|假如|要是|打算|准备|想象|心想|能否|能不能|可不可以|可否|是否|建议|"
                       r"告诉|转告|已经|刚才|(?:不|没)(?:想|用|要|再)?(?:把|将|给|交|递|送)|别|[问说喊叫请让托]",instruction)
    tail = re.split(r"[，,。；;]",spoken[give.end():],maxsplit=1)[0]
    committed = not (denied or re.search(r"(?:不|没|别)(?:再|要)?$",before)
                     or re.search(r"吗|行不行|好不好|[？?]",tail))
    return next(iter(labels[give[2]])),before,committed


def addressed_handover(world, words):
    """Bind the item and the person at the handoff verb before consulting a model."""
    offer = handover_address(world["characters"],words)
    if not offer or not offer[2]:
        return None
    who,before,_ = offer
    instruction = re.split(r"[。；;！!?？]",before)[-1]
    hand_rules = [(key,rule,rule["handover"]) for key,rule in world.get("rules",{}).items()
                  if rule.get("handover",{}).get("to")==who]
    candidates = []
    for key,rule,hand in hand_rules:
        item_ids = rule.get("accept_items",[]) if hand["item"]=="@item" else [hand["item"]]
        for item in item_ids:
            stock = world["items"].get(item, {})
            # The story can name an unmade item or add aliases after a save was created.
            original = next((source["produce"][item] for source in world["rules"].values()
                             if item in source.get("produce", {})), {})
            names = (stock.get("name") or original.get("name"), *stock.get("aliases", ()), *original.get("aliases", ()))
            if not any(name and name in instruction for name in names):
                continue
            if hand.get("purpose") and not any(term in words for term in hand["purpose"]):
                continue
            declaration = rule.get("declaration")
            if declaration and not declares_rule(words,declaration["terms"]):
                continue
            if hand["item"]=="@item":
                if re.search(r"只(?:给|让)|给.{1,8}看(?:一眼|看)|暂存|先保管|先别送|晚点再送",words):
                    continue
                previous = fulfill_offered_commission(world,words)
                if previous and previous["action"]=="sequence":
                    return previous
                candidates.append({"action":"story_rule","rule":key,"item":item,"target":who})
            else:
                candidates.append({"action":"story_rule","rule":key})
    if len(candidates)==1:
        return enforce_scope(candidates[0],world,before)
    return None


def handover_then_request(world, words):
    """Run a distinct request only after the first handoff has actually succeeded."""
    parts = re.split(r"[，,。；;]\s*(?=(?:再|接着|然后)?(?:让|请|托|叫)(?:他|她))",words,maxsplit=1)
    if len(parts)!=2:
        return None
    transfer = addressed_handover(world,parts[0])
    if not transfer or transfer["action"]!="story_rule":
        return None
    rule = world["rules"][transfer["rule"]]
    if any(term in parts[1] for term in rule.get("commission",{}).get("method",[])):
        return None
    return {"action":"sequence","steps":[(parts[0],transfer),(parts[1],None)]}


def perform_inspected_work(world, words):
    parts = re.split(r"[，,。；]", words, maxsplit=1)
    work = re.split(r"[“「]", words, maxsplit=1)[0]
    for rule_id, rule in world.get("rules", {}).items():
        inspection = rule.get("inspection")
        if not inspection or not rule.get("objects"):
            continue
        if (declares_rule(work, [inspection["perform"], rule["objects"]])
                and not re.search(r"(?:想|准备|先不|等会儿再|明天再).{0,5}(?:扶|修|安|打|抬)", work)):
            return enforce_scope({"action":"story_rule", "rule":rule_id}, world, words)
        observe = inspection.get("observe")
        if observe and declares_rule(parts[0],[observe]):
            observation = parts[0]
            view = enforce_scope({"action":"story_rule", "rule":inspection["rule"]}, world, observation)
            if len(parts)==1 or not parts[1].strip():
                return view
            question = question_to_focus(parts[1].strip(),rule["speaker"]) if rule.get("speaker") else None
            return {"action":"sequence","steps":[(observation,view),(parts[1],question)]}
    return None


def approach_container(world, words):
    """Resolve an explicit approach and the player's next action on the container."""
    if re.search(r"如果|假如|要是|不打算|不想|不要|不能|不取|别|能否|能不能|请|托|让|假装|[？?“「]",words):
        return None
    clauses = re.split(r"[，,。；;]",words.strip("。；; "))
    if len(clauses)<2:
        return None
    approach = "，".join(clauses[:-1])
    last = clauses[-1]
    for key, rule in world.get("rules",{}).items():
        examine = rule.get("examine",{})
        method = examine.get("approach")
        if not method or not all(any(term in approach for term in group) for group in method["terms"]):
            continue
        peek = any(term in last for term in examine["objects"]) and any(term in last for term in examine["verbs"])
        take = (examine.get("take_rule") and any(term in last for term in examine["item_names"])
                and re.search(r"取回|拿回|取走|拿走|取出|拿出",last))
        if not (peek or take) or re.search(r"不|别|暂缓",last):
            continue
        steps = [(approach,{"action":"story_rule","rule":method["rule"],
                            "destination":declared_destination(approach,world["locations"])}),
                 (last,{"action":"story_rule","rule":key})]
        if take:
            steps.append((last,{"action":"story_rule","rule":examine["take_rule"]}))
        return {"action":"sequence","steps":steps}
    return None


def inspect_contents(world, words):
    parts = [part.strip() for part in re.split(r"[，,。；;]",words) if part.strip()]
    if not parts or re.search(r"如果|假如|假装|不打算|别开|不打开|不要|不能|有没有|是否|问|让|请|托|[？?“]",parts[0]):
        return None
    for key,rule in world.get("rules",{}).items():
        check = rule.get("examine")
        if not check or not any(x in parts[0] for x in check["objects"]) or not any(x in parts[0] for x in check["verbs"]):
            continue
        if any(x in parts[0] for x in ("去","赶到","走到","回到","想","打算","不","别")):
            continue
        steps = [(parts[0],{"action":"story_rule","rule":key})]
        for part in parts[1:]:
            if re.fullmatch(r"(?:想)?(?:看清|看看|看一下).{0,8}(?:是什么|些什么|有什么|的东西)",part):
                continue
            if check.get("take_rule") and re.match(r"(?:我)?(?:取出|拿出|取回|拿回|拿走)",part) and any(x in part for x in check["item_names"]):
                steps.append((part,{"action":"story_rule","rule":check["take_rule"]}))
            else:
                steps.append((part,None))
        return steps[0][1] if len(steps)==1 else {"action":"sequence","steps":steps}
    return None


_RUBBINGS = ("拓下","拓印","拓一份","拓在")
_TRANSCRIPTION = ("抄在","抄到","抄下","抄好","照抄","抄录","誊在","誊写",*_RUBBINGS)


def declares_transcription(words):
    # A reference to an existing copy is not an instruction to use another sheet.
    action = re.sub(r"(?:刚刚?|早已|先前)抄好|抄好[的了]", "", words)
    return declares_rule(action,[_TRANSCRIPTION])


def take_recorded_exhibit(world, clause):
    """A physical exhibit can have a specific way of removing it from its source."""
    if not re.match(r"(?:我)?(?:再|接着|随后|然后|亲手)?(?:取出|拿出|提起|拿起|取回|拿回|抱起)",clause):
        return None
    if re.search(r"抄条|抄本|拓片|抄件|如果|假如|要是|吗|[？?]",clause):
        return None
    bindings = {(exhibit["take_rule"],exhibit["item"]) for exhibit in world.get("exhibits",{}).values()
                if exhibit.get("take_rule") and any(name in clause for name in exhibit["mentions"])}
    if len(bindings)!=1:
        return None
    rule_id,item = bindings.pop()
    stock = world.get("items",{}).get(item,{})
    here = world["player"]["location"]["id"]
    # A label remains attached after a portable item has moved away from its original shelf.
    if world.get("scenario") and stock.get("portable") and stock.get("holder") in (here,"player"):
        rule = world["rules"][rule_id]
        if any("at" in row["if"] and row["if"]["at"]!=here for row in rule.get("requires",[])):
            return {"action":"take","item":item}
    return {"action":"story_rule","rule":rule_id}


def object_record(world, words):
    """Copy what is on the original, then parse the follow-up at the new state."""
    if re.search(r"如果|要是|假如|不抄|不要|别抄|不拿|不取|能否|要不要|[“「]",words):
        return None
    parts = [part.strip() for part in re.split(r"[，,。；;]",words) if part.strip()]
    labels = character_labels(world)
    lead = None
    while parts and re.match(r"^(?:我)?(?:先)?(?:不指控|不怀疑|不先下结论)",parts[0]):
        nearby = {who for name,npcs in labels.items() if name in parts[0] for who in npcs}
        if len(nearby)==1:
            lead = next(iter(nearby))
        parts.pop(0)
    if not lead and len(world["player"]["npcs"])==1:
        lead = world["player"]["npcs"][0]["id"]
    for index,part in enumerate(parts):
        copies = [key for key,exhibit in world.get("exhibits",{}).items()
                  if any(alias in part for alias in exhibit.get("inscription",{}).get("mentions",[]))]
        if len(copies)!=1 or not declares_transcription(part):
            continue
        if re.search(r"请.{0,6}(?:抄|拓)|让.{0,6}(?:抄|拓)|过会儿|准备",part):
            continue
        key = copies[0]
        method = "rub" if any(term in part for term in _RUBBINGS) else "ink"
        first = [(part,{"action":"transcribe","exhibit":key,"method":method})]
        if index:
            exhibit = world["exhibits"][key]
            if index!=1 or not exhibit.get("take_rule") or not any(alias in parts[0] for alias in exhibit["mentions"]):
                continue
            if not declares_rule(parts[0],[("取出","拿出","取回","拿回")]):
                continue
            first.insert(0,(parts[0],{"action":"story_rule","rule":exhibit["take_rule"]}))
        tail = parts[index+1:]
        # Keeping the original at the source is part of making the copy.
        # It never authorizes handing over the newly made copy.
        if tail and re.fullmatch(r"(?:我)?(?:把)?(?:原件|原签|原簿)(?:仍|就|先)?(?:不带走|留在原(?:地|处)|留给[^，。！？]{1,10})[。]?", tail[0]):
            document = world["exhibits"][key]["inscription"].get("document")
            if not document or world["items"][document]["holder"] != "player":
                first[-1][1]["keep_original"] = True
                tail = tail[1:]
        inquiry = "，".join(tail)
        choices = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
        named = re.match(r"(?:我)?(?:再|接着)?问("+choices+r")(.+)",inquiry)
        if named and len(labels[named[1]])==1:
            question = {"action":"ask","target":next(iter(labels[named[1]])),"utterance":named[2].strip("，：。！？ ")}
        else:
            question = question_to_focus(inquiry,lead) if lead and tail else None
        if question:
            # Answer the whole addressed inquiry, including related questions.
            separate = not re.search(r"抄条|拓片|刚抄|刚拓|纸上|这张纸|这份抄本", "，".join(tail))
            first.append(("，".join(tail),{**question,"_separate_question":separate}))
        else:
            while tail:
                part = tail.pop(0)
                take = take_recorded_exhibit(world,part)
                if take and tail and re.fullmatch(r"(?:紧紧)?(?:抱在怀里|拿在手里|提在手上|捧在手里)",tail[0]):
                    part += "，"+tail.pop(0)
                first.append((part,take or invitation_intent({},world,part)))
        return first[0][1] if len(first)==1 else {"action":"sequence","steps":first}
    return None


def request_at_counter(world, words):
    for key,rule in world.get("rules",{}).items():
        counter = rule.get("counter")
        if not counter:
            continue
        who = rule["speaker"]
        person = world["characters"][who]
        names = [person["name"],person["name"].split("·")[0],*person.get("aliases",[])]
        sentences = re.findall(r"[^。！？?；]+[。！？?；]?",words)
        if not sentences or not any(name in sentences[0] for name in names):
            continue
        first = re.split(r"[，,]\s*(?=(?:我)?(?:告诉|告知|转告))",sentences[0],maxsplit=1)
        if not declares_rule(first[0],counter.get("issue") or rule["declaration"]["terms"]):
            continue
        steps = [(first[0],{"action":"story_rule","rule":key,"target":who})]
        for sentence in first[1:]+sentences[1:]:
            report = re.sub(r"^((?:我)?(?:告诉|告知|转告))[她他]",r"\g<1>"+person["name"],sentence)
            receipt = relay_receipt(world,report)
            if receipt:
                steps.append((sentence,receipt))
                continue
            if all(any(word in sentence for word in group) for group in counter["question"]):
                steps.append((sentence,{"action":"ask","target":who,"utterance":sentence.strip("。？ "),
                                        "_separate_question":True}))
        return steps[0][1] if len(steps)==1 else {"action":"sequence","steps":steps}
    return None


def show_inscription_copy(world, words):
    if not declares_rule(words,[("给","出示","展示","拿给","把","请"),("抄条","拓片","抄本")]):
        return None
    if re.search(r"递给|交给|送给|只留给|请.{0,8}(?:看过|作证)",words):
        return None
    names = character_labels(world)
    pattern = "|".join(map(re.escape,sorted(names,key=len,reverse=True)))
    target = re.search(r"(?:给|向|在|请)("+pattern+r")(?:看|出示|展示|面前|核对|对照)",words)
    if not target or len(names[target[1]])!=1 or not re.search(r"看|出示|展示|核对|对照",words):
        return None
    papers = [item for item,record in world["items"].items() if record.get("copied_from")
              and record["holder"]=="player"]
    chosen = [item for item in papers if world["items"][item]["name"] in words] or papers
    if len(chosen)!=1:
        return None
    return {"action":"show_copy","target":next(iter(names[target[1]])),"item":chosen[0],
            "compare":bool(re.search(r"核对|对照|比对",words))}

def follow_departure(world, words):
    move = re.search(r"(?:^|[，,。])我(?:立刻|马上|赶紧)?(?:跟上|追上|追过去找|赶过去追)([^，,。！？]{1,14})",words)
    if not move or re.search(r"如果|要是|假如|别|不想|打算|心想|[“「]",words):
        return None
    leads = world.get("departures",{})
    named = [who for who in leads if world["characters"][who]["name"].split("·")[0] in words]
    if len(named)==1:
        who = named[0]
    elif len(leads)==1 and move[1].strip() in ("她","他"):
        who = next(iter(leads))
    else:
        return None
    dest = leads[who]["to"]
    query = re.search(r"(?:[，,。])(?:我)?问(?:他|她)?(.+)",words[move.end():])
    if query:
        return {"action":"ask","target":who,"destination":dest,"utterance":query[1].strip("。 ")}
    return {"action":"move","destination":dest}


def report_observation(world, words):
    clauses = [s.strip() for s in re.split(r"[，,。；;]",words) if s.strip()]
    if not clauses or re.search(r"如果|假如|不告诉|别说|心想|[？?“]",clauses[0]):
        return None
    for event,topics in world.get("signal_topics",{}).items():
        if not any(term in clauses[0] for term in topics):
            continue
        for person in world["player"]["npcs"]:
            name = person["name"].split("·")[0]
            labels = [name,*world["characters"][person["id"]].get("aliases",[])]
            if not any(re.search(r"(?:告诉|转告|告知)"+re.escape(label),clauses[0]) for label in labels):
                continue
            facts = [c["id"] for c in world["player"]["clues"] if c["id"].startswith("signal:"+event+"@")]
            if len(facts)!=1:
                return None
            tell = {"action":"tell_observation","target":person["id"],"fact":facts[0]}
            steps = [(clauses[0],tell)]
            for clause in clauses[1:]:
                job = errand_intent({"target":person["id"]},world,clauses[0]+"，"+clause) if re.match(r"(?:请|托|叫|让)(?:他|她|你)",clause) else None
                steps.append((clause,job))
            return tell if len(steps)==1 else {"action":"sequence","steps":steps}
    return None


def ask_about_group(world, words):
    if not re.search(r"问|[？?]",words) or re.search(r"不问|别问|假如|心想",words):
        return None
    present = world["player"]["npcs"]
    named = [person for person in present if person["name"].split("·")[0] in words]
    if len(named or present)!=1:
        return None
    for group in world.get("question_groups",[]):
        if all(any(t in words for t in part) for part in group["terms"]):
            return {"action":"ask","target":(named or present)[0]["id"],"question_group":group["id"]}
    return None


def take_and_read(world, words):
    clauses = [part.strip() for part in re.split(r"[，,。；;]",words) if part.strip()]
    if not clauses:
        return None
    head,look = clauses[0],clauses[-1]
    # Leave additional instructions to the regular sequence parser. A statement
    # about local circumstances can explain why the player wants to inspect.
    if len(clauses)>2 and (len(clauses)!=3 or not re.fullmatch(
            r"[^我你请让问交递拿走去回]{1,18}(?:了|不通)",clauses[1])):
        return None
    inspect_verb = r"(?:我)?(?:要先|先|只|再|仔细)?(?:查看|看看|看清|看|读|翻正|检查|核对)"
    lift = r"(?:拿|提|拾|抱)起(?:来)?"
    for key,exhibit in world.get("exhibits",{}).items():
        item = exhibit.get("item")
        stock = world["items"].get(item,{})
        reading = exhibit.get("reading",{})
        if not reading or not stock.get("portable"):
            continue
        names = "|".join(map(re.escape,[stock["name"],*stock.get("aliases",[])]))
        noun = r"(?:那只|这只|棚里的|地上的|手里的)?(?:"+names+r")"
        read = {"action":"read_exhibit","exhibit":key}
        if len(clauses)==1 and re.fullmatch(inspect_verb+noun,head):
            return read
        take = r"(?:"+lift+noun+r"|(?:把|将)"+noun+lift+r")"
        match = re.fullmatch(r"(如果|假如|要是)?(?:我)?(?:先)?(不|不要|不想)?"+take+r"([吗呢]?[？?]|[吗呢])?",head)
        if not match:
            continue
        if len(clauses)==1:
            return {"action":"consider_pickup" if any(match.groups()) else "take","item":item}
        features = [*reading["marks"],*reading.get("features",[])]
        if not any(label in look for label in features):
            continue
        if any(label in look for other,entry in world["items"].items() if other!=item
               for label in [entry["name"],*entry.get("aliases",[])]):
            continue
        if match[1] or match[3]:
            return {**read,"from_memory":True}
        if not re.match(inspect_verb,look) or re.search(r"接着|然后|再去|递给|交给|打开|撕开|抄下|让人",look):
            continue
        if match[2]:
            return read
        return {"action":"sequence","steps":[(head,{"action":"take","item":item}),(look,read)]}
    return None


def read_group(world, words):
    clauses = re.split(r"[。；;，,]\s*(?=(?:我)?(?:再|然后)?问)", words, maxsplit=1)
    reading = clauses[0]
    if not declares_rule(reading, [("翻开","看看","看清","读","查看","核对","检查")]) or re.search(r"请他|让她|[“「]", reading):
        return None
    for group in world.get("reading_groups",[]):
        if not any(term in reading for term in group["mentions"]):
            continue
        action = {"action":"read_group","group":group["id"],
                  "destination":declared_destination(reading,world["locations"])}
        if len(clauses)==1:
            return action
        person = addressed_actor(world,clauses[1])
        follow = {"action":"ask","target":person,"utterance":clauses[1],"_separate_question":True} if person else None
        return {"action":"sequence","steps":[(reading,action),(clauses[1],follow)]}
    return None


def desk_items(world, words):
    return [key for key in world["receipt_desk"]["items"] if key in world["items"]
            and any(label in words for label in [world["items"][key]["name"], *world["items"][key].get("aliases",[])] if label)]


def inspect_receipts(world, words):
    desk = world.get("receipt_desk")
    if not desk or re.search(r"如果|假如|要是|打算|以后|(?:不|别|没)(?:用|要|再|去)?(?:给我看|问|查|看|核对|出示|索要)|过会|听说|[“「]",words):
        return None
    who = addressed_actor(world, words)
    labels = character_labels(world)
    names = "|".join(map(re.escape,sorted(labels,key=len,reverse=True)))
    address = re.match(r"(?:我)?(?:先|再|同时|另外)?(?:向|找|问|请|麻烦|跟)("+names+r")|^("+names+r")[，,：:]",words)
    body = words
    if address:
        actor = address[1] or address[2]
        if len(labels[actor])!=1:
            return None
        who = next(iter(labels[actor]))
        body = words[address.end():]
    subject = any(term in body for term in desk["subjects"]) or re.search(r"(?:到件|收件)(?:时刻|时辰|时间)",body)
    show = who and subject and re.search(r"(?:给我|让我)(?:瞧|看)|出示|索要|讨|^要|^拿出|拿.{0,20}给我",body)
    asks = show or (who and (subject or re.search(r"收到|送到",body)) and
                    (re.search(r"问|打听",words) or (address and re.search(r"吗|没有|了没|何时|什么时候|几点|[？?]",body))))
    if not asks and (re.search(r"请|叫|让|问|[“「]",words) or not declares_rule(words,[desk["inspect"],desk["subjects"]])):
        return None
    # A request addressed to someone cannot authorize inspecting the clerk's book.
    if address and not asks:
        return None
    items = desk_items(world,words)
    action = {"action":"inspect_receipts","item":items[0] if len(items)==1 else None}
    if len(items)>1:
        action["items"] = items
    if asks:
        action["target"] = who
    if show:
        action["show_slip"] = True
        if body.startswith("拿出"):
            mark = next((term for term in desk.get("marks",{}) if body.rstrip("。！？").endswith(term)),None)
            if mark:
                action["requested_mark"] = mark
    return action


def named_guide(world,words):
    if not re.search(r"带我|领我|给我带路",words) or re.search(r"不带|不想|不用|如果|假如|要是|心想|问他能不能|[“「]",words):
        return None
    for key,rule in world.get("rules",{}).items():
        if not any(term in words for term in rule.get("guide",[])):
            continue
        who = rule.get("speaker")
        person = world["characters"].get(who,{})
        if not any(term in words for term in [*person.get("name","").split("·"),*person.get("aliases",[])] if term):
            continue
        return {"action":"story_rule","rule":key,"target":who}
    return None


def exhibit_intent(world, words):
    exhibits = world.get("exhibits",{})
    if not exhibits or re.search(r"如果|假如|要是|心想|假装|冒充|谎称|骗他说|并非|不是|不请|别请|不作证|别登记|不要登记|没有看见",words):
        return None
    # A player may name the object on the way and refer to its label on arrival.
    approach = re.fullmatch(r"((?:我)?(?:先)?(?:去|到|走到|赶往|前往)[^，,。；;]+)[，,]\s*((?:我)?(?:再|仔细|亲眼)?(?:看|读|查看|核对)[^。；;]+)[。]?", words)
    if approach and not re.search(r"请|让|问|托|[“「]|然后|递给|拿走|打开|拆开|抄|不看", words):
        destination = direct_trip(re.split(r"(?:寻找|找找|找)",approach[1],maxsplit=1)[0], world)
        if destination and declares_rule(approach[2], [("看","读","核对")]):
            candidates = []
            for key, exhibit in exhibits.items():
                stock = world["items"].get(exhibit.get("item"), {})
                labels = [stock.get("name"), *stock.get("aliases", [])]
                if (any(label and label in words for label in labels)
                        and any(mark in approach[2] for mark in exhibit.get("reading", {}).get("marks", []))):
                    candidates.append(key)
            if len(candidates) == 1:
                return {"action":"read_exhibit","exhibit":candidates[0],"destination":destination}
    keys = [key for key,exhibit in exhibits.items() if any(s in words for s in exhibit["mentions"])]
    if len(keys)!=1:
        return None
    key = keys[0]
    exhibit = exhibits[key]
    names = {}
    for who,person in world["characters"].items():
        for label in [person["name"],person["name"].split("·")[0],*person.get("aliases",[])]:
            names[label] = who
    pattern = "|".join(map(re.escape,sorted(names,key=len,reverse=True)))
    report = re.search(r"(?:请|让|托)("+pattern+r")(?:当面)?(?:向|跟|对|告诉)("+pattern+r")[^。；]{0,18}(?:作证|说明|证明|说清|讲讲)",words)
    if report:
        return {"action":"testify","exhibit":key,"target":names[report[1]],"listener":names[report[2]],
                "about":"handoff" if re.search(r"交给|取出|取回|领走|提走|经手|交接|移交",words) else "mark"}
    invite = re.search(r"(?:请|让|找|托|叫)("+pattern+r")(?:替我|帮我|来|一起|当面)?(?:做|作|当)?(?:个)?(?:见证|证人|作证|见证人|辨认|验看)",words)
    if not invite:
        invite = re.match(r"(?:我对)?("+pattern+r")[，,：:]请你(?:当场|当面|来|替我)?(?:做|作|当)?个?(?:见证人?|证人|作证|验看)",words)
    if invite:
        who = names[invite[1]]
        ask = {"action":"witness","target":who,"exhibit":key}
        rest = words[invite.end():].lstrip("，,。；; ")
        takes = re.search(r"(?:把|将)[^，。？]{1,36}(?:取出|拿出|取回|拿回|提起|拿起)|^(?:我(?:自己|亲手)?)?(?:取出|拿出|取回|拿回|提起|拿起)",rest)
        delegated = re.search(r"(?:让|请|叫|托|等)(?:他|她|"+pattern+r")",rest)
        if takes and exhibit.get("take_rule") and not delegated and not re.search(r"不|别|能否|可否|是否|等到|之后|打算|准备",rest):
            return {"action":"sequence","steps":[(words[:invite.end()],ask),
                    (rest,{"action":"story_rule","rule":exhibit["take_rule"]})]}
        return ask
    if re.search(r"指着|指给|出示|亮给|当面核对",words) and re.search(r"写入|写进|填进|登记|记清|记上|记下|录入|登上|货名(?:栏)?写|我来签收",words):
        recipients = {who for label,who in names.items() if label in words and who in exhibit.get("acknowledgements",{})}
        if len(recipients)==1:
            return {"action":"identify","target":recipients.pop(),"exhibit":key}
    reading = exhibit.get("reading")
    if (reading and any(term in words for term in reading["marks"])
            and re.match(r"(?:我)?(?:先|仔细|亲眼|低头|只)?(?:读|看|检查|观察|辨认|查验|查看|核对)",words)
            and not re.search(r"拿起|取走|再去|然后|递给|让|请|借|翻开篷布|掀开|能否拿|不读|不看",words)
            and not any(label in words for item,stock in world["items"].items() if item!=exhibit["item"]
                        for label in [stock["name"],*stock.get("aliases",[])])):
        return {"action":"read_exhibit","exhibit":key}
    return None


def loan_intent(plan, world, words):
    lending = re.search(r"借给|借[^，。？]{1,12}给|我借你", words)
    reclaim = re.search(r"要回|取回|讨回|还给我",words)
    if not (lending or reclaim) or re.search(r"如果|要是|不借|别借|能不能借|能否借|借给我",words):
        return None
    bound = addressed_lending(world,words)
    if bound:
        return bound
    target = plan.get("target")
    if lending:
        candidate = words[lending.end():]
        # Model or earlier dialogue can supply an addressee only for an actual pronoun.
        if lending[0]!="我借你" and not re.match(r"(?:他|她|你|他们|她们)(?:[，。！？、\s]|$|用|拿|当|先|一会)",candidate):
            return None
    items = [key for key,stock in world.get("loans",{}).items() if any(x in words for x in stock["aliases"])]
    if target in world["characters"] and len(items)==1:
        return {"action":"reclaim" if reclaim else "lend","target":target,"item":items[0]}
    return None


def errand_intent(plan, world, words):
    if re.search(r"不托|不让|不请|不要|能否|能不能|吗|如果|要是|一起|跟我|同行|我陪",words):
        return None
    for errand in world.get("errands",[]):
        names = "|".join(map(re.escape,[*errand["names"],"他","她","你"]))
        verbs = "|".join(map(re.escape,errand["verbs"]))
        if not (any(name in words for name in errand["names"]) or plan.get("target")==errand["speaker"]):
            continue
        if not any(term in words for term in errand["topics"]):
            continue
        if re.search(r"(?:请|托|让|叫|劳|派)(?:"+names+r")[^，。；]{0,18}(?:"+verbs+")",words):
            result = {"action":errand["action"],"target":errand["speaker"]}
            if errand.get("rule"):
                result.update(rule=errand["rule"],item=plan.get("item"))
            return concrete_action(result,world,words)
    return None


def attend_event(world, words):
    appointment = world["player"].get("appointment")
    if not appointment or re.search(r"如果|要是|假如|打算|问|不参加|不赴|别|[？?“「]",words):
        return None
    if words.strip()==appointment["action"]:
        return {"action":"attend","destination":next(k for k,label in world["locations"].items() if label==appointment["where"])}
    if not re.search(r"看着|看看|观察|回忆|听说|说过|据说|想先|稍后|准备去|等到|打听|尚未|没|不|[“「]",words):
        for terms in world.get("closing_terms",[]):
            if declares_rule(words,terms):
                return {"action":"attend","destination":world["player"]["location"]["id"]}
    markers = world.get("attendance_words",[])
    if not any(term in words for term in markers):
        return None
    if re.match(r"(?:我)?(?:直|赶|去)?赴",words) and re.search(r"明晚|明天|明日|次日|今夜|今晚|今日|18点|十八点",words):
        return {"action":"attend","destination":next(k for k,label in world["locations"].items() if label==appointment["where"])}
    return None


def closing_request(world, words):
    if not re.search(r"请|问|拜托|麻烦|能否|可否|约她|约他",words):
        return None
    if re.search(r"如果|要是|假如|心想|不想|不必|不要|别说|别让",words):
        return None
    for key,deal in world.get("agreements",{}).items():
        request = deal.get("at_close")
        if not request or not all(any(term in words for term in group) for group in request["request"]):
            continue
        return enforce_scope({"action":"agreement","agreement":key,"target":deal["speaker"],"mode":"request"},world,words)
    return None


def favor_intent(world, words):
    if re.search(r"如果|要是|假如|心想|假装|不想|不用|别让|不愿|不要|还记得|有没有答应",words):
        return None
    for key,deal in world.get("agreements",{}).items():
        favor = deal.get("on_request")
        if not favor or not all(any(term in words for term in group) for group in favor["subjects"]):
            continue
        if re.search(r"愿意|愿不愿|能不能|能否|可不可以|请问",words):
            mode = "offer"
        elif not re.search(r"吗|？|[?]|问",words) and any(term in words for term in favor["perform"]):
            mode = "settle"
        else:
            continue
        return {"action":"agreement","agreement":key,"target":deal["speaker"],"mode":mode}
    return None


def agreement_intent(plan, world, words):
    """Treat a conditional proposal as one conversation, even if a model splits its verbs."""
    catalogue = world.get("agreements", {})
    if not catalogue or plan.get("action") == "reflect" or re.search(r"心想|假装答应|没有开口|只在心里",words):
        return None
    known = {n["id"] for n in world["player"].get("agreements",[])}
    present = {npc["id"] for npc in world["player"]["npcs"]}
    conditional = bool(re.search(r"如果|要是|愿不愿|愿意.{1,25}吗|能不能.{1,25}换|作为交换|先谈好|作为条件|作为回报|条件是|换你|你肯.{1,20}吗",words))
    mode = plan.get("mode") if plan.get("action") == "agreement" else None
    if (mode == "offer" and not conditional and re.search(r"拜托|麻烦你|请(?:你|沿|把|将|推|送)|托你|替我|帮他.{0,8}绑稳",words)
            and not re.search(r"能否|能不能|可不可以|愿不愿|能帮.{0,15}吗",words)):
        return None
    if conditional:
        mode = "offer"
    elif re.search(r"按约|履约|照约定|兑现",words) and not re.search(r"什么|还记得|谈过",words):
        mode = "settle"
    elif re.fullmatch(r"(?:好[，,。 ]*)?(?:一言为定|说定了|成交|照你说的办|我答应了?)[。！! ]*",words.strip()):
        mode = "accept"
    if not conditional and re.search(r"递给|交给|送交",words) and not re.search(r"别|不交|不要|不想|不能|能否|会不会|问|[？?]",words):
        for note in world["player"].get("agreements",[]):
            deal = catalogue[note["id"]]
            if note["status"]!="已说定" or not deal.get("item") or deal["speaker"] not in present:
                continue
            person = world["characters"][deal["speaker"]]["name"]
            if (any(noun in words for noun in deal["benefit"])
                    and re.search(r"(?:递给|交给|送交)(?:"+re.escape(person)+r"|他|她)",words)):
                return {"action":"agreement","mode":"settle","agreement":note["id"],"target":deal["speaker"]}
    if mode not in {"offer","accept","decline","settle","recall"}:
        return None
    target = plan.get("target")
    candidates = []
    for key,deal in catalogue.items():
        if target and target != deal["speaker"]:
            continue
        mentioned = any(term in words for term in deal["benefit"])
        if mode == "offer":
            if mentioned or plan.get("agreement") == key and any(term in words for term in deal["payment"]):
                candidates.append(key)
        elif key in known and (deal["speaker"] in present or target == deal["speaker"]):
            candidates.append(key)
    key = plan.get("agreement")
    if key not in candidates:
        key = candidates[0] if len(candidates) == 1 else None
    if not key:
        return None
    deal = catalogue[key]
    if mode == "settle" and deal.get("settle_with") and not declares_rule(words, deal["settle_with"]):
        return None
    return {"action":"agreement","agreement":key,"mode":mode,"target":deal["speaker"]}


def ground_plan(plan, world, text):
    """An exact invitation and a named direct trip have unambiguous destinations."""
    scene = world["player"]
    for key,rule in world.get("rules",{}).items():
        check = rule.get("inspection")
        if not check or not any(x in text for x in check["subject"]):
            continue
        if (re.search(r"看看|查看|检查|观察|哪里坏|哪儿坏",text)
                and not any(w in text for w in check["perform"])
                and plan.get("action") not in {"reflect","share","talk","ask"}):
            return {"action":"story_rule","rule":check["rule"],
                    "destination":declared_destination(text,world["locations"])}
    travel_words, labels, _ = _travel_context(world, text)
    for edge in world.get("passages",[]):
        here = scene["location"]["id"]
        if (here in edge["ends"]
                and _mentions_crossing(edge, travel_words, labels)
                and not re.search(r"能否|能不能|吗|让|拜托|请|不|别|要是|如果|问",text)):
            other = next(place for place in edge["ends"] if place != here)
            plan["destination"] = other
            if plan.get("action") in ("inspect","ask","take","improvise"):
                plan["action"] = "move"
            return plan
    for item,stock in world.get("foldable",{}).items():
        if not any(w in text for w in stock["mentions"]) or re.search(r"假如|要是|能不能|能否|会不会|不折|不叠",text):
            continue
        fold = re.search(r"(?:折|叠)(?:成|个|作|出|一盏|一个|一只|一张|个)?(?:一盏|一个|一只|一张)?([^，。？！；]{1,12})",text)
        if fold and plan["action"] not in ("reflect","ask"):
            design = re.split(r"送给|交给|给|拿去|递给",fold[1])[0]
            if design:
                return {"action":"fold","item":item,"design":design,"destination":declared_destination(text,world["locations"])}
    for key,site in world.get("landmarks",{}).items():
        if plan["action"] in ("move","inspect") and site["name"] in text and re.search(r"(?:走|往|前往|沿|赶|去|抵达|回到)",text) and not re.search(r"吗|能否|谁去|让.{1,7}去",text):
            start = re.search(r"从"+re.escape(site["name"])+r"(?:出发)?(?:走回|回到|返回|离开|走向|往|去)",text)
            if start:
                onward = text[start.end():]
                for region,label in world["locations"].items():
                    if label in onward or any(alias in onward for alias in world.get("place_aliases",{}).get(region,[])):
                        return {"action":"move","destination":region}
                continue
            return {"action":"move","destination":site["region"],"site":key}
    appointment = scene.get("appointment") or {}
    locations = world["locations"]
    if text.strip() == appointment.get("action"):
        return {"action":"attend","destination":next((k for k,v in locations.items() if v == appointment["where"]),None)}
    if re.search(r"(?:带|领|引)我(?:们)?(?:一起|去|走|追|过去|找)|给我带路",text):
        for key,rule in world.get("rules",{}).items():
            if rule.get("guide") and any(word in text for word in rule["guide"]):
                if rule.get("speaker") in {p["id"] for p in scene["npcs"]}:
                    return {"action":"story_rule","rule":key}
    take_for = re.search(r"(?:替你|帮你|代你|替.{1,5}|帮.{1,5})(?:提|拿|举|持)(?:一会儿?|一下)?([^，。？！?]{1,9})",text)
    if take_for and not re.search(r"不想|不要|不会|不替",text):
        people = {npc["id"] for npc in scene["npcs"]}
        for key,rule in world.get("rules",{}).items():
            if rule.get("speaker") in people and any(a in take_for[1] for a in rule.get("carry_alias",[])):
                return {"action":"story_rule","rule":key}
    dest = declared_destination(travel_words,locations)
    if dest:
        plan["destination"] = dest
    if plan.get("destination") not in locations:
        plan.pop("destination",None)
    rule = world.get("rules",{}).get(plan.get("rule"),{})
    material = plan["action"] in {"intercept","take","borrow","return","place"} or (
        plan["action"] == "story_rule" and (rule.get("transfer") or rule.get("produce")))
    if material and observing(text):
        scene_id = plan.get("destination", scene["location"]["id"])
        observation = world.get("observations",{}).get(scene_id, {})
        return {"action":"inspect", **({"destination":dest} if dest else {}), **observation}
    return plan


def immediate_question(words):
    # A proposed itinerary describes the question, not a commission.
    if re.match(r"^(?:我|我们)(?:想|打算|考虑|在考虑)",words):
        parts = re.split(r"[。；;]\s*(?=(?:我)?(?:先)?问)",words,maxsplit=1)
        if len(parts)==2 and not re.search(r"已经|动手|我先把",parts[0]):
            return parts[1]
    return words


def via_route(world, words):
    """An explicitly named intermediate place is a real stop on the journey."""
    places = {}
    for key,name in world["locations"].items():
        for label in [name,*world.get("place_aliases",{}).get(key,[])]:
            places.setdefault(label,set()).add(key)
    names = "|".join(map(re.escape,sorted(places,key=len,reverse=True)))
    trip = re.fullmatch(r"((?:我)?(?:现在|先)?(?:经由|经过|经|取道|穿过|途经|绕经)("+names+r"))"
                        r"((?:再)?(?:去|到|赶往|前往|走到)("+names+r"))"
                        r"(?:[，,。；;]\s*(.*))?",words.strip(" 。！"))
    if not trip or len(places[trip[2]])!=1 or len(places[trip[4]])!=1:
        return None
    via = next(iter(places[trip[2]]))
    dest = next(iter(places[trip[4]]))
    if via==dest:
        return None
    steps = []
    if world["player"]["location"]["id"]!=via:
        steps.append((trip[1],{"action":"move","destination":via}))
    steps.append((trip[3],{"action":"move","destination":dest}))
    if trip[5]:
        steps.append((trip[5],None))
    return {"action":"sequence","steps":steps}


def direct_trip(words, world):
    for place,name in world["locations"].items():
        labels=[name,*world.get("place_aliases",{}).get(place,[])]
        for label in labels:
            if re.fullmatch(r"(?:我)?(?:自己|先|现在|直接)?(?:折返|回到|返回|前往|走到|赶到|回|去|到|进)"+re.escape(label)+r"[。！]?",words):
                return place
    return None


def rendezvous_request(world, words):
    """Resolve an NPC's requested destination without moving the player first."""
    if not world.get("scenario"):
        return None
    labels = character_labels(world)
    if not labels:
        return None
    names = "|".join(map(re.escape, sorted(labels, key=len, reverse=True)))
    request = re.fullmatch(
        r"(?:我)?(?P<private>低声|小声|悄悄|私下)?(?P<request>邀请|约|请|叫|示意)(?P<person>" + names
        + r")[，, ]*(?:先)?(?P<trip>(?:回到|返回|前往|回|去|到|进)[^，,。！？?；;“”「」]+?)(?:私聊|单独(?:聊聊?|谈谈?|说话))?[。！!]?",
        words.strip(),
    )
    if not request or len(labels[request["person"]]) != 1:
        return None
    destination = direct_trip(request["trip"], world)
    if destination is None:
        return None
    target = next(iter(labels[request["person"]]))
    candidates = [key for key, rule in world.get("rules", {}).items()
                  if rule.get("speaker") == target and rule.get("relocate", {}).get(target) == destination
                  and request["request"] in rule.get("verbs", ())]
    if len(candidates) == 1:
        return {"action": "story_rule", "rule": candidates[0]}
    return {"action": "talk", "target": target, "utterance": words, "private": bool(request["private"])}


def quoted_acceptance(world, words):
    quote = re.fullmatch(r"我(?:答应|同意)([^：:“「]{1,12})[：:]?[“「]([^”」]+)[”」][。！]?",words.strip())
    if not quote or re.search(r"如果|要是|除非|不答应|不同意|不成交",quote[2]):
        return None
    pending = [note["id"] for note in world["player"].get("agreements",[]) if note["status"]=="等你答复"
               and world["characters"][world["agreements"][note["id"]]["speaker"]]["name"]==quote[1]]
    if len(pending)==1:
        key=pending[0]
        return {"action":"agreement","mode":"accept","agreement":key,"target":world["agreements"][key]["speaker"]}
    return None


def ordered_stages(words, world):
    """Determine the second intent after the first has changed the world."""
    spoken = re.match(r"^(.+?[”」])[。！ ]*(我(?:蹲下|动手|拿起|提起|修|递|拿|把|去|回|走|搬).+)$",words)
    if spoken and quoted_acceptance(world,spoken[1]):
        return spoken[1],spoken[2]
    if re.search(r"如果|要是|假如|心想|打个比方|[“「『]",words):
        return None
    later = re.split(r"[，,。；;]\s*(?:我)?(?:接着|然后|随后|再)(?=(?:走|回|去|到|问|交|等|取|拿|给))",words,maxsplit=1)
    if len(later)==2 and any(name in later[0] for subject in world.get("scene_observations",{}).values()
                             for name in subject["mentions"]):
        return later
    handoff = re.search(r"[，,。；;]\s*(?=(?:我)?(?:再|接着|然后|随后)(?:把|将|拿出|摘下)\S{1,22}?借给)",words)
    if handoff and re.search(r"问|告诉|叫住|打听|回答|去找|找.{1,7}$",words[:handoff.start()]):
        return words[:handoff.start()], words[handoff.end():]
    trial = re.split(r"[。！？?，,]\s*(?=(?:我)?(?:想)?把)",words,maxsplit=1)
    if len(trial)==2 and "问" in trial[0] and attach_for_trial(world,trial[1]):
        return trial
    forecast = re.split(r"[。！？?]\s*(?=(?:我)?(?:就)?(?:继续|留在|原地|守在|等到))",words,maxsplit=1)
    if len(forecast)==2 and "问" in forecast[0] and clock_wait(world,forecast[1]):
        return forecast
    report = re.split(r"[。；;]\s*(?=我(?:转身|现在|随后|接着)?(?:回|去|返回|赶往|走到|前往))",words,maxsplit=1)
    if len(report)==2 and re.search(r"告诉|告知|转告",report[0]):
        return report
    workers = re.split(r"[，,；;。]\s*(?=我(?:则|自己|这边|负责)?(?:带|拿|背|抱|提|扛|去|留|赶|守|等))",words,maxsplit=1)
    if len(workers)==2 and re.search(r"请|托|叫|让|劳烦",workers[0]) and any(
            any(method in workers[0] for method in rule["commission"]["method"])
            for rule in world.get("rules",{}).values() if rule.get("commission")):
        return workers
    decline = re.split(r"[。；;]\s*(?=(?:我)?先(?:拿|取|去|搬|提|背|回))",words,maxsplit=1)
    if len(decline)==2 and re.search(r"不答应|不接受|不成交|不劳烦|谢绝",decline[0]):
        return decline
    stay = re.split(r"[。；;]\s*(?=我(?:则|自己)?留)",words,maxsplit=1)
    if len(stay)==2 and re.search(r"请|托|让|派",stay[0]):
        return stay
    clauses = re.split(r"[，,。；;！!]\s*",words,maxsplit=1)
    if len(clauses)!=2 or not clauses[1].strip():
        return None
    first,following = clauses
    if direct_trip(first,world) and re.match(r"(?:我|然后|再|接着)?(?:亲手)?(?:告诉|问|请|把|拿|交|递|帮|托|取|查看|看看|找|借|跟)",following):
        return first,following
    if (re.match(r"(?:我)?(?:再|顺便)?问",following) and not re.search(r"问|想|打算|能否|要不要",first)
            and re.search(r"借|递|交|扶|修|抬|拿|敲|抄|装|卸|读|查看|检查|推开",first)):
        return first,following
    if re.match(r"(?:我)?(?:先)?(?:取|拿|拾|捡|收|提|抱)",first) and re.match(r"(?:同时|顺便)(?:再)?(?:看|查|留意|观察|打量)",following):
        return first,following
    pending_people = {world["agreements"][note["id"]]["speaker"] for note in world["player"].get("agreements",[])
                      if note["status"]=="等你答复" and note["id"] in world.get("agreements",{})}
    accepts_named = any(first.strip() in ("我答应"+person["name"],"我同意"+person["name"]+"的条件")
                        for person in world["player"].get("npcs",[]) if person["id"] in pending_people)
    if ((accepts_named or re.fullmatch(r"(?:好[的啊]|好|我同意|我答应|答应.{0,8}的约定|成交|说定了|一言为定)[了啊]?",first.strip()))
            and any(n["status"]=="等你答复" for n in world["player"].get("agreements",[]))
            and re.search(r"把|交|拿|搬|去|动手|修|递|提起",following)):
        return first,following
    if re.search(r"休息到|等到|等至|待到|睡到|歇到",first) and re.match(r"(?:然后|随后|再)(?:去|回|到|进|走|动身|出发)",following):
        return first,following
    return None


def safe_clauses(proposal, text, world=None):
    """Only explicit, ordered pieces of this input can become multiple actions."""
    steps = proposal.get("steps")
    if not isinstance(steps,list) or not 2 <= len(steps) <= 3:
        return []
    cursor = 0
    clauses = []
    for step in steps:
        if not isinstance(step,dict) or not isinstance(step.get("action"),str) or step["action"]=="sequence":
            return []
        source = step.get("source_text")
        if not isinstance(source,str) or len(source.strip()) < 2:
            return []
        index = text.find(source,cursor)
        if index < 0:
            return []
        cursor = index + len(source)
        delimiters = "。！？!?；;\n"
        start = max(text.rfind(ch,0,index) for ch in delimiters)+1
        stop = cursor if source[-1] in delimiters else min(
            (end+1 for ch in delimiters if (end:=text.find(ch,cursor))>=0),default=len(text))
        context = text[start:stop]
        hint = {k:v for k,v in step.items() if not k.startswith("_") and k not in ("steps","source_text")}
        if world is not None and hint["action"] == "move":
            travel_words, labels, sources = _travel_context(world, context)
            if hint.get("destination") in sources and not declared_destination(travel_words, labels):
                continue
        clauses.append((source,{**hint,"_clause_source":context}))
    return clauses


def enforce_scope(plan, world, text):
    if world.get("characters"):
        inquiry = travel_inquiry(world,text)
        if inquiry:
            return inquiry
    travel_words, labels, sources = _travel_context(world, text)
    destination = declared_destination(travel_words, labels)
    destination = destination.split("|", 1)[0] if destination else None
    crossing = any(plan.get("destination") in edge["ends"]
                   and _mentions_crossing(edge, travel_words, labels)
                   for edge in world.get("passages",[]))
    if destination and not crossing:
        plan["destination"] = destination
    elif not crossing and plan.get("destination") in sources:
        plan.pop("destination", None)
    elif (plan["action"] in {"ask","talk","move","inspect"}
          and re.search(r"(?:能否|能不能|我能|我可以|可不可以).{0,8}(?:进去|进|去|下|上|回)",text)):
        plan.pop("destination",None)
        if plan["action"] == "move":
            plan["action"] = "ask"
    return plan


def after_travel(text):
    parts = re.split(r"[，,。；;]", text, maxsplit=1)
    if len(parts) == 2 and re.search(r"问|拿|取|放|还|查|看|请|递|交|借|等|修|帮|做|说|告诉|搬|盖",parts[1]):
        return parts[1].strip(" ，。")
    return None


def route_question(world, words):
    segments = re.split(r"[。；;！？?]",words)
    for index,question in enumerate(segments):
        if not re.search(r"吗|能否|能不能|可否|哪条|怎么走|多久|多长时间",question):
            continue
        # Do not swallow a later instruction, or turn a request for a deal into a question.
        if re.search(r"作为交换|你愿|替我|帮我|能否请|能不能请",question):
            continue
        if (any(re.search(r"我先|我把|我去|我现在|请你",rest) for rest in segments[index+1:])
                or re.search(r"[，,]\s*(?:然后|接着|随后|再)?(?:我把|我去|请你|请他|托他)",question)):
            continue
        for fact,topic in world.get("questions",{}).items():
            if not topic.get("route") or not (any(x in question for x in topic["subjects"])
                        and (_DIRECTIONS.search(question) or any(x in question for x in topic["questions"]))):
                continue
            labels = character_labels(world)
            addressed = addressed_actor(world,words)
            named = {who for label,people in labels.items() if label in words for who in people}
            candidates = {addressed} if addressed else (named or {n["id"] for n in world["player"]["npcs"]})
            if len(candidates)==1:
                return {"action":"ask","target":next(iter(candidates)),"fact":fact,"utterance":question}
    return None


def relay_receipt(world, words):
    labels = character_labels(world)
    for name,people in sorted(labels.items(),key=lambda row:-len(row[0])):
        if len(people)!=1:
            continue
        target = next(iter(people))
        match = re.fullmatch(r"(?:我)?(?:告诉|告知|转告)"+re.escape(name)+r"[：:，, ]*(.+?)[。！]?",words)
        if not match:
            continue
        report, _, following = match[1].partition("。")
        if re.search(r"没有|没过|还没|不曾|如果|假如|不是|打算|准备|将要|我要|别托|不托|听说|可能|也许|[？?]",report):
            continue
        for key,rule in world.get("rules",{}).items():
            arrival = rule.get("arrival",{})
            claims = []
            for clause in re.split(r"[，,；;]",report):
                entrusted = any(re.search(r"(?:托|交给)"+re.escape(label),clause)
                                for label,ids in labels.items() if ids=={rule.get("speaker")})
                arrived = not entrusted and any(verb in clause for verb in arrival.get("report_verbs",[]))
                if not (arrived or entrusted or any(verb in clause for verb in rule.get("report_verbs",[]))):
                    continue
                items = [item for item in rule.get("accept_items",[]) if any(label in clause
                         for label in rule.get("report_items",{}).get(item,[]))]
                if len(items)==1:
                    claims.append((items[0],arrived,clause))
            if len(claims)!=1:
                continue
            item,arriving,claim = claims[0]
            fact = "arrival:"+key+"/"+item if arriving else "receipt:"+key+"/"+item+"/"+item
            proposal = {"action":"relay_receipt","target":target,"fact":fact,"statement":claim}
            if following.strip("。！？ "):
                desk = arrival.get("receipt_desk",{})
                if target!=desk.get("who") or not re.search(r"(?:麻烦|请|帮我|替我|代我)(?:你)?(?:代|替我)?(?:收下?|接收)(?:那张|这份)?(?:回单|路单)",following):
                    continue
                proposal["collect_for"] = "arrival:"+key+"/"+item
            return proposal
    return None


def shore_departure(world, words):
    if not re.search(r"留在岸上|站在岸上|留在栈桥|站在栈桥",words) or re.search(r"如果|假如|打算|不要|不用|不帮|上船后|[“「]",words):
        return None
    for event in world.get("public_departures",[]):
        aid = event.get("shore_help")
        if not aid or event["place"]!=world["player"]["location"]["id"]:
            continue
        if "目送" not in words or not any(term in words for term in aid["verbs"]):
            continue
        labels = character_labels(world)
        people = {who for label,ids in labels.items() if "帮"+label in words for who in ids}
        if people=={aid["crew"]}:
            return {"action":"wait","until_minute":event["at"],"shore_help":aid["crew"]}
    return None


def _clock_number(value):
    if value.isdecimal():
        return int(value)
    digits = tuple("零一二三四五六七八九")
    value = value.replace("两","二")
    if "十" in value:
        tens,_,ones = value.partition("十")
        return (digits.index(tens) if tens else 1)*10+(digits.index(ones) if ones else 0)
    return digits.index(value)


def clock_wait(world, words):
    if world.get("scenario") and words.strip().rstrip("。！!") == "等":
        return {"action": "wait"}
    assistance = shore_departure(world,words)
    if assistance:
        return assistance
    stay = re.fullmatch(
        r"(?:我)?(?:继续)?(?:留在|守在|待在)([^，,。]{1,12})[，,]"
        r"(?:(?:我)?(?:帮[^，,。]{1,8})?(?:扶稳|稳住|扶住|守着)[^，,。]{1,10}[，,])?"
        r"等到([^，,。！？]{1,16}?)(?:随[^，,。]{1,8}(?:过岸|到站|靠岸))?[。！]?", words)
    if stay:
        site = next((key for key,landmark in world.get("landmarks",{}).items()
                     if stay[1] in [landmark["name"],*landmark.get("wait_names",[])]),None)
        time_phrase = stay[2]
        if site and (time_phrase in world.get("time_phrases",{}) or
                     re.fullmatch(r"(?:今天|今日|明天|明日|次日)?(?:上午|下午|晚上|中午|凌晨)?"
                                  r"[零一二两三四五六七八九十\d]{1,3}(?:[:：][0-5]\d|点(?:半|[零一二三四五六七八九十\d]{1,3}分)?)",time_phrase)):
            wait = clock_wait(world,"等到"+time_phrase)
            if wait and wait.get("until_minute") is not None:
                return {**wait,"required_site":site}
    if not re.search(r"如果|要是|假如|问|不等|不想|不送|别|[？?“「]",words):
        for event in world.get("public_departures",[]):
            if (world["player"]["location"]["id"] == event["place"] and
                    all(any(term in words for term in group) for group in event["watch"])):
                return {"action":"wait","until_minute":event["at"],"continue_wait":True}
    waiting = re.fullmatch(r"(?:我)?(?:在([^，。]{1,12}?)上?)?(?:原地)?等到([^，。！？]+)(?:[，,]随[^，。]{1,10}过岸)?[。！]?",words)
    if waiting:
        place, event = waiting.groups()
        at = world.get("time_phrases",{}).get(event)
        location = world["player"]["location"]["name"]
        if type(at) is int and (not place or place.rstrip("上") in location):
            return {"action":"wait","until_minute":at,"continue_wait":True}
    local = re.match(r"^(?:我)?在([^，,。；;]{1,14}?)(?=等|睡到|休息)",words)
    if local:
        place = world["player"]["location"]
        if local[1] not in [place["name"],*world.get("place_aliases",{}).get(place["id"],[])]:
            return None
        words = words[local.end():]
    units = r"[零一二两三四五六七八九十\d]{1,3}"
    duration = re.fullmatch(r"(?:我)?(?:再|原地)?(?:等候|等待|等|休息)\s*"
                            r"(?:(?:(半)|("+units+r"))\s*(?:个)?小时(半)?)?"
                            r"\s*(?:("+units+r")\s*分钟)?[。！]?",words)
    if duration and any(duration.groups()):
        try:
            half, hours, extra_half, minutes = duration.groups()
            if half and extra_half:
                return None
            elapsed = 60*_clock_number(hours or "0")+_clock_number(minutes or "0")+(30 if half or extra_half else 0)
        except ValueError:
            return None
        now = 1440*(world["player"]["day"]-1)+world["player"]["minute"]
        return {"action":"wait","until_minute":now+elapsed,"continue_wait":True}
    match = re.match(r"(?:我)?(?:安排好[^，。]{1,8}[，,])?(?:我)?(?:继续|坚持|一直|仍然)?(?:等候?|等待|等|睡|休息)(?:到|至)\s*"
                     r"(今天|今日|明天|明日|次日)?\s*(上午|下午|晚上|中午|凌晨)?\s*"
                     r"([零一二两三四五六七八九十\d]{1,3})(?:[:：]([0-5]\d)|点(?:([零一二三四五六七八九十\d]{1,3})分|(半))?)",words)
    if not match:
        return None
    try:
        hour = _clock_number(match[3])
        minute = 30 if match[6] else _clock_number(match[4] or match[5] or "0")
    except ValueError:
        return None
    if hour>23 or minute>59:
        return None
    if match[2] in ("下午","晚上","中午") and 1<=hour<12:
        hour += 12
    elif match[2]=="凌晨" and hour==12:
        hour=0
    day = world["player"]["day"]-1
    if match[1] in ("明日","明天","次日"):
        day+=1
    target = day*1440+hour*60+minute
    if not match[1] and not match[2] and not match[4] and 1<=hour<=12:
        # In a prospective wait, “六点” after the afternoon bell is the upcoming six.
        now = day*1440+world["player"]["minute"]
        target = now+((hour%12*60+minute-now)%720)
    wait = {"action":"wait","until_minute":target,"continue_wait":True}
    next_step = re.fullmatch(r"[，,；;。]\s*((?:再|然后|接着)?(?:去|走|问|打开|查看|取回|递给|帮|陪)[^。！？]+)[。！]?",words[match.end():])
    if next_step:
        return {"action":"sequence","steps":[(words[:match.end()],wait),(next_step[1],None)]}
    return wait


def meeting_intent(world, words):
    if not world.get("meeting_hours") or not re.search(r"见面|碰面|碰头|会合|来.{1,10}告诉我|来.{1,10}找我|到.{1,10}等我",words):
        return None
    if re.search(r"假如|如果|我没答应|别来|不来|不用来|不必来|等到|还记得",words):
        return None
    when = re.search(r"(?:明天|明日|次日|今日|今天)(?:上午|下午|晚上|中午)?(?:[零一二两三四五六七八九十\d]+(?:[:：]\d{2}|点(?:半|[零一二三四五六七八九十\d]+分)?))?",words)
    if not when:
        return None
    for who,offer in world["meeting_hours"].items():
        person = world["characters"][who]["name"].split("·")[0]
        if person not in words:
            continue
        date = when[0]
        if date.endswith(("上午","下午","中午","晚上")) and date[-2:] in offer["periods"]:
            date += offer["periods"][date[-2:]]
        clock = clock_wait(world,"等到"+date)
        if not clock:
            return None
        for venue in offer["places"]:
            if any(name in words[when.end():] for name in [world["locations"][venue],*world.get("place_aliases",{}).get(venue,[])]):
                return {"action":"arrange_meeting","target":who,"venue":venue,"at":clock["until_minute"]}
    return None


def passenger_intent(world, words):
    service = world.get("passenger_service")
    if not service:
        return None
    # A fallback offered after the question is still conditional on the operator's answer.
    choices = re.split(r"(?<=[？，,。；;?])\s*(?:要是|如果|假如|若)",words,maxsplit=1)
    request = choices[0]
    if len(choices)>1 and not re.search(r"[？?]|吗|能否|能不能|可不可以",request):
        return None
    if re.search(r"如果|要是|假如|假设|不想|别上|不上船|不跟船|我让|(?:他|她)问我|我请[^我，。；]{1,6}(?:跟船|随船)",request):
        return None
    ride = r"(?:跟船|随船|(?:跟你|和你)?搭(?:你的|这趟|这班|这艘|末班)?船|登船|上船)"
    clause = re.search(r"(?:我(?:也|想|要|能不能|能否|能|可不可以|可以|打算)?"+ride+
                       r"|(?:商量|想问|再问|问问)(?:我)?(?:能不能|可不可以|能否)"+ride+
                       r"|我(?:现在)?(?:登上|搭上)(?:这班|这艘|最后一班|末班)?船|我(?:先)?下船"
                       r"|(?:愿不愿意|能不能|可不可以|能否|可以|能)(?:顺路)?(?:捎我|载我|带我上船|让我(?:随|跟|搭)船))",request)
    # An explicit plan to go aboard can follow an offer to help the crew.
    if not clause:
        clause = re.search(r"(?:^|[，,。；;])\s*(?:我)?(?:随船|跟船)(?:到|去|过)",request)
        if not clause or not re.search(r"收踏板|收跳板|扶踏板|扶跳板",request[:clause.start()]):
            return None
    origin = service["origin"]
    before = request[:clause.start()]
    dest = declared_destination(before,world["locations"])
    if dest and dest!=origin:
        return None
    consulting = (re.search(r"(?:准|允许|同意)$",before)
                  or re.search(r"想|打算|能|可|愿不愿",clause[0])
                  or re.search(r"吗|[？?]",request[clause.end():]))
    if consulting and service.get("operator"):
        labels = character_labels(world)
        addressees = {who for name,people in labels.items() if name in before for who in people}
        if addressees and addressees!={service["operator"]}:
            return None
    if not dest and world["player"]["location"]["id"]!=origin and not consulting:
        return None
    key = service["leave"] if "下船" in clause[0] else service["ask"] if consulting else service["board"]
    return {"action":"story_rule","rule":key,**({"destination":dest} if dest else {})}


def mentions_topic(question, topic):
    return (any(term in question for term in topic.get("mentions",[])) or
            (any(term in question for term in topic.get("subjects",[])) and
             any(term in question for term in topic.get("questions",[]))))


def mentions_witness_limit(words, limit):
    return (any(term in words for term in limit["subject"])
            and any(term in words for term in limit["ask"]))


def passenger_and_testimony(world, words):
    """Keep both questions when a player consults the same operator on two subjects."""
    service = world.get("passenger_service") or {}
    operator = service.get("operator")
    if not operator or not re.search(r"[，,。；;？?]",words) or re.search(r"如果|假如|要是|不问|别问|听说",words):
        return None
    labels = character_labels(world)
    for boundary in re.finditer(r"[，,。；;？?]\s*",words):
        left = words[:boundary.start()].strip()
        right = words[boundary.end():].strip()
        for topic_first in (True,False):
            question,passage = (left,right) if topic_first else (right,left)
            if not re.search(r"问|打听|请教|什么意思|为何|什么含义",question):
                continue
            fact = next((key for key,topic in world.get("questions",{}).items() if mentions_topic(question,topic)),None)
            if not fact:
                continue
            ride = passenger_intent(world,passage)
            if not ride or ride["rule"]!=service["ask"] or ride.get("destination"):
                continue
            # The NPC referred to as 他/她 must be the one addressed in the other clause.
            addressed = {who for label,people in labels.items()
                         if any(re.search(r"(?:^|问|请教|跟|和|向)"+re.escape(label),part) for part in (question,passage))
                         for who in people}
            if addressed!={operator} and (addressed or {npc["id"] for npc in world["player"]["npcs"]}!={operator}):
                continue
            ask = {"action":"ask","target":operator,"fact":fact,"utterance":question}
            steps = [(question,ask),(passage,ride)]
            return {"action":"sequence","steps":steps if topic_first else steps[::-1]}
    return None


def accompanies_carrier(words):
    if re.search(r"不跟|不陪|不一起|留在|留下|如果|假如|别等我|我自己去|[？?]",words):
        return False
    return bool(re.search(r"(?:一起|一道|一同)(?:沿[^，。；]{1,6})?(?:推车|推过|过堤|走过|护送|送到)|(?:我跟车|我随车)(?:去|过|走|送)",words))


def fulfill_offered_commission(world, words):
    if re.search(r"如果|要是|假如|准备|我打算|不能|不交|别交|先别|暂缓|别送|先留|等到|不要走|晚点|明天|是否|能否|能不能",words):
        return None
    body = re.split(r"[：“「]",words,maxsplit=1)[0]
    if not re.match(r"(?:我)?(?:就|先|马上|这就)?(?:把|将|取下|拿起|提起)",body):
        return None
    for note in world["player"].get("agreements",[]):
        deal = world["agreements"][note["id"]]
        if not deal.get("accept_by_performance") or note["status"] not in ("等你答复","已说定"):
            continue
        item = deal.get("item")
        stock = world["items"].get(item)
        if not stock:
            continue
        person = world["characters"][deal["speaker"]]
        for name in [person["name"],*person.get("aliases",[])]:
            give = re.search(r"(?:交给|递给|送到|递到)"+re.escape(name),body)
            if not give:
                continue
            if any(label in body[:give.start()] for label in [stock["name"],*stock.get("aliases",[])]):
                delivery = {"action":"story_rule","rule":deal["rule"],"target":deal["speaker"],"item":item}
                lift = re.match(r"(?:我)?(?:先|这就)?(?:提起|拿起|取下)([^，,。；]+)[，,。；]\s*(?:亲手)?(?:递给|交给)",body)
                if lift and any(label in lift[1] for label in [stock["name"],*stock.get("aliases",[])]):
                    return {"action":"sequence","steps":[(body[:lift.end(1)],{"action":"take","item":item}),
                            (body[lift.end(1)+1:],delivery)]}
                return delivery
    return None


def withheld_station_action(rule, rules, items, words):
    """A model must not load on a question, a refusal or a request for another item."""
    loads = {item for entry in rules.values() if entry.get("station_operator")==rule["station_operator"]
             for item in entry.get("transfer",{})}
    authorized = None
    for clause in re.findall(r"[^，,。；;！？?]+[！？?]?",words):
        operation = any(term in clause for term in rule["delivery_verbs"])
        accepts = re.search(r"(?:请|让).{1,10}?(?:收下|接下|接过)",clause)
        if not operation and not accepts:
            continue
        named = {key for key in loads if any(label and label in clause for label in
                 [items.get(key,{}).get("name"),*items.get(key,{}).get("aliases",[])])}
        if named and named.isdisjoint(rule.get("transfer",{})):
            return True
        if operation:
            authorized = not re.search(r"如果|假如|要是|打算|准备|能否|能不能|能用|可以吗|是否|"
                                       r"别|不(?:要|想|会|能|装|锁|扣)|没(?:有)?(?:装|锁|扣)|[？?]|吗$",clause)
    return authorized is False


def station_request(world, words):
    """Bind the requested load to the person addressed at the station."""
    clauses = [c.strip() for c in re.split(r"[，,；;。]",words) if c.strip()]
    if not clauses:
        return None
    people = character_labels(world)
    if not people:
        return None
    names = "|".join(map(re.escape,sorted(people,key=len,reverse=True)))
    report = re.fullmatch(r"(?:我)?(?:告诉|转告|告知)("+names+r")[：:]?(.+)",clauses[0])
    if report and len(people[report[1]])!=1:
        return None
    offset = int(bool(report))
    if len(clauses)<offset+2:
        return None
    request = re.fullmatch(r"(?:我)?(?:请|让)("+names+r"|他|她)(?:先)?(?:收下|接下|接稳|接过)(.+)",clauses[offset])
    if not request:
        return None
    actor = people.get(request[1],people[report[1]] if report else set())
    if len(actor)!=1 or report and actor!=people[report[1]]:
        return None
    who = next(iter(actor))
    operation = "，".join(clauses[offset+1:])
    for key,rule in world.get("rules",{}).items():
        if rule.get("station_operator")!=who:
            continue
        for item in rule["transfer"]:
            stock = world["items"].get(item,{})
            if request[2] not in [stock.get("name"),*stock.get("aliases",[])]:
                continue
            if not any(verb in operation for verb in rule.get("delivery_verbs",[])):
                continue
            if re.search(r"不|别|没|问|如果|假如|要是|打算|准备|吗|[？?]",operation):
                return None
            decision = {"action":"story_rule","rule":key,"item":item}
            if not report:
                return decision
            relayed = {"action":"share","target":who,"utterance":report[2]}
            return {"action":"sequence","steps":[(clauses[0],relayed),
                    ("，".join(clauses[offset:]),decision)]}
    return None


def load_at_station(world,words):
    requested = station_request(world,words)
    if requested:
        return requested
    if re.search(r"如果|要是|假如|打算|准备|先别|不(?:要|想|能|装|放|开|锁|扣)|别(?:装|放|开|锁|扣)|能否|可以吗|[？?“「]",words):
        return None
    if re.search(r"告诉|转告|问|我再|随后|然后|入舱前",words):
        return None
    spans = re.split(r"[，,]",words,maxsplit=1)
    hold = None
    if len(spans)==2 and re.search(r"打开|开启|掀开|解开|拉开|开锁",spans[0]):
        matches = [key for key,c in world.get("cargo_holds",{}).items() if any(t in spans[0] for t in c["terms"])]
        if len(matches)!=1:
            return None
        hold = matches[0]
    task = re.match(r"(?:我)?(?:再|亲手)?(?:把|将)([^，。！？；]+)",spans[1].lstrip() if hold else words)
    if not task:
        return None
    for key,rule in world.get("rules",{}).items():
        for item,recipient in rule.get("transfer",{}).items():
            stock = world["items"].get(item,{})
            names = [stock.get("name"),*stock.get("aliases",[])]
            if not any(n and task[1].startswith(n) for n in names):
                continue
            if hold and (recipient!=hold or not rule.get("station_operator")):
                continue
            if hold and re.search(r"(?:装|放|搬|塞|抬)(?:进|入)(?:去|里头|里面|里边)",task[1]):
                return {"action":"story_rule","rule":key,"item":item}
            if any(verb in task[1] for verb in rule.get("delivery_verbs",[])):
                return {"action":"story_rule","rule":key,"item":item}
    return None


def station_visit(world, words):
    """Each sentence uses its own subject and contributes one ordinary adjudication."""
    service = world.get("passenger_service")
    if not service or re.search(r"如果|假如|要是|[“「]",words):
        return None
    sentences = [p.strip() for p in re.findall(r"[^。；;！？!?]+[。；;！？!?]?",words) if p.strip()]
    if len(sentences) not in (2,3):
        return None
    steps = []
    kinds = set()
    for sentence in sentences:
        report = relay_receipt(world,sentence)
        load = load_at_station(world,sentence)
        passage = passenger_intent(world,sentence)
        if report and report["target"]==service["operator"]:
            kind,request = "report",report
        elif load and world["rules"].get(load.get("rule"),{}).get("station_operator")==service["operator"]:
            kind,request = "load",load
        elif passage and passage["rule"]==service["ask"] and not passage.get("destination"):
            kind,request = "passage",{**passage,"_separate_question":True}
        else:
            return None
        if kind in kinds:
            return None
        kinds.add(kind)
        steps.append((sentence,request))
    if "load" in kinds:
        return {"action":"sequence","steps":steps}


def pickup_after_travel(world, words):
    if not world.get("scenario") or re.search(r"如果|要是|假如|打算|否|我想|[？?“「]",words):
        return None
    places = {name:key for key,label in world["locations"].items()
              for name in [label,*world.get("place_aliases",{}).get(key,[])]}
    names = "|".join(map(re.escape,sorted(places,key=len,reverse=True)))
    trip = re.match(r"(?:我)?(?:转身|随后|接着|先)?(?:回到|返回|回|去|赶往|前往|走到)("+names+r")[，,]?",words)
    if not trip:
        return None
    tail = words[trip.end():]
    lifting = r"(?:拿|拾|捡|领|提|背|抱|扛|取)(?:起来|起|出|下)?"
    for item,stock in world["items"].items():
        if not stock.get("portable"):
            continue
        for name in [stock["name"],*stock.get("aliases",[])]:
            obj = r"(?:整只|整袋|整件|那件|那只)?"+re.escape(name)
            if re.fullmatch(r"(?:(?:把|将)"+obj+lifting+r"|"+lifting+obj+r")[。！]?",tail):
                return {"action":"sequence","steps":[(trip[0],{"action":"move","destination":places[trip[1]]}),
                                                     (tail,{"action":"take","item":item})]}
    return None


def carrying_trip(world, words):
    """Pick up a named load at the origin before visiting explicitly named stops."""
    if not world.get("scenario") or re.search(r"如果|假如|要是|打算|心想|[？?“「]",words):
        return None
    words = re.sub(r"^趁[^，。；]{1,16}[，,]\s*","",words)
    cargo = {label:key for key,v in world["items"].items() if v.get("portable")
             for label in [v["name"],*v.get("aliases",[])]}
    if not cargo:
        return None
    labels = "|".join(map(re.escape,sorted(cargo,key=len,reverse=True)))
    lift = r"(?:扛|抱|拿|背|提|拎|抬|取)(?:起来|起|出|下|着)?"
    pickup = re.match(r"(?:我(?:自己|这边|负责|则)?|先)?(?:"
                      + r"(?:"+lift+r"|带上|带着|带)("+labels+r")|"
                      + r"(?:把|将)("+labels+r")(?:"+lift+r"|(?P<carry_back>搬)(?=回)))",words)
    if not pickup:
        return None
    label = pickup[1] or pickup[2]
    item = cargo[label]
    split = pickup.end()
    route = words[split:]
    if re.fullmatch(r"[，, ]*准备(?:带往|带去|带到|带回|赶|去|到|回|走)[^，,。；！？]+[。！]?",route) and "带着" not in pickup[0]:
        return {"action":"take","item":item}
    aliases = world.get("place_aliases", {})
    places = {label:key for key,name in world["locations"].items()
              for label in [name,*aliases.get(key,[])]}
    names = "|".join(map(re.escape,sorted(places,key=len,reverse=True)))
    if pickup["carry_back"]:
        # Bind a compact carry-back request to one exact item and destination.
        route = route.rstrip("。！!")
        back = re.fullmatch(r"回(?:到)?(" + names + r")", route)
        if not back:
            return None
        item_matches = sum(label in (stock["name"], *stock.get("aliases", ()))
                           for stock in world["items"].values() if stock.get("portable"))
        place_matches = sum(back[1] in (name, *aliases.get(key, ()))
                            for key, name in world["locations"].items())
        if item_matches != 1 or place_matches != 1:
            return None
    motion = re.compile(r"(穿过|经过|经|从|绕到|送到|带往|带去|带到|去赶|赶到|赶往|前往|走到|回到|返回|回|去|到)("+names+r")")
    stops = list(motion.finditer(route))
    stops = [stop for i,stop in enumerate(stops)
             if stop[1]!="从" or i+1<len(stops) and stops[i+1][1]=="绕到" and stops[i+1].start()==stop.end()]
    if not stops:
        return None
    lead = route[:stops[0].start()].strip("，,。；; ")
    # A time constraint modifies the journey. The carried pronoun still refers
    # to the load the player explicitly picked up in the previous clause.
    lead = re.sub(r"^趁[^，,。；;！？?]{1,18}?[，, ]*(?=(?:带|提|抱|背)(?:着|上)?它$)","",lead)
    if not re.fullmatch(r"(?:再|然后|接着)?(?:抄近路|抄最近的路|沿路|径直|直接)?(?:(?:带|提|抱|背)(?:着|上)?它)?",lead):
        return None
    # Only consume a simple affirmative itinerary. Questions and quoted or
    # delegated destinations should still be interpreted as a whole.
    if re.search(r"别|不|问.{0,10}哪|请.{0,10}去|让.{0,10}去|愿不愿",route):
        return None
    for previous,stop in zip(stops,stops[1:]):
        if not (previous.end()==stop.start() and previous[1] in ("经","经过","从")
                or re.search(r"[，,；;。]\s*(?:再|然后|接着)?$",route[:stop.start()])):
            return None
    other_labels = [label for key,v in world["items"].items() if key!=item and v.get("portable")
                    for label in [v["name"],*v.get("aliases",[])]]
    steps = [(words[:split],{"action":"take","item":item})]
    for index,stop in enumerate(stops):
        destination = places[stop[2]]
        steps.append((stop[0],{"action":"move","destination":destination}))
        end = stops[index+1].start() if index+1<len(stops) else len(route)
        tail = route[stop.end():end].removeprefix("时")
        tail = re.sub(r"[，,。；; ]+(?:再|然后|接着)?$","",tail).strip(" ，,。；;")
        if not tail:
            continue
        requested = station_request(world,tail)
        if requested:
            if requested["action"]=="sequence":
                steps.extend(requested["steps"])
            else:
                steps.append((tail,requested))
            continue
        delivery = next((key for key,rule in world["rules"].items()
                         if item in rule.get("transfer",{}) and any(term in tail for term in rule.get("delivery_verbs",[]))
                         and not any(label in tail for label in other_labels)),None)
        steps.append((tail,{"action":"story_rule","rule":delivery} if delivery else None))
    return {"action":"sequence","steps":steps}


def concrete_action(plan, world, words):
    """Resolve named physical objects and explicit commissions against the story catalog."""
    # The player may name the route of a commissioned trip. The departure
    # point is where the worker receives the load, not the route's destination.
    if plan.get("action") in {"prepare","improvise","inspect","move","take","place"} and not re.search(r"如果|要是|假如|不|别|能否|可以.{0,12}吗|肯.{0,12}吗|[？?]",words):
        for key,rule in world["rules"].items():
            if not (any(obj in words for obj in rule.get("objects",[]))
                    and any(re.search(re.escape(verb)+r"(?!好[了的]|过的|完的)",words) for verb in rule.get("verbs",[]))):
                continue
            destination = declared_destination(words,world["locations"])
            return {"action":"story_rule","rule":key, **({"destination":destination} if destination else {})}
    for key,rule in world["rules"].items():
        dispatch = rule.get("commission")
        if not dispatch:
            continue
        method = any(word in words for word in dispatch["method"])
        request = re.search(r"一起|你帮我|请|托|劳你|让|拜托|你.{0,4}推",words)
        if not (method and request or plan.get("rule")==key):
            continue
        clause = re.split(r"[。；]",words[request.start():] if request else words)[0]
        if request and not re.search(r"不要|别|不用|不让|不必|能否|能不能|如果|假如",clause):
            for alternative in dispatch.get("alternatives",[]):
                if any(re.search(re.escape(verb)+r"(?:起|上|着)?(?:这|那|一|整|防潮|冷藏|药|邮|货|信)",clause)
                       for verb in alternative["requested"]):
                    return {"action":"story_rule","rule":alternative["reply_rule"]}
        if re.search(r"能否|能不能|可不可以|有没有",clause) and plan.get("action") in ("talk","ask"):
            continue
        candidates = [k for k in rule.get("accept_items",[]) if any(name in clause
                      for name in [world["items"][k]["name"],*world["items"][k].get("aliases",[])])]
        if not candidates and request:
            offered = set()
            for phrase in re.split(r"[，。；,;]",words[:request.start()]):
                if re.search(r"不|别|如果|假如|要是|留下|而非|担心",phrase):
                    continue
                if not re.search(r"拿|领|取|递|交|搬|放|装|抬|码|背|绑|捆|扛|抱|提|把|将",phrase):
                    continue
                for item in rule.get("accept_items",[]):
                    stock = world["items"][item]
                    if any(label in phrase for label in [stock["name"],*stock.get("aliases",[])]):
                        offered.add(item)
            candidates = list(offered)
        if candidates or plan.get("rule")==key:
            # Ambiguous cargo stays in place. Do not silently load the first match.
            return {"action":"story_rule","rule":key,"item":candidates[0] if len(candidates)==1 else None}
    if not world.get("scenario"):
        return plan
    if plan.get("action") == "take" and re.search(r"带着|背着|抱着|提着",words):
        held = world["items"].get(plan.get("item"),{}).get("holder") == "player"
        destination = declared_destination(words,world["locations"])
        if held and destination:
            return {"action":"move","destination":destination}
    take = re.search(r"(?:抱起|拿起|提起|取走|带上|拿上|背起|扛起)(?:那|这|一|件|只|个|封|袋|把)*([^，。；！？]{1,16})",words)
    if take and not _NEGATION.search(words[:take.start()]):
        items = world["items"]
        matches = [k for k,v in items.items() if any(name and name in take[1] for name in [v["name"],*v.get("aliases",[])])]
        if len(matches)==1 and plan.get("action") in ("move","inspect","take","improvise"):
            return {**plan,"action":"take","item":matches[0]}
    return plan
