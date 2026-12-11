"""State primitives shared by authored adventures and their saved games."""
import re

import document_custody
import exhibit_review
import pickup_receipt
import meetings
import note_relay
import receipt_signature
from collections import deque
from copy import deepcopy
from director_cue import cue_candidate
from intent import mentions_topic, mentions_witness_limit
from intent import withheld_station_action, declares_rule, declares_transcription, handover_address, matches_rule_intent, requests_named_performer


class WorldLedger:
    note_actions = {"issue_pickup_receipt","entrust_note","deposit_note","recover_note","write_note","deliver_note","read_note","recall_note","sign_handover"}

    def __init__(self, seed: dict, pc: dict, state: dict):
        deals = {}
        for key, deal in seed.get("agreements",{}).items():
            if not deal.get("per_item"):
                deals[key] = deal
                continue
            for item in seed["rules"][deal["rule"]]["accept_items"]:
                stock = seed["special_items"][item]
                bound = dict(deal,item=item,benefit=[stock["name"],*stock.get("aliases",[])])
                bound.pop("per_item")
                if deal.get("settle_with"):
                    bound["settle_with"] = [*deal["settle_with"],bound["benefit"]]
                for field in ("terms","quote","accept"):
                    bound[field] = deal[field].replace("{item}",stock["name"])
                bound["quotes"] = [{**row,"text":row["text"].replace("{item}",stock["name"])}
                                   for row in deal.get("quotes",[])]
                deals[key+"/"+item] = bound
        self.seed = {**seed,"agreements":deals}
        self.pc = pc
        self.state = state

    def seed_initial_facts(self, opening):
        for key, fact in self.seed.get("facts",{}).items():
            saved = self.state["facts"].get(key)
            if saved is not None:
                if fact.get("refresh_text_on_load"):
                    saved["text"] = fact["text"]
                continue
            known = {who:{"source":"开场前亲知","at":opening} for who in fact.get("knowers",[]) if who=="player" or who in self.seed["npcs"]}
            self.state["facts"][key] = {"text":fact["text"],"truth":"fact","sources":known}

    def to_dict(self) -> dict:
        return deepcopy(self.state)

    @property
    def clock(self) -> int:
        return self.state["clock"]

    @property
    def location(self) -> str:
        return self.state["location"]

    @property
    def flags(self) -> dict:
        return self.state["flags"]

    @property
    def present(self) -> list:
        return self.people_at(self.location,self.state.get("site"))

    def station(self, who, region):
        station = self.seed["npcs"][who].get("station")
        visit = self.state.get("site_visits",{}).get(who,{})
        if visit.get("until",0)>self.clock and visit.get("region")==region:
            station = visit["site"]
        if self.seed.get("landmarks",{}).get(station,{}).get("region")==region:
            return station

    def people_at(self, place, landmark):
        sites = self.seed.get("landmarks",{})
        here = sites.get(landmark,{})
        people = []
        for who, region in self.positions().items():
            if region != place:
                continue
            station = self.station(who,region)
            if station == landmark or who in here.get("nearby",[]):
                people.append(who)
            elif not here.get("separate") and not sites.get(station,{}).get("separate"):
                people.append(who)
        return people

    def _route(self, target: str) -> list:
        queue = deque([(self.location, [])])
        seen = {self.location}
        while queue:
            loc, path = queue.popleft()
            if loc == target:
                return path
            for nxt in self.seed["locations"][loc].get("connections", []):
                if nxt not in seen and nxt in self.seed["locations"]:
                    queue.append((nxt, path + [nxt]))
                    seen.add(nxt)
        raise ValueError("没有通往该处的道路")

    def knows(self, who: str, fact: str) -> bool:
        return who in self.state["facts"].get(fact, {}).get("sources", {})

    def learn(self, fact: str, who: str, source: str) -> None:
        if fact in self.state["facts"] and (who == "player" or who in self.seed["npcs"]):
            self.state["facts"][fact]["sources"].setdefault(who, {"source": source, "at": self.clock})

    def disclosable_speech_facts(self, npc_id, listeners, candidates):
        """Facts that can already be repeated freely to this audience."""
        audience = {"player", npc_id, *listeners}
        available = set()
        for candidate in candidates:
            key = candidate["id"]
            fact = self.state["facts"].get(key)
            if fact and audience.issubset(fact["sources"]):
                versions = {self.observed_fact(who, key, fact["text"]) for who in audience}
                if len(versions) == 1:
                    available.add(key)
        return available

    def speech_disclosures(self, npc_id, listeners, candidates, words, *, requested_only=False):
        """Offer authorized testimony without projecting the underlying private record."""
        audience = {npc_id, *listeners} - {"player"}
        asks_for_help = re.search(r"有什么.{0,6}(?:告诉|线索|消息)|知道什么|知道些啥|给个提示|还有别的办法|"
                                  r"(?:两样|两件)都(?:带|送|运)走", words)
        cards = {}
        for candidate in candidates:
            key = candidate["id"]
            fact = self.state["facts"].get(key)
            if not fact or not audience.issubset(fact["sources"]):
                continue
            if any(self.observed_fact(who, key, fact["text"]) != fact["text"] for who in audience):
                continue
            topic = self.seed.get("questions", {}).get(key, {})
            requested = any(term in words for term in topic.get("disclosure_mentions", ()))
            if not requested and (requested_only or self.knows("player", key)):
                continue
            terms = (*topic.get("subjects", ()), *topic.get("mentions", ()))
            if not requested and not asks_for_help and not any(term in words for term in terms):
                continue
            variants = topic.get("testimony_views", {}).get(npc_id, [])
            authored = self.seed.get("facts", {}).get(key, {}).get("lines", {}).get(npc_id)
            line = next((row["text"] for row in variants if self.matches(row["if"])
                         and (not row.get("when_words") or any(hint in words for hint in row["when_words"]))),
                        topic.get("testimony", {}).get(npc_id, authored))
            if not line:
                continue
            # A requested repeat uses the same authored testimony and keeps its original source.
            if not requested and isinstance(line, dict) and self.knows("player", "testimony:" + line["excerpt"]):
                continue
            context = (*topic.get("subjects", ())[:2], *topic.get("mentions", ())[:1], *topic.get("questions", ())[:2])
            cards[key] = {"line": line, "topics": list(context) or [key]}
        return cards

    def disclose_in_speech(self, npc_id, ruling, listeners, words, requested):
        """Apply a spoken disclosure only after checking the whole proposal."""
        if (npc_id not in self.present or npc_id not in ruling["speakers"] or npc_id not in ruling["audience"]
                or ruling["finished"] or ruling["outcome"] != "success"
                or not isinstance(requested, list) or not 1 <= len(requested) <= 2
                or not all(isinstance(key, str) for key in requested)):
            raise ValueError("这条证词现在说不出口。")
        cards = self.speech_disclosures(npc_id, listeners, self.npc_view(npc_id)["allowed_facts"], words)
        if any(key not in cards for key in requested):
            raise ValueError("这条证词超出了说话人或听众掌握的范围。")
        lines = []
        for key in dict.fromkeys(requested):
            line = self.hear_testimony(key, npc_id, cards[key]["line"])
            quotes = re.findall(r"“([^”]+)”", line)
            lines.append("".join(quotes) if quotes else line)
        return "\n".join(dict.fromkeys(lines))

    def gate_director_cue(self, raw, ruling, listeners, words=""):
        """An acting direction never expands either knowledge or permission to tell."""
        cue = cue_candidate(raw)
        npc_id = cue.get("npc_id", "")
        trace = {key: value for key, value in cue.items() if not key.startswith("_")}
        trace.update(npc_id=npc_id, gate_status="blocked")
        if npc_id in self.seed["npcs"]:
            trace["npc_name"] = self.name(npc_id)
        if cue.get("_invalid"):
            trace["gate_reason"] = "提示包含不支持的字段或值。"
            return None, trace
        if (npc_id not in self.present or npc_id not in ruling["speakers"] or ruling["finished"]
                or ruling["outcome"] in ("blocked", "unconfirmed", "missed", "setback")):
            trace["gate_reason"] = "该角色不在本轮获准发言的范围内。"
            return None, trace
        candidates = self.npc_view(npc_id)["allowed_facts"]
        visible_facts = self.disclosable_speech_facts(npc_id, listeners, candidates)
        if npc_id in ruling["audience"]:
            visible_facts.update(self.speech_disclosures(npc_id, listeners, candidates, words))
        blocked = [fact for fact in cue.get("focus_fact_ids", ()) if fact not in visible_facts]
        if blocked:
            trace.update(blocked_fact_ids=blocked, gate_reason="角色未知该事实，或本轮听者无权获知。")
            return None, trace
        if "agenda_hint" in cue and cue["agenda_hint"] not in self.seed["npcs"][npc_id].get("director_agendas", ()):
            trace["gate_reason"] = "该角色没有这项剧本议程。"
            return None, trace
        trace["gate_status"] = "accepted"
        packet = {key: value for key, value in cue.items() if key != "npc_id"}
        return packet, trace

    @staticmethod
    def is_private_memory(line):
        return bool(line.get("private") or line.get("note"))

    def protected_speech(self, npc_id, listeners, allowed_facts, heard):
        """Return authored text which may not be quoted to the current listeners."""
        terms = set()
        for fact, value in self.state["facts"].items():
            if fact not in allowed_facts:
                authored = self.seed.get("facts", {}).get(fact, {})
                topic = self.seed.get("questions", {}).get(fact, {})
                source = self.observed_fact(npc_id, fact, value["text"])
                terms.update((value["text"], source))
                for guard in authored.get("speech_guards", ()):
                    about = guard.get("about", ())
                    if guard["speaker"] == npc_id and (not about or any(word in heard for word in about)):
                        terms.update(guard["phrases"])
                variants = (row["text"] for rows in topic.get("testimony_views", {}).values() for row in rows)
                for line in (*authored.get("lines", {}).values(), *topic.get("testimony", {}).values(), *variants):
                    if isinstance(line, dict):
                        terms.update(line[key] for key in ("says", "note") if isinstance(line.get(key), str))
                    elif isinstance(line, str):
                        terms.add(line)
        if set(listeners) - {"player", npc_id}:
            terms.update(line["text"] for line in self.state["memories"][npc_id] if self.is_private_memory(line))
        return terms

    def unrevealed_narration_facts(self):
        return {value["text"] for fact, value in self.state["facts"].items() if not self.knows("player", fact)}

    def npc_agreement_offers(self, npc_id, ruling, words):
        """Only offer authored, pending terms the player has just asked about."""
        if (npc_id not in self.present or npc_id not in ruling["speakers"]
                or npc_id not in ruling["audience"] or ruling["finished"] or ruling.get("interrupted")
                or not any(term in words for term in ("条件", "怎么换", "怎么谈"))):
            return []
        return [key for key, deal in self.seed.get("agreements", {}).items()
                if deal["speaker"] == npc_id and not deal.get("on_request") and not deal.get("at_close")
                and self.agreement_status(key) is None
                and (deal.get("expires") is None or self.clock < deal["expires"])
                and any(term in words for term in (*(deal.get("benefit") or ()), *(deal.get("payment") or ())))]

    def apply_npc_action(self, npc_id, ruling, words, action):
        """Settle a typed, short-lived proposal against this round's dialogue."""
        if action == {"action": "decline"}:
            return ""
        if isinstance(action, dict) and set(action) == {"action", "agreement_id"} and action["action"] == "offer_agreement":
            key = action["agreement_id"]
            if key in self.npc_agreement_offers(npc_id, ruling, words):
                line, outcome = self.negotiate({"agreement": key, "mode": "offer", "target": npc_id})
                if outcome == "success":
                    return line
        raise ValueError("提议超出该角色当前可以兑现的动作。")

    def _holder(self, item: str) -> str:
        return self.state["items"].get(item, {}).get("holder", "")

    def inventory_view(self):
        result = []
        for key, item in self.state["items"].items():
            if item["holder"]!="player":
                continue
            name = item["name"]
            unidentified = self.seed.get("unidentified_items",{}).get(key)
            if unidentified and not any(self.matches(row) for row in unidentified["identified"]):
                name = unidentified["appearance"]
            if item.get("mark"):
                name += "（"+item["mark"]+"）"
            result.append({"id":key,"name":name})
        return result

    def show_carried(self, item_id):
        item = next((entry for entry in self.inventory_view() if entry["id"] == item_id), None)
        if item is None:
            return "这件东西已经不在你手边了。", "blocked"
        audience = self.present
        if not audience:
            return "眼前没有能看见它的人。", "blocked"
        name = item["name"]
        for npc in audience:
            self.state["memories"][npc].append({"at": self.clock, "speaker": "亲历", "text": f"来访者出示了{name}。"})
        return f"你把{name}举起来给面前的人看，东西仍在你手里。", "success"

    def _give(self, item: str, holder: str, *, where=None) -> None:
        record = self.state["items"][item]
        previous = record["holder"]
        if previous != holder:
            place,site = where if where is not None else (self.location,self.state.get("site"))
            record.setdefault("transfers", []).append({"at":self.clock, "from":previous, "to":holder,
                                                      "place":place,"site":site})
            record["holder"] = holder
            record.pop("deposit",None)
            bystanders = self.people_at(place,site)
            sites = self.seed.get("landmarks",{})
            player_site = self.state.get("site")
            in_sight = self.location==place and (site==player_site or
                        not any(sites.get(s,{}).get("separate") for s in (site,player_site)))
            self.observe_handoff(item,previous,holder,place,bystanders,in_sight)
            for changed in self.seed.get("observed_transfers",[]):
                if (changed["item"] != item or changed["from"] != previous or changed["to"] != holder
                        or place != changed["where"]):
                    continue
                for who in bystanders+(["player"] if in_sight else []):
                    if self.knows(who,changed["fact"]):
                        self.state.setdefault("annotations",{}).setdefault(who,{})[changed["fact"]] = {
                            "text":changed["text"],"source":"亲历物件移交","at":self.clock}

    def observe_handoff(self, item, previous, holder, place, bystanders, in_sight):
        for key, entries in self.state.get("attestations",{}).items():
            exhibit = self.seed.get("exhibits",{}).get(key,{})
            handoff = exhibit.get("handoff",{})
            if exhibit.get("item")!=item or (previous,holder)!=(handoff.get("from"),handoff.get("to")):
                continue
            for who, observation in entries.items():
                if (who not in bystanders or observation["place"]!=place
                        or observation["transfer_count"]+1!=len(self.state["items"][item]["transfers"])
                        or observation.get("departed")):
                    continue
                observation["handoff"] = {"at":self.clock,"from":previous,"to":holder}
                self.testimony_fact("handoff:"+key,handoff["text"],who,"亲眼见到移交")
                if in_sight:
                    self.learn("handoff:"+key,"player",self.name(who)+"在场见证")
                self.state["memories"][who].append({"at":self.clock,"speaker":"亲历","text":handoff["text"]})

    def remember_signal(self, event, sign, place=None):
        if sign and event in self.seed.get("signal_topics",{}):
            location = place or self.location_name()
            self.testimony_fact("signal:"+event+"@"+location,sign,"player","在"+location+"亲历")
            travel = self.seed.get("visible_departures",{}).get(event)
            if travel and not place and self.location in travel["origins"]:
                self.state.setdefault("sightings",{})[travel["who"]] = {
                    "from":self.location,"to":travel["to"],"at":self.clock,
                    "until":self.clock+travel["fresh_for"]}

    def recent_departures(self):
        return {who:record for who,record in self.state.get("sightings",{}).items()
                if record["from"]==self.location and self.clock<=record["until"]}

    def tell_observation(self, proposal):
        who,fact = proposal.get("target"),proposal.get("fact","")
        if who not in self.present:
            return "人没在跟前，这句话没有带到。","blocked"
        if not fact.startswith("signal:") or not self.knows("player",fact):
            return "你说了听来的方向，但还没人能核实这段动静。","unconfirmed"
        detail = self.state["facts"][fact]["text"]
        listeners = [who] if proposal.get("private") else self.present
        for listener in listeners:
            self.learn(fact,listener,"来访者当面转告")
        self.state["memories"][who].append({"speaker":"来访者","at":self.clock,"text":detail})
        return self.name(who)+"听完你说的动静，点了一下头。","success"

    def testimony_fact(self,key,text,who,source):
        self.state["facts"].setdefault(key,{"text":text,"truth":"事实","sources":{}})
        self.learn(key,who,source)

    def keep_reviewed_item(self, item, who):
        self._give(item,who)
        line = self.name(who)+"把验过的东西收下了。"
        self.state["memories"][who].append({"at":self.clock,"speaker":"亲历","text":line})
        return line,"success"

    def examine_together(self, proposal, words=None):
        if proposal.get("inspection"):
            return exhibit_review.settle(self,proposal,words)
        key = proposal.get("exhibit")
        who = proposal.get("target")
        exhibit = self.seed.get("exhibits",{}).get(key)
        if proposal.get("action")=="read_group":
            group = next((g for g in self.seed.get("reading_groups",[]) if g["id"]==proposal.get("group")),None)
            if not group:
                return "眼前没有这组物件。","blocked"
            lines = []
            for member in group["exhibits"]:
                entry = self.seed["exhibits"][member]
                if any(self.matches(row) for row in entry["visible"]):
                    line,_ = self.examine_together({"action":"read_exhibit","exhibit":member})
                    lines.append(line)
            return ("\n".join(lines),"success") if lines else ("眼前没有能读到的那几件原物。","blocked")
        if proposal.get("action")=="transcribe":
            if words is not None and not declares_transcription(words):
                return "你还没动笔，纸仍是空的。","blocked"
            source = (exhibit or {}).get("inscription",{})
            if not source or not any(self.matches(condition) for condition in source["visible"]):
                return "原件不在眼前。你把纸留白了。","blocked"
            rubbed = proposal.get("method")=="rub"
            surface = source.get("rubbing")
            if rubbed and not surface:
                return "签上的字是墨写的，纸按上去拓不出字来。还可以照字抄。","blocked"
            paper = next((item for item in self.seed.get("stationery",[]) if self._holder(item)=="player"),None)
            if not paper:
                return "摸了摸口袋，没有可以下笔的空纸。","blocked"
            self._give(paper,"used")
            self.state["items"]["copy_"+paper] = {
                "name":surface["name"] if rubbed else source["name"], "holder":"player","portable":True,
                "written":source["text"],"author":"player","copied_from":key,
                "method":"rub" if rubbed else "ink","copied_at":self.clock,"copied_where":self.location_name()}
            line = surface["text"]+"纸上的字是：" if rubbed else "你把原件上的字抄到纸上："
            line += "“"+source["text"]+"”"
            if proposal.get("keep_original"):
                line += "你只收起纸，原件留在原处。"
            return line,"success"
        if proposal.get("action")=="show_copy":
            if words is not None and not declares_rule(words,[("看","出示","展示","核对","对照"),("抄条","拓片","抄本")]):
                return "你还把抄件捏在手里。","blocked"
            item = proposal.get("item")
            copy = self.state["items"].get(item,{})
            if who not in self.present or copy.get("holder")!="player" or not copy.get("copied_from"):
                return "要当面看抄件，拿着纸的人和看纸的人得在一处。","blocked"
            fact = "copy:"+item
            detail = copy["written"]
            self.testimony_fact(fact,detail,"player","本人从原件录下")
            self.learn(fact,who,"当面看过"+copy["name"])
            self.state["memories"][who].append({"at":self.clock,"speaker":"亲历","text":"看过来访者出示的"+copy["name"]+"："+detail})
            if proposal.get("compare") and (words is None or declares_rule(words,[("核对","对照","比对")])):
                source = self.seed["exhibits"].get(copy["copied_from"],{}).get("inscription",{})
                check = source.get("compare",{}).get(who)
                if check and self.matches(check.get("if",{})) and copy["written"]==source["text"]:
                    result = "compared:"+item+"/"+who
                    self.testimony_fact(result,check["finding"],who,"当面核对过抄件与记录")
                    self.learn(result,"player",self.name(who)+"当面核对")
                    self.state["memories"][who].append({"at":self.clock,"speaker":"亲历","text":check["says"]})
                    return check["says"],"success"
                return self.name(who)+"看过抄件，手边还没有能对得上的原记录。","success"
            return self.name(who)+"把纸拉近了些，念出上面的字：“"+detail+"”","success"
        if proposal.get("action")=="read_exhibit":
            reading = (exhibit or {}).get("reading")
            if proposal.get("in_hand") and (not exhibit or self._holder(exhibit["item"])!="player"):
                return "你手里没有这件东西，没法拿在手上细看。","blocked"
            if proposal.get("from_memory"):
                if self.knows("player","seen:"+str(key)):
                    return "你先前看清了这一点："+exhibit["finding"],"already"
                return "手记里还没有亲自检视这件实物的记录。","blocked"
            if not reading or not any(self.matches(row) for row in exhibit["visible"]):
                return "你站的地方看不清那件实物。","blocked"
            self.testimony_fact("seen:"+key,exhibit["finding"],"player","亲自检视")
            for fact in reading.get("facts",[]):
                self.learn(fact,"player","亲自检视"+exhibit["label"])
            return reading["text"],"success"
        if not exhibit or who not in self.present:
            return "要当面核验，得先找到你点名的那个人。","blocked"
        if proposal.get("action")=="testify":
            listener = proposal.get("listener")
            if listener not in self.present or listener==who:
                return "听证的两个人还没到一处。","blocked"
            observation = self.state.get("attestations",{}).get(key,{}).get(who)
            if not observation:
                return self.name(who)+"摇头。“当时我没验过，不能替你作证。”","blocked"
            transfer = proposal.get("about")=="handoff"
            witnessed = bool(observation.get("handoff")) if transfer else True
            fact = ("handoff:" if transfer and witnessed else "seen:")+key
            words = self.state["facts"][fact]["text"]
            if transfer and not witnessed:
                words += "我只见过物件，交到谁手里我没看见。"
            self.learn(fact,listener,self.name(who)+"当面作证")
            line = self.name(who)+"当着"+self.name(listener)+"的面说：“"+words+"”"
            self.state["memories"][listener].append({"at":self.clock,"speaker":self.name(who),"text":words})
            return line,"success"
        if not any(self.matches(condition) for condition in exhibit["visible"]):
            return self.name(who)+"没见到你要指认的实物，这次做不了见证。","blocked"
        if proposal.get("action")=="identify":
            reply = exhibit.get("acknowledgements",{}).get(who)
            if not reply:
                return self.name(who)+"没有接下这笔登记。","blocked"
            fact = "record:"+key
            if self.knows(who,fact):
                return self.name(who)+"把刚才登记的那一行指给你看。","already"
            self.testimony_fact(fact,exhibit["recorded"],who,"当面核对实物并登记")
            self.learn(fact,"player",self.name(who)+"当面登记")
            self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":reply})
            return reply,"success"
        witness = exhibit["witnesses"].get(who)
        if not witness or not self.matches(witness.get("if",{})):
            return self.name(who)+"听完摇了摇头，没答应作证。","blocked"
        transfers = len(self.state["items"][exhibit["item"]].get("transfers",[]))
        observations = self.state.setdefault("attestations",{}).setdefault(key,{})
        previous = observations.get(who)
        if witness.get("confirmation"):
            conclusion = "confirmed:"+key+"/"+who
            self.testimony_fact(conclusion,witness["confirmation"],who,"亲手辨认原件")
            self.learn(conclusion,"player",self.name(who)+"当面确认")
        if previous and previous["transfer_count"]==transfers and not previous.get("departed"):
            return self.name(who)+"点着刚才认过的那一处。"+exhibit["finding"],"already"
        if previous and previous.get("handoff"):
            return self.name(who)+"还记得当时亲眼见到的交接。"+exhibit["finding"],"already"
        observations[who] = {"at":self.clock,"place":self.location,"site":self.state.get("site"),"transfer_count":transfers}
        self.testimony_fact("seen:"+key,exhibit["finding"],who,"亲眼检视实物")
        self.learn("seen:"+key,"player",self.name(who)+"当面辨认")
        self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":witness["yes"]})
        return witness["yes"],"success"

    def witness_notes(self):
        notes = []
        for key,entries in self.state.get("attestations",{}).items():
            exhibit = self.seed["exhibits"][key]
            for who,observation in entries.items():
                scene = self.seed["locations"][observation["place"]]["name"]
                site = self.seed.get("landmarks",{}).get(observation.get("site"))
                if site:
                    scene += "的"+site["name"]
                text = self.name(who)+"在"+scene+"当面辨认过"+exhibit["label"]+"。"
                if observation.get("handoff"):
                    text += self.name(who)+"还见证了这次移交。"
                notes.append({"id":key+"/"+who,"text":text})
        return notes

    def leave_observers(self):
        for entries in self.state.get("attestations",{}).values():
            for observation in entries.values():
                if "handoff" not in observation:
                    observation["departed"] = True

    def observed_fact(self, who, key, original):
        return self.state.get("annotations",{}).get(who,{}).get(key,{}).get("text",original)

    def record_dialogue(self, speaker_id: str, text: str, witnesses: list, *, addressed_to=None,
                        addressed_as="当面听到", private=False) -> None:
        for who in set(witnesses).intersection(self.present):
            record = {"speaker":"来访者" if speaker_id=="player" else self.name(speaker_id),
                      "text":text,"at":self.clock}
            if addressed_to:
                record["对谁说"] = self.name(addressed_to)
                record["听到方式"] = addressed_as if who==addressed_to else "旁听"
            if private:
                record["private"] = True
            self.state["memories"][who].append(record)

    def available_closings(self):
        return [row["terms"] for row in self.seed.get("appointment_actions",[])
                if self.matches(row["if"])]

    def matches(self, condition):
        """Predicates in a story file inspect the ledger, never the model's claims."""
        for kind, value in condition.items():
            if kind == "any":
                ok = any(self.matches(alternative) for alternative in value)
            elif kind == "all":
                ok = all(self.matches(requirement) for requirement in value)
            elif kind == "not":
                ok = not self.matches(value)
            elif kind == "agreed":
                ok = self.agreement_status(value) == "accepted"
            elif kind == "agreed_other_item":
                family = value.rsplit("/",1)[0]+"/"
                ok = any(key.startswith(family) and key!=value and self.agreement_status(key)=="accepted"
                         for key in self.state.get("agreements",{}))
            elif kind == "at":
                ok = self.location == value
            elif kind == "site":
                ok = self.state.get("site")==value
            elif kind == "with":
                ok = value in self.present
            elif kind == "with_all":
                ok = set(value).issubset(self.present)
            elif kind == "before":
                ok = self.clock < value
            elif kind == "after":
                ok = self.clock >= value
            elif kind == "holder":
                item, owner = value
                ok = self._holder(item) == owner
            elif kind == "holder_in":
                item, owners = value
                ok = self._holder(item) in owners
            elif kind == "examined_by":
                exhibit, person = value
                ok = person in self.state.get("attestations",{}).get(exhibit,{})
            elif kind == "relation":
                who, attribute, expected = value
                ok = self.state["relationships"].get(who,{}).get(attribute) == expected
            elif kind == "helped":
                ok = self.state["relationships"].get(value,{}).get("helped",False)
            elif kind == "knows":
                who, fact = value
                ok = self.knows(who, fact)
            elif kind == "flag":
                flag, expected = value
                ok = self.flags.get(flag, False) == expected
            else:
                raise ValueError(f"未知剧本条件 {kind}")
            if not ok:
                return False
        return True

    def _bind(self, template, item):
        if isinstance(template,dict):
            return {self._bind(k,item):self._bind(v,item) for k,v in template.items()}
        if isinstance(template,list):
            return [self._bind(v,item) for v in template]
        if isinstance(template,str):
            return item if template == "@item" else template.replace("/@item","/"+item).replace("{item}",self.state["items"][item]["name"])
        return template

    def enact(self, rule_id, item=None, *, agreement=None, words=None, ruling=None, at_deadline=False, from_probe=False):
        rule = self.seed.get("rules", {}).get(rule_id)
        if not rule:
            return "眼下没有可以照这个办法动用的东西。", "blocked"
        if rule.get("probe_only") and not from_probe:
            return "对方仍在等你亲自回应。", "blocked"
        if words:
            for method in rule.get("declined_methods", ()):
                if declares_rule(words, method["terms"]):
                    return method["text"], "blocked"
        if (rule.get("station_operator") and words and
                withheld_station_action(rule,self.seed["rules"],self.state["items"],words)):
            return "这次没有交货，东西仍在原处。","blocked"
        local = rule.get("local_intent", {})
        declaration = rule.get("declaration") or (local if local.get("otherwise") else None)
        if declaration and words is not None:
            if not matches_rule_intent(words, declaration):
                return declaration["otherwise"],"blocked"
            if declaration.get("request_to") and not requests_named_performer(words,declaration,self.seed["npcs"]):
                return declaration["otherwise"],"blocked"
        if rule.get("agreement_only") and (agreement not in self.seed.get("agreements",{})
                or self.seed["agreements"][agreement]["rule"] != rule_id or self.agreement_status(agreement) != "accepted"):
            return "这件事还得先当面谈妥。", "blocked"
        if rule.get("public_statement") and rule["speaker"] not in self.present:
            return "要开口的人还没到场。","blocked"
        if rule.get("accept_items"):
            if item not in rule["accept_items"]:
                return "要经手的是哪件货？东西还留在原处。","blocked"
            rule = self._bind(rule,item)
            rule_id = rule_id + "/" + item
        hand = rule.get("handover")
        if hand and words:
            offer = handover_address(self.seed["npcs"],words)
            if offer and (not offer[2] or offer[0]!=hand["to"]):
                return "这回没有把东西交到"+self.name(hand["to"])+"手里。","blocked"
        completed = self.state.setdefault("completed_rules", [])
        if rule_id in completed and not rule.get("repeatable"):
            return rule["already"], "already"
        for check in rule.get("requires", []):
            if not self.matches(check["if"]):
                if ruling is not None and check.get("hint"):
                    ruling["hint"] = check["hint"]
                return check["otherwise"], "blocked"
        deadline = self.seed.get("scenario",{}).get("deadline")
        duration = max(rule["minutes"],rule.get("arrival",{}).get("minutes",0))
        if not at_deadline and deadline is not None and self.clock + duration > deadline:
            return "照眼下的时间，来不及在收场前把这件事办完。", "blocked"
        if self.state["items"].keys() & rule.get("produce", {}).keys():
            return rule["already"], "already"
        if hand:
            previous_holder = self._holder(hand["item"])
            if hand["to"] not in self.present:
                return self.name(hand["to"])+"没在这里，东西还没交出去。","blocked"
            if previous_holder not in ("player",self.location):
                return "东西不在手边，这次没交成。","blocked"
        if rule.get("site"):
            site = rule["site"]
            guide = rule.get("speaker") if rule.get("guide") else None
            stay = rule.get("guide_stay",0)+rule["minutes"] if guide in self.present else 0
            sign = self.reach_landmark(site,guide=guide,stay=stay)
            if self.state.get("site")!=site:
                return sign or "还没到能动手的地方。","blocked"
        witnesses = [who for who in self.present if who in rule.get("witnesses",[])]
        for item, data in rule.get("produce", {}).items():
            self.state["items"][item] = deepcopy(data)
        for item, holder in rule.get("transfer", {}).items():
            self._give(item, holder)
        arrival = rule.get("arrival")
        if arrival:
            self.state.setdefault("pending_arrivals",{})[rule_id] = {
                "at":self.clock+arrival["minutes"], "effect":deepcopy(arrival)}
        if rule.get("receipt"):
            receipts = self.state.setdefault("receipts",{})
            for transferred in rule.get("transfer",{}):
                receipts[transferred] = {"item":transferred,"at":self.clock,"text":rule["receipt"]}
                fact = "receipt:"+rule_id+"/"+transferred
                self.testimony_fact(fact,rule.get("report_text",rule["receipt"]),"player","亲历交接")
                if hand and transferred==hand["item"] and self._holder(transferred)==hand["to"]:
                    self.state["facts"][fact]["handover"] = {
                        "place":self.location,"at":self.clock,"previous_holder":previous_holder,"recipient":hand["to"]}
                    self.learn(fact,hand["to"],"当面接手")
                    for who in witnesses:
                        if who!=hand["to"]:
                            self.learn(fact,who,"在场见到交接")
        for item, inscription in rule.get("issue",{}).items():
            key = rule_id+"/"+item
            self.state.setdefault("receipts",{})[key] = {"item":key,"at":self.clock,"text":inscription}
            self.testimony_fact("issued:"+key,inscription,"player","当面取到登记凭据")
        for who, fact, source in rule.get("learn", []):
            self.learn(fact, who, source)
        self.flags.update(rule.get("set", {}))
        if rule.get("clear_site"):
            self.state.pop("site",None)
        if rule.get("relocate"):
            self.state.setdefault("relocations",{}).update(rule["relocate"])
        for who in rule.get("help", []):
            self.state["relationships"][who]["helped"] = True
        if rule_id not in completed:
            completed.append(rule_id)
        view = next((row for row in rule.get("views",[]) if self.matches(row["if"])),rule)
        result_text = view["text"]
        if rule.get("public_statement"):
            speaker = rule["speaker"]
            for fact in view.get("public_statement",rule["public_statement"]):
                if self.knows(speaker,fact):
                    for who in set(self.present+["player"])-{speaker}:
                        self.learn(fact,who,"听"+self.name(speaker)+"当众说明")
        for who in witnesses:
            self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":result_text})
        for key, deal in self.seed.get("agreements", {}).items():
            status = self.agreement_status(key)
            committed = status=="accepted" or status=="offered" and deal.get("accept_by_performance")
            if deal["rule"]+("/"+deal["item"] if deal.get("item") else "")==rule_id and committed:
                if arrival:
                    self.state["pending_arrivals"][rule_id]["agreement"] = key
                self.state["agreements"][key] = {"status":"in_transit" if arrival else "settled","at":self.clock}
        return result_text, "success"

    def visible_changes(self):
        """Small authoritative projection used to attribute changes to the turn that caused them."""
        return {
            "time":self.clock, "place":self.location,"site":self.state.get("site"),"people":self.positions(),
            "holders":{k:v["holder"] for k,v in self.state["items"].items()},
            "knowledge":{k:sorted(f["sources"]) for k,f in self.state["facts"].items()},
            "relationships":deepcopy(self.state["relationships"]), "flags":deepcopy(self.flags),
            "annotations":deepcopy(self.state.get("annotations",{})),
            "agreements":deepcopy(self.state.get("agreements",{})), "loans":deepcopy(self.state.get("loans",{})),
            "meetings":deepcopy(self.state.get("meetings",{})), "site_visits":deepcopy(self.state.get("site_visits",{})),
            "sightings":deepcopy(self.state.get("sightings",{})),
            "attestations":deepcopy(self.state.get("attestations",{})),
            "receipts":deepcopy(self.state.get("receipts",{})),
            "note_routes":deepcopy(self.state.get("note_routes",{})),
            "events":len(self.state["events"]),
            "receipt_collectors":deepcopy(self.state.get("receipt_collectors",{})),
            "pending_arrivals":deepcopy(self.state.get("pending_arrivals",{})),
        }

    def trace_turn(self, turn, before, proposal, ruling):
        after = self.visible_changes()
        delta = {}
        for field, previous in before.items():
            current = after[field]
            if current == previous:
                continue
            if isinstance(current,dict):
                delta[field] = {k:{"from":previous.get(k),"to":current.get(k)}
                                for k in previous.keys() | current.keys() if previous.get(k) != current.get(k)}
            elif field == "events":
                delta[field] = self.state["events"][previous:current]
            else:
                delta[field] = {"from":previous,"to":current}
        self.state.setdefault("turn_log",[]).append({"turn":turn,"intent":deepcopy(proposal),
            "outcome":ruling["outcome"],"interrupted":bool(ruling.get("interrupted")),
            "finished":ruling["finished"],"changes":delta})


    def known_account(self, key):
        for row in self.seed.get("accounts",{}).get(key,[]):
            if self.matches(row.get("if",{})):
                return row["text"]
        return ""

    def epilogues(self, *, afterward=False):
        lines = [row["text"] for row in self.seed.get("epilogues",[])
                 if bool(row.get("afterward"))==afterward and self.matches(row["if"])]
        return lines if afterward else [*lines,*note_relay.closing(self)]

    def loan(self, proposal, words):
        item,who = proposal.get("item"),proposal.get("target")
        stock = self.seed.get("loans",{}).get(item)
        if not stock or who not in self.present:
            return "这笔借用得把东西和接手的人当面点清。","blocked"
        reclaim = proposal["action"]=="reclaim"
        verbs = ["要回","取回","讨回","还给我"] if reclaim else ["借给","借你","借他","借她","借"]
        if not declares_rule(words,[verbs]):
            return "东西还在原处。等你确认要借出或拿回，再办这笔。","blocked"
        current = self.state.setdefault("loans",{})
        if reclaim:
            if current.get(item) != who or self._holder(item) != who:
                return self.name(who)+"手里没有从你这儿借的这件东西。","blocked"
            self._give(item,"player")
            del current[item]
            line=self.name(who)+"把"+self.state["items"][item]["name"]+"还到了你手里。"
        else:
            if self._holder(item) != "player":
                return ("东西还借在"+self.name(who)+"手上。","already") if current.get(item)==who and self._holder(item)==who else ("这件东西没在你手上。","blocked")
            request = stock.get("requests",{}).get(who)
            trial = self.seed.get("rules",{}).get(proposal.get("trial"),{})
            if trial.get("trial",{}).get("speaker")==who and trial.get("transfer",{}).get(item)==who:
                request = proposal["trial"]
            if request and request not in self.state.get("completed_rules",[]):
                line,outcome=self.enact(request)
                if outcome!="success":
                    return line,outcome
            else:
                self._give(item,who)
                line=self.name(who)+"接过"+self.state["items"][item]["name"]+"。“先借我用。你要拿回，就来找我。”"
            current[item]=who
        memory = {"speaker":"亲历","at":self.clock,"text":line}
        if not self.state["memories"][who] or self.state["memories"][who][-1]!=memory:
            self.state["memories"][who].append(memory)
        return line,"success"

    def escort_positions(self, scheduled):
        for who,visit in self.state.get("escorts",{}).items():
            if self.clock < visit["until"] and scheduled.get(who) == visit["home"]:
                scheduled[who] = visit["at"]
        return meetings.positions(self,scheduled)

    def invitation(self, proposal):
        who = proposal.get("target")
        dest = proposal.get("trip")
        route = self.seed.get("companions",{}).get(who,{}).get(dest)
        if who not in self.present:
            return None, "你开口的地方没有这位同行人。"
        if dest is None and not route and self.seed.get("companions",{}).get(who):
            return None, self.name(who)+"问：“你打算往哪儿走？”"
        refusal = self.seed["npcs"][who].get("decline_trip", self.name(who)+"听了邀请，仍留在原地。")
        if route:
            refusal = next((check["otherwise"] for check in route.get("requires",[])
                            if not self.matches(check["if"])), None)
            if not refusal and proposal.get("with_load"):
                refusal = self.name(who)+"摇头。“我可以陪你走这段路。货怎么交运，得另说。”"
        if refusal:
            self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":refusal})
            return None, refusal
        return route, route["yes"]

    def arrive_with(self, who, home, route, beats):
        self.state.setdefault("escorts",{})[who] = {"at":self.location,"until":self.clock+route["stay"],"home":home}
        beats.append(route["arrival"])
        self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":route["arrival"]})
        observation = route.get("observation")
        if observation and who in self.present and self.matches(observation.get("if",{})):
            key = "trip:"+who+"/"+self.location
            self.testimony_fact(key,observation["text"],who,"同行抵达时亲见")
            self.learn(key,"player","与"+self.name(who)+"同行时亲见")
            beats.append(observation["text"])
            self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":observation["text"]})
        note_relay.encounter(self,beats)

    def agreement_status(self, key):
        entry = self.state.get("agreements", {}).get(key, {})
        status = entry.get("status")
        deadline = self.seed["agreements"][key].get("expires")
        if status in ("offered", "accepted") and deadline is not None and self.clock >= deadline:
            return "expired"
        return status

    def agreement_notes(self, who=None):
        labels = {"offered":"等你答复", "accepted":"已说定", "settled":"已兑现", "in_transit":"已交运，待回单",
                  "declined":"已辞谢", "expired":"已过时", "unfulfilled":"未兑现"}
        receipts = (self.state.get("ending") or {}).get("receipts",[])
        closed = {r["agreement"]:r for r in receipts if r.get("agreement")}
        notes = []
        for key,deal in self.seed.get("agreements",{}).items():
            status = self.agreement_status(key)
            if not status or (who and who!=deal["speaker"]):
                continue
            note = {"id":key,"text":deal["terms"],"status":labels[status]}
            if key in closed:
                note["followup"] = closed[key]["source"]+" · "+closed[key]["text"]
            notes.append(note)
        return notes

    def closing_agreements(self, *, on_road=False):
        lines = []
        for key, deal in self.seed.get("agreements",{}).items():
            if deal.get("at_close") and self.agreement_status(key)=="accepted":
                if on_road:
                    self.state["agreements"][key]={"status":"unfulfilled","at":self.clock}
                    continue
                line,outcome = self.enact(deal["rule"],deal.get("item"),agreement=key)
                if outcome=="success":
                    lines.append(line)
                else:
                    self.state["agreements"][key]={"status":"unfulfilled","at":self.clock}
        return lines

    def negotiate(self, proposal, words="", *, authorization=None):
        key = proposal.get("agreement")
        deal = self.seed.get("agreements",{}).get(key)
        mode = proposal.get("mode")
        if not deal or deal["speaker"] not in self.present or proposal.get("target") not in (None,deal["speaker"]):
            return "要谈这件事，得找当事人当面开口。", "blocked"
        who = deal["speaker"]
        status = self.agreement_status(key)
        deadline = deal.get("expires")
        if status == "unfulfilled":
            return "说定的时刻已经过去，这件事没办。","missed"
        if status == "settled":
            return self.seed["rules"][deal["rule"]]["already"], "already"
        if deadline is not None and self.clock >= deadline:
            return deal.get("late",self.name(who)+"看了一眼时辰。“现在应你也来不及。这笔没办成。”"), "missed"
        if mode == "request":
            close = deal.get("at_close")
            if not close:
                return "这件事得先把条件说明白。","blocked"
            for check in close.get("requires",[]):
                if not self.matches(check["if"]):
                    return check["otherwise"],"blocked"
            for fact,terms in close.get("receipt_of",{}).items():
                if self.knows("player",fact) and any(term in words for term in terms):
                    self.learn(fact,who,"玩家当面交代")
            if status == "accepted":
                return deal["terms"],"already"
            self.state.setdefault("agreements",{})[key]={"status":"accepted","at":self.clock}
            self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":deal["accept"]})
            return deal["accept"],"success"
        if mode == "recall":
            if not status:
                return self.name(who)+"没跟你谈过这笔约。", "blocked"
            note = next(note for note in self.agreement_notes() if note["id"] == key)
            return note["status"]+"。"+note["text"], "success"
        if mode == "decline" and status in ("accepted","offered"):
            new, line = "declined", self.name(who)+"点点头。这件事就此作罢。"
        elif mode == "offer" and deal.get("on_request") and not status:
            new, line = "accepted", deal["accept"]
        elif mode == "accept" and status == "offered":
            new, line = "accepted", deal["accept"]
        elif mode == "settle" and status == "accepted":
            source = words if authorization is None else authorization
            if deal.get("settle_with") and not declares_rule(source,deal["settle_with"]):
                return deal["terms"], "blocked"
            line, outcome = self.enact(deal["rule"], deal.get("item"), agreement=key, words=source)
            if outcome != "success":
                return line, outcome
            new = self.agreement_status(key)
        elif status == "accepted":
            return "这笔已经说定。"+deal["terms"], "success"
        elif mode != "offer" or deal.get("at_close"):
            return self.name(who)+"还没跟你说定这件事。", "blocked"
        else:
            new = "offered"
            line = next((row["text"] for row in deal.get("quotes",[]) if self.matches(row["if"])),deal["quote"])
        entries = self.state.setdefault("agreements",{})
        entries[key] = {"status":new,"at":self.clock}
        if new == "accepted" and deal.get("paid") and self.matches(deal["paid"]):
            paid_line,outcome = self.enact(deal["rule"],deal.get("item"),agreement=key)
            if outcome == "success":
                return paid_line,outcome
        if status != new:
            self.state["memories"][who].append({"speaker":"亲历","text":line,"at":self.clock})
        return line, "success"

    def receive_confidence(self, who, fact, words):
        if not any(request in words for request in ("保密","别告诉","别跟别人","先别说","只在我们之间")):
            return None
        reply = self.seed.get("confidences",{}).get(who,{}).get(fact)
        if reply and who in self.present and self.knows("player",fact):
            self.learn(fact,who,"玩家私下告知")
            self.state["memories"][who].append({"speaker":"亲历","at":self.clock,"text":reply,"private":True})
            return reply
        return None

    def wait_passage(self, start, interrupted):
        elapsed = self.clock - start
        hours,minutes = divmod(elapsed,60)
        span = (f"{hours}小时" if hours else "") + (f"{minutes}分钟" if minutes else "")
        return "你在"+self.location_name()+"等了"+span+("。等候被眼前的动静打断。" if interrupted else "。")

    def available_work(self, who):
        return [r["offer"] for r in self.seed.get("rules",{}).values() if r.get("speaker")==who
                and r.get("offer") and all(self.matches(check["if"]) for check in r.get("requires",[]))]

    def write_personal_note(self, content, **details):
        paper = next((key for key in self.seed.get("stationery",[]) if self._holder(key)=="player"),None)
        if not paper:
            return "摸了摸口袋，没有可以下笔的空纸。", "blocked"
        self._give(paper,"used")
        self.state["items"]["note_"+paper] = {"name":"手写便条","holder":"player","portable":True,
                                               "written":content,"author":"player",**details}
        return "纸上留下了这句话：“"+content+"”","success"

    def written_action(self, proposal, words):
        """Personal notes are portable player claims, never a source of authored truth."""
        action = proposal["action"]
        who = proposal.get("target")
        if action == "issue_pickup_receipt":
            return pickup_receipt.issue(self,proposal,proposal.get("_rule_text",words))
        if action == "entrust_note":
            return note_relay.accept(self,proposal,words)
        if action in ("deposit_note","recover_note"):
            return document_custody.change_holder(self,proposal,words)
        if action == "sign_handover":
            return receipt_signature.sign(self,proposal,proposal.get("_rule_text",words))
        if action == "write_note":
            content = proposal.get("statement")
            if not isinstance(content,str) or not 1 <= len(content.strip()) <= 160 or content not in words:
                return "纸角已经压平。要在上面留下哪句原话？", "blocked"
            return self.write_personal_note(content)

        key = proposal.get("item")
        if key is None:
            notes = [k for k,v in self.state["items"].items() if v.get("written") and v["holder"]=="player"]
            key = notes[0] if len(notes)==1 else None
        note = self.state["items"].get(key,{})
        if not note.get("written"):
            note = {}
        if action == "read_note":
            if not note or note["holder"] not in ("player",self.location):
                return "你手边没有那张便条。","blocked"
            label = note["name"] if note.get("copied_from") or note.get("signed_fact") else "自己的便条"
            return label+"上写着：“"+note["written"]+"”","success"
        if action == "recall_note":
            if who not in self.present:
                return "要问的人没在跟前。","blocked"
            seen = [m for m in self.state["memories"][who] if m.get("note")]
            if proposal.get("note_type")=="pickup":
                seen = [m for m in seen if self.state["items"].get(m["note"],{}).get("pickup")]
                if not seen:
                    return self.name(who)+"摇头。“我没收过你留的取物收据。”","unconfirmed"
                return self.name(who)+"把先前那张取物收据上的字念给你听：“"+seen[-1]["text"]+"”","success"
            if not seen:
                return self.name(who)+"摇头。“你还没给我看过什么字条。”","unconfirmed"
            return self.name(who)+"复述了纸上的字：“" + seen[-1]["text"] + "”","success"
        if not note or self._holder(key)!="player" or who not in self.present:
            return "便条得在你手上，收条的人也得在场。","blocked"
        self._give(key,who)
        if note.get("copied_from"):
            self.testimony_fact("copy:"+key,note["written"],who,"收到抄件后读到")
            self.state["memories"][who].append({"at":self.clock,"note":key,"speaker":"来访者交来抄件","text":note["written"]})
            return self.name(who)+"接过"+note["name"]+"，把纸上的字读了一遍。","success"
        self.state["memories"][who].append({"at":self.clock,"note":key,"speaker":"玩家留字","text":note["written"]})
        return self.name(who)+"把便条折进袖口。上面只写着你交给这个人的话。","success"

    def hear_testimony(self, fact, who, line):
        source = self.name(who)+"当面答复"
        if isinstance(line,str):
            self.learn(fact,"player",source)
            return line
        # A statement may disclose only part of the witness's underlying knowledge.
        key = "testimony:"+line["excerpt"]
        self.state["facts"].setdefault(key,{"text":line["note"],"truth":"证词","sources":{}})
        self.learn(key,who,"本人所知")
        self.learn(key,"player",source)
        return line["says"]

    def topical_reply(self, who, words, group_id=None):
        """Answer each identified part with just that witness's admissible testimony."""
        if who not in self.present:
            return None
        for place, route in self.seed.get("companions",{}).get(who,{}).items():
            obs = route.get("observation",{})
            if (self.knows(who,"trip:"+who+"/"+place) and obs.get("recall")
                    and mentions_topic(words,obs["recall"])):
                return self.name(who)+"说：“"+obs["testimony"]+"”"
        supplementary = []
        for limit in self.seed.get("witness_limits",{}).values():
            if who == limit["speaker"] and mentions_witness_limit(words, limit):
                if not limit.get("append"):
                    return limit["text"]
                supplementary.append(limit["text"])
        group = next((g for g in self.seed.get("question_groups",[]) if g["id"]==group_id),{})
        opening = group.get("comparison",{}).get(who)
        lines = [opening] if opening and any(t in words for t in group.get("priority_terms",[])) else []
        for fact,topic in self.seed.get("questions",{}).items():
            if fact not in group.get("topics",[]) and not mentions_topic(words,topic):
                continue
            known_line = next((row["text"] for row in topic.get("testimony_views",{}).get(who,[])
                               if self.matches(row["if"]) and
                               (not row.get("when_words") or any(t in words for t in row["when_words"]))),
                              topic["testimony"].get(who))
            if known_line and self.knows(who,fact):
                lines.append(self.hear_testimony(fact,who,known_line))
            elif who in topic.get("unknown",{}):
                lines.append(topic["unknown"][who])
        replies = []
        spoken = []
        for line in lines:
            if "“" in line and not line.startswith("“"):
                if spoken:
                    replies.append(self.name(who)+"说：“"+"".join(spoken)+"”")
                    spoken = []
                replies.append(line)
            else:
                spoken.append(line.strip("“”"))
        if spoken:
            replies.append(self.name(who)+"说：“"+"".join(spoken)+"”")
        return "\n".join(dict.fromkeys([*replies,*supplementary])) or None

    def fold(self, proposal, text):
        material = proposal.get("item")
        stock = self.seed.get("foldable",{}).get(material)
        if not stock or self._holder(material)!="player":
            return "折纸要用一张手边能拿走的纸。", "blocked"
        name = proposal.get("design")
        if not isinstance(name,str) or not 1 <= len(name) <= 12 or name not in text:
            return "纸可以折。你想把它叠成什么样子？","blocked"
        key = "folded_" + material
        self._give(material,"used")
        self.state["items"][key] = {"name":"折纸·"+name,"holder":"player","portable":True,
                                    "made_from":material,"design":name}
        return stock["name"]+"对折出一道硬边，再撑开，手里多了个纸做的"+name+"。","success"

    def reach_landmark(self, landmark, *, guide=None, stay=0):
        site = self.seed.get("landmarks",{}).get(landmark,{})
        for check in site.get("requires",[]):
            if not self.matches(check["if"]):
                return check["otherwise"]
        if site.get("region")!=self.location:
            return None
        if guide and stay:
            self.state.setdefault("site_visits",{})[guide] = {
                "region":self.location,"site":landmark,"until":self.clock+stay}
        self.state["site"] = landmark
        for entries in self.state.get("attestations",{}).values():
            for who, observation in entries.items():
                if who not in self.present and "handoff" not in observation:
                    observation["departed"] = True
        for view in site.get("views",[]):
            if self.matches(view["if"]):
                return view["text"]
        return site["arrival"]

    def location_name(self):
        place = self.seed["locations"][self.location]["name"]
        site = self.seed.get("landmarks",{}).get(self.state.get("site"),{})
        return place+" · "+site["name"] if site.get("region")==self.location else place

    def approach_item(self, item):
        for entry in self.seed.get("item_sites",[]):
            if entry["item"]==item and self._holder(item)==entry["holder"] and self.state.get("site")!=entry["site"]:
                return self.reach_landmark(entry["site"]) or ""
        return ""
