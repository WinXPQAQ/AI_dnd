"""Run a story described by locations, facts, affordances and a timed settlement."""
from copy import deepcopy

import adventure_combat
from intent import accompanies_carrier, declared_destination, inspect_receipts, matches_rule_intent, ritual_utterance, shore_departure
import desk_visit
import scene_observation
import vehicle_encounter
import meetings
import note_relay
from world_ledger import WorldLedger
import companion_offer
import social_probe


class ScenarioWorld(WorldLedger):
    @classmethod
    def new(cls, seed, pc):
        story = seed["scenario"]
        people = seed["npcs"]
        state = {
            "version":1, "story":seed["world_meta"]["campaign_id"], "clock":story["start"],
            "location":story["location"], "items":deepcopy(seed["special_items"]),
            "facts":{}, "flags":{}, "events":[], "ending":None, "completed_rules":[],
            "memories":{p:[] for p in people}, "relationships":{p:{"helped":False} for p in people},
        }
        world = cls(seed,pc,state)
        world.seed_initial_facts(story["start"])
        adventure_combat.initialize(world)
        return world

    @classmethod
    def from_dict(cls, data, seed, pc):
        if data.get("version") != 1 or data.get("story") != seed["world_meta"]["campaign_id"]:
            raise ValueError("存档与剧本不符")
        world = cls(seed,pc,deepcopy(data))
        world.seed_initial_facts(seed["scenario"]["start"])
        adventure_combat.initialize(world)
        world.restore_delivery_places()
        if world.state.get("ending") and not world.state.get("settled"):
            world.settle()
        return world

    def restore_delivery_places(self):
        """Earlier transfers used the player's location, even when a courier delivered elsewhere."""
        for fact,receipt in self.state.get("arrival_receipts",{}).items():
            item = receipt.get("item")
            place = receipt.get("place")
            if not item or place not in self.seed["locations"]:
                continue
            route = fact.removeprefix("arrival:").partition("/")[0]
            delivery = self.seed["rules"].get(route,{}).get("arrival",{})
            if not delivery:
                delivery = next((s for s in self.seed["scenario"].get("settlement",[])
                                 if s.get("receipt",{}).get("fact")==fact),{})
            moves = delivery.get("transfer",{})
            holder = moves.get(item,moves.get("@item"))
            rows = [row for row in self.state["items"].get(item,{}).get("transfers",[])
                    if row.get("to")==holder and row.get("at")==receipt.get("at")]
            if len(rows)==1 and rows[0].get("place")!=place:
                rows[0].update(place=place,site=receipt.get("site"))

    def positions(self):
        return self.escort_positions({**{key:person["location"] for key,person in self.seed["npcs"].items()}, **self.state.get("relocations",{})})

    def name(self, who):
        if who == "player":
            return self.pc["name"]
        return self.seed["npcs"].get(who,{}).get("name",who)

    def facts_for(self, who):
        return [{"id":key,"text":self.observed_fact(who,key,value["text"]),"source":value["sources"][who]["source"]}
                for key,value in self.state["facts"].items() if who in value["sources"]]

    def time_limit(self):
        landing = self.state.get("follow_through")
        return landing["until"] if landing else self.seed["scenario"]["deadline"]

    def deadline_choice(self):
        story = self.seed["scenario"]
        if self.clock >= story["deadline"] and not self.state["ending"]:
            return story.get("deadline_choice")
        return None

    def deadline_proposal(self, text):
        scene = self.deadline_choice()
        if scene is None:
            return None
        words = text.strip().rstrip("。！？!?")
        choice = next((key for key, option in scene["choices"].items()
                       if words in (option["label"], *option.get("aliases", ()))), None)
        if choice is None:
            choice = next((key for key, option in scene["choices"].items()
                           if option.get("local_intent") and matches_rule_intent(text, option["local_intent"])), None)
        return {"action": "deadline_choice", "choice": choice}

    def deadline_options(self):
        scene = self.deadline_choice()
        for key, option in scene["choices"].items():
            if self.matches(option.get("if", {})) and self.matches(option.get("visible_if", {})):
                yield key, option

    def spoken_proposal(self, text):
        for key, rule in self.seed["rules"].items():
            local = rule.get("local_intent", {})
            if rule.get("spoken_default") and local.get("at") == self.location and matches_rule_intent(text, local):
                labels = {key: place["name"] for key, place in self.seed["locations"].items()}
                if declared_destination(text, labels) in (None, self.location):
                    return {"action": "story_rule", "rule": key}
        return None

    def _passage_to(self, destination):
        ends = {self.location, destination}
        return next((row for row in self.seed.get("passages", []) if ends == set(row["ends"])), None)

    def travel_minutes(self, destination):
        edge = self._passage_to(destination)
        return edge["minutes"] if edge else self.seed["scenario"]["travel"]

    def carried_comparison(self, item):
        rule = self.seed.get("special_items", {}).get(item, {}).get("show_rule")
        if rule and self.seed["rules"][rule]["speaker"] in self.present:
            return rule
        return None

    def _crossing_blocker(self, passage):
        if passage is None:
            return None
        return next((check for check in passage["requires"] if not self.matches(check["if"])), None)

    def _time_view(self):
        day, minute = divmod(self.clock, 1440)
        story = self.seed["scenario"]
        phase = next(row for row in reversed(story["phases"]) if row["at"] <= self.clock)
        return {"phase": phase["name"], "day": day + 1, "minute": minute,
                "weather": phase.get("weather", story.get("weather", "")),
                "time": f"{phase['name']} · {minute // 60:02d}:{minute % 60:02d}"}

    def _appointment(self):
        story = self.seed["scenario"]
        stage = self.state.get("follow_through")
        if not stage:
            return story["appointment"]
        landing = story["follow_through"]
        appointment = landing["appointment"]
        desk = landing.get("receipt_desk")
        if desk:
            records = dict(self._desk_receipts(desk))
            reviewed = (all(fact + "/register" in stage["checked"] for fact in records) if records
                        else stage.get("reviewed_empty_register"))
            if reviewed:
                return {**appointment, "reviewed": True}
        return appointment

    def _landing_shortcut_reply(self, who, words):
        if not self.state.get("follow_through") or who not in self.present:
            return None
        scene = self.seed.get("scene_actions", {}).get(self.location, {})
        topic = scene.get("talk", {}).get(who, {})
        if topic.get("question") == words and topic.get("landing_replies"):
            stage = "reviewed" if self._appointment().get("reviewed") else "unreviewed"
            return topic["landing_replies"].get(stage)
        return None

    def player_view(self):
        seed = self.seed
        place = seed["locations"][self.location]
        deadline_choice = self.deadline_choice()
        ended = bool(self.state["ending"])
        signal = next((row["signal"] for row in reversed(seed["scenario"].get("typhoon_signals", ()))
                       if row["at"] <= self.clock), None)
        dossier = seed.get("dossier")
        probe = social_probe.player_view(self)
        return {
            "title":seed["world_meta"]["title"], **self._time_view(),
            **({"typhoon_signal": signal} if signal is not None else {}),
            **({"dossier": [{"id": row["id"], "text": row["text"]} for row in dossier]}
               if dossier is not None else {}),
            **({"probe": probe} if probe is not None else {}),
            **({"combat": adventure_combat.player_view(self)} if "combat" in seed else {}),
            **({"remaining_minutes": max(0, self.time_limit() - self.clock)}
               if "deadline_choice" in seed["scenario"] and not ended else {}),
            **({"deadline_choice": {"label": deadline_choice["label"], "prompt": deadline_choice["prompt"]}}
               if deadline_choice else {}),
            "appointment":None if ended or deadline_choice else self._appointment(),
            "location":{"id":self.location,"name":self.location_name(),"connections":[
                {"id":k,"name":seed["locations"][k]["name"]} for k in place["connections"]
                if not deadline_choice and self._crossing_blocker(self._passage_to(k)) is None]},
            "npcs":[self._public_npc(k) for k in self.present],
            "meetings":meetings.notes(self), "witnesses":self.witness_notes(), "receipts":list(self.state.get("receipts",{}).values()), "agreements":self.agreement_notes(), "inventory":self.inventory_view(),
            "clues":self.facts_for("player"), "finished":ended,
            "ending":deepcopy(self.state["ending"]),
        }

    def _public_npc(self, who):
        npc = self.seed["npcs"][who]
        view = {"id": who, "name": npc["name"]}
        if npc.get("suspicion_track"):
            value = self.flags.get(npc["suspicion_flag"], 0)
            view["suspicion"] = value if type(value) is int and value in (0, 1, 2) else 0
        return view

    def dm_view(self):
        desk = self.seed["scenario"].get("follow_through",{}).get("receipt_desk")
        return {"player":self.player_view(), "vehicles":self.seed.get("vehicles",{}), "cargo_holds":self.seed.get("cargo_holds",{}), "closing_terms":self.available_closings(), "scene_observations":self.seed.get("scene_observations",{}),
                "receipt_desk":desk if self.state.get("follow_through") else None, "meeting_hours":self.seed.get("meeting_hours",{}), "reading_groups":self.seed.get("reading_groups",[]), "question_groups":self.seed.get("question_groups",[]), "signal_topics":self.seed.get("signal_topics",{}), "departures":self.recent_departures(), "public_departures":self.seed.get("public_departures",[]), "questions":self.seed.get("questions",{}), "passenger_service":self.seed.get("passenger_service"), "agreements":self.seed.get("agreements",{}), "exhibits":self.seed.get("exhibits",{}), "companions":self.seed.get("companions",{}), "time_phrases":self.seed.get("time_phrases",{}), "errands":self.seed.get("errands",[]), "loans":self.seed.get("loans",{}),"scenario":True,"place_aliases":self.seed.get("place_aliases",{}),"landmarks":self.seed.get("landmarks",{}),"passages":self.seed.get("passages",[]),"foldable":self.seed.get("foldable",{}), "rules":self.seed["rules"],
                "witness_limits":self.seed.get("witness_limits",{}),
                "locations":{k:v["name"] for k,v in self.seed["locations"].items()},
                "characters":{k:{"name":v["name"],"aliases":v.get("aliases",[]),"place":self.positions()[k]} for k,v in self.seed["npcs"].items()},
                "items":self.state["items"],"facts":self.state["facts"]}

    def npc_view(self, who):
        place_id = self.positions()[who]
        place = self.seed["locations"].get(place_id, {})
        time = self._time_view()
        view = {
            "name": self.name(who),
            "voice": self.seed["npcs"][who]["voice"],
            "current_location": place.get("name"),
            "current_phase": time["phase"],
            "current_time": self.clock,
            "current_time_label": time["time"] if time["day"] == 1 else f"第{time['day']}天 · {time['time']}",
            "known_cast_and_places": list(self.seed.get("npc_public_anchors", ())),
            "allowed_facts": self.facts_for(who),
            "available_work": self.available_work(who),
            "agreements": self.agreement_notes(who),
            "memory": self.state["memories"][who][-14:],
            "relationship": self.state["relationships"][who],
        }
        timing = self.seed.get("npc_clock_context")
        if timing and self.clock >= self.seed["scenario"]["deadline"]:
            landed_here = (place_id == timing["landed_place"] and self.state.get("departed_at") is not None
                           and self.state.get("settled"))
            view["current_stage"] = timing["landed"] if landed_here else timing["after_cutoff"]
        return view

    def _description_view(self):
        place = self.seed["locations"][self.location]
        return next((row for row in place.get("views", ()) if self.matches(row["if"])),
                    {"text": place.get("arrival", ""), "observe": place.get("observe", ())})

    @staticmethod
    def _plain_description(beats):
        if isinstance(beats, str):
            return beats
        return "\n\n".join(beat if isinstance(beat, str) else f'“{beat["text"]}”' for beat in beats)

    def observed_scene_text(self):
        view = self._description_view()
        if any(not self.knows("player", fact) for fact in view.get("observe", ())):
            return ""
        return self._plain_description(view["text"])

    def description_beats(self):
        view = self._description_view()
        for fact in view.get("observe", ()):
            self.learn(fact, "player", "在" + self.location_name() + "亲眼观察")
        text = view["text"]
        beats = [text] if isinstance(text, str) else list(text)
        things = [v["name"] for v in self.state["items"].values() if v["holder"] == self.location]
        if things:
            detail = "眼前放着" + "、".join(things) + "。"
            if beats and isinstance(beats[-1], str):
                beats[-1] += detail
            else:
                beats.append(detail)
        return beats

    def description(self):
        return self._plain_description(self.description_beats())

    def settle(self, *, register=False):
        if self.state.get("settled"):
            return
        for effect in self.seed["scenario"].get("settlement",[]):
            if self.matches(effect.get("if",{})):
                self.state.setdefault("relocations",{}).update(effect.get("relocate",{}))
                self.flags.update(effect.get("set",{}))
                if effect.get("move_player"):
                    self.leave_observers()
                    self.state.pop("site",None)
                    self.state["location"] = effect["move_player"]
                for item,recipient in effect.get("transfer",{}).items():
                    receipt = effect.get("receipt")
                    where = (receipt["place"],receipt.get("site")) if receipt else None
                    self._give(item,recipient,where=where)
                    if register and receipt:
                        fact = receipt["fact"]
                        witness = receipt["speaker"]
                        self.testimony_fact(fact,receipt["text"],witness,"亲手交付")
                        self.state.setdefault("arrival_receipts",{})[fact] = {
                            "at":self.clock,"item":item,"place":receipt["place"],"speaker":witness,
                            "at_close":False}
                        self.state["memories"][witness].append({"speaker":"亲历","at":self.clock,"text":receipt["text"]})
        self.state["settled"] = True

    def _complete_arrival(self, key, beats, on_road):
        pending = self.state["pending_arrivals"].pop(key)
        arrival = pending["effect"]
        self.state.setdefault("relocations",{}).update(arrival.get("relocate",{}))
        for item,holder in arrival.get("transfer",{}).items():
            self._give(item,holder,where=(arrival["place"],arrival.get("site")))
        traveler = arrival["speaker"]
        fact = "arrival:"+key
        self.testimony_fact(fact,arrival.get("result",arrival["text"]),traveler,"亲手交付")
        self.state.setdefault("arrival_receipts",{})[fact] = {
            "agreement":pending.get("agreement"),"at":self.clock,"place":arrival["place"],
            "item":key.partition("/")[2],"speaker":traveler,"at_close":arrival.get("receipt_at_close",False),
            "source":arrival.get("receipt_source","签收凭据"),
            "note":arrival.get("receipt_notes",{}).get(key.partition("/")[2],""),
            "handover":arrival.get("receipt_desk",{}).get("handover","")}
        self.state["memories"][traveler].append({"speaker":"亲历","at":self.clock,"text":arrival["text"]})
        if not on_road and self.location==arrival["place"]:
            self.confirm_delivery(fact,"在收件处亲眼看见")
            beats.append(arrival["text"])

    def confirm_delivery(self, fact, source):
        self.learn(fact,"player",source)
        receipt = self.state.get("arrival_receipts",{}).get(fact,{})
        agreement = receipt.get("agreement")
        if agreement and self.agreement_status(agreement)=="in_transit":
            self.state["agreements"][agreement] = {"status":"settled","at":receipt["at"],"confirmed_at":self.clock}

    def _desk_receipts(self, desk):
        records = dict(self.state.get("arrival_receipts", {}))
        for fact, entry in desk.get("entries", {}).items():
            witness = self.state["facts"].get(fact, {}).get("sources", {}).get(entry["speaker"])
            if witness:
                records[fact] = {**entry, "place": desk["place"], "at": witness["at"]}
        for fact, receipt in records.items():
            # Old saves from before the landing scene can contain a signed land receipt.
            rule, _, old_item = fact.removeprefix("arrival:").partition("/")
            route = self.seed["rules"].get(rule, {}).get("arrival", {})
            if receipt.get("place", route.get("place")) == desk["place"]:
                yield fact, {**receipt, "item": receipt.get("item", old_item),
                             "speaker": receipt.get("speaker", route.get("speaker"))}

    def inspect_receipts(self, proposal):
        stage = self.state.get("follow_through")
        desk = self.seed["scenario"].get("follow_through",{}).get("receipt_desk")
        if not stage or not desk or self.location != desk["place"]:
            return "手边没有这份交班簿。","blocked"
        who = proposal.get("target")
        if who and who not in self.present:
            return self.name(who)+"不在这里。桌上的交班簿可以查。","blocked"
        item = proposal.get("item")
        requested = set(proposal.get("items",[item] if item else []))
        if requested.difference(desk["items"]):
            return "这项不在交班簿的货目里。","blocked"
        lines = []
        for fact, receipt in self._desk_receipts(desk):
            if requested and receipt["item"] not in requested:
                continue
            if who and who != receipt["speaker"]:
                continue
            source = self.name(who)+"当面确认自己交的货" if who else desk["source"]
            self.confirm_delivery(fact,source)
            at = receipt["at"] % 1440
            time = f"{at//60:02d}:{at%60:02d}"
            finding = self.state["facts"][fact]["text"]
            line = f"{source}，{time}。{finding}"
            key = fact+"/"+(who or "register")
            stage["checked"][key] = line
            self.state.setdefault("receipts",{})[key] = {"item":key,"at":self.clock,"text":line}
            if who:
                memory = {"speaker":"亲历","at":self.clock,"text":"我当面向来访问件的人确认过："+finding}
                self.state["memories"][who].append(memory)
                if proposal.get("requested_mark") in desk.get("marks",{}):
                    line += desk["marks"][proposal["requested_mark"]]
                elif proposal.get("show_slip") and desk.get("filed_slip"):
                    line += desk["filed_slip"]
            lines.append(line)
        if lines:
            return "\n".join(lines),"success"
        if not who and not requested:
            stage["reviewed_empty_register"] = True
        return (self.name(who)+"摇头。“这笔我没有能给你看的签收联。你可以查交班簿。”" if who else desk["empty"]), "unconfirmed"

    def _advance(self, minutes, beats, destination=None, stop_at_meeting=False, shore_help=None):
        story = self.seed["scenario"]
        stop = min(self.clock + minutes, self.time_limit())
        arrives = destination is not None and self.clock+minutes<=self.time_limit()
        scheduled = [(row["at"],"event",row) for row in story["events"]]
        scheduled.extend((row["at"],"arrival",key) for key,row in self.state.get("pending_arrivals",{}).items())
        scheduled.extend((row["at"],"meeting",None) for row in self.state.get("meetings",{}).values())
        due = [entry for entry in scheduled if self.clock<entry[0]<=stop]
        for at,kind,event in sorted(due,key=lambda entry:entry[0]):
            note_relay.before(self,at,beats,observable=destination is None)
            self.state["clock"] = at
            on_road = destination is not None and (at<stop or not arrives)
            if arrives and at==stop:
                self.state["location"] = destination
            if kind=="meeting":
                sign = "" if on_road else meetings.encounter(self)
                if sign:
                    beats.append(sign)
                    if stop_at_meeting and at<stop:
                        note_relay.encounter(self,beats,observable=not on_road)
                        return True
                continue
            if kind=="arrival":
                self._complete_arrival(event,beats,on_road)
                continue
            self.state["events"].append(event["id"])
            if self.matches(event.get("if",{})):
                self.flags.update(event.get("set",{}))
                signals = event.get("signals")
                sign = event.get("text","") if signals is None else signals.get("en_route" if on_road else self.location,"")
                if sign:
                    self.remember_signal(event["id"],sign,"途中" if on_road else None)
                    beats.append(sign)
        note_relay.before(self,stop,beats,observable=destination is None)
        if arrives:
            self.state["location"] = destination
        self.state["clock"] = stop
        if shore_help and stop==shore_help["at"]:
            aid = shore_help["shore_help"]
            if aid["crew"] in self.present:
                beats.append(aid["response"])
                self.state["memories"][aid["crew"]].append({"at":stop,"speaker":"亲历","text":aid["response"]})
                self.state.setdefault("departure_help",{})[aid["crew"]] = {"at":stop,"place":self.location}
        note_relay.encounter(self,beats,observable=destination is None or arrives)
        if stop != self.time_limit() or self.state["ending"]:
            return False
        if self.state.get("follow_through"):
            self._finish()
            return False

        on_road = destination is not None and not arrives
        closing = self.closing_agreements(on_road=on_road)
        landing = story.get("follow_through")
        if landing:
            # The departure decision is complete. No late turn can change the load.
            self.state["departed_at"] = self.clock
            self.state["clock"] += landing["travel_minutes"]
        self.settle(register=bool(landing))
        note_relay.encounter(self,beats,observable=not on_road)
        if landing and not on_road and self.matches(landing["if"]):
            self.state["follow_through"] = {"until":self.clock+landing["window_minutes"],"checked":{}}
            beats.extend(closing)
            arrival = next((view["text"] for view in landing["views"] if self.matches(view["if"])),landing["text"])
            beats.append(arrival)
            return True
        scene = self.deadline_choice()
        if scene:
            beats.extend(closing)
            beats.append(scene["arrival"])
            return True
        self._finish(closing)
        return False

    def _finish(self, closing=()):
        story = self.seed["scenario"]
        ending = next(row for row in story["endings"] if self.matches(row.get("if",{})))
        follow = self.state.get("follow_through")
        lead = story["follow_through"].get("closing_text",ending["text"]) if follow else ending["text"]
        lines = [*closing, lead, *self.epilogues()]
        if follow and follow["checked"]:
            lines.extend(dict.fromkeys(follow["checked"].values()))
        afterword = [ending["afterward"]] if ending.get("afterward") else []
        afterword.extend(self.epilogues(afterward=True))
        receipts = [{"fact":fact,"text":self.state["facts"][fact]["text"],"source":record.get("source","次日交班的签收路单"),
                     "agreement":record.get("agreement")} for fact,record in self.state.get("arrival_receipts",{}).items()
                    if record["at_close"]]
        for receipt in receipts:
            record = self.state["arrival_receipts"][receipt["fact"]]
            collector = self.state.get("receipt_collectors",{}).get(receipt["fact"])
            delivery = receipt["source"]+"送到了。"
            if collector:
                receipt["collected_by"] = collector
                delivery = record.get("handover") or self.name(collector)+"把代收的凭据交给你。"
            afterword.append(delivery+(record.get("note") or receipt["text"]))
        result = {"title":ending["title"], "text":"\n\n".join([*lines,*afterword]),"receipts":receipts}
        if afterword and story.get("afterword_label"):
            result.update(scene="\n\n".join(lines), afterword={"label":story["afterword_label"],"text":"\n\n".join(afterword)})
        self.state["ending"] = result

    def _apply_deadline_result(self, choice, ruling):
        result = next(row for row in choice["results"] if self.matches(row.get("if", {})))
        if rule := result.get("rule"):
            line, ruling["outcome"] = self.enact(rule, ruling=ruling, at_deadline=True)
        else:
            self.flags.update(result.get("set", {}))
            for item, recipient in result.get("transfer", {}).items():
                self._give(item, recipient)
            line = result["text"]
        ruling["beats"].append(line)

    def apply(self, p, text, *, typed=False, probe_result=None):
        story = self.seed["scenario"]
        beats = []
        ruling = {"beats":beats,"audience":[],"speakers":[],"npc_cues":{},"finished":False,"outcome":"success"}
        scene = self.deadline_choice()
        if probe_result is not None:
            cost = social_probe.settle(self, text, probe_result, ruling)
            if cost:
                ruling["interrupted"] = bool(self._advance(cost, beats))
                ruling["finished"] = bool(self.state["ending"])
                social_probe.offer(self, beats)
            return ruling
        if p["action"] == "dm_adjudicate":
            if scene:
                ruling.update(outcome="blocked", adjudication="deadline")
            elif self.state.get("combat", {}).get("active"):
                ruling.update(outcome="blocked", adjudication="combat")
            else:
                ruling["adjudication"] = "scene"
            return ruling
        if social_probe.active(self):
            ruling["beats"].append("对方还等着你的回应。")
            ruling["outcome"] = "blocked"
            return ruling
        if scene:
            choice = scene["choices"].get(p.get("choice")) if p["action"] == "deadline_choice" else None
            if choice is None or not self.matches(choice.get("if", {})):
                ruling.update(outcome="blocked", adjudication="deadline")
                return ruling
            self.settle()
            if (lead_in := choice.get("before_result")) and self.matches(lead_in.get("if", {})):
                available = dict(self.deadline_options())
                if p["choice"] in available and lead_in["choice"] in available:
                    self._apply_deadline_result(available[lead_in["choice"]], ruling)
                    if ruling["outcome"] != "success":
                        return ruling
            self._apply_deadline_result(choice, ruling)
            if ruling["outcome"] != "success" or choice.get("continues"):
                return ruling
            self._finish()
            ruling["finished"] = True
            return ruling
        if adventure_combat.apply(self, p, text, ruling, typed=typed):
            return ruling
        source = p.get("_rule_text",text)
        aid_event = None
        if p.get("shore_help"):
            grounded = shore_departure(self.dm_view(),source)
            aid_event = next((e for e in self.seed.get("public_departures",[])
                if e.get("shore_help",{}).get("crew")==p["shore_help"] and e["place"]==self.location
                and e["at"]>self.clock and e["at"]==p.get("until_minute")),None)
            deck = self.seed.get("rules",{}).get(self.seed.get("passenger_service",{}).get("board"),{}).get("site")
            if not grounded or not aid_event or p["shore_help"] not in self.present or (deck and self.state.get("site")==deck):
                beats.append("你得在岸边和掌缆的人碰面，才搭得上这把手。")
                ruling["outcome"]="blocked"
                return ruling
            p = grounded
        if p.get("action")=="wait" and p.get("required_site") and self.state.get("site")!=p["required_site"]:
            site = self.seed.get("landmarks",{}).get(p["required_site"],{})
            beats.append("你还没到"+site.get("name","那里")+"。")
            ruling["outcome"] = "blocked"
            return ruling
        local = None if typed else (vehicle_encounter.guard(self,p,source)
                                    or scene_observation.resolve({"scene_observations":self.seed.get("scene_observations",{})},source))
        if local:
            p = local
        elif p.get("action")=="offer_at_desk":
            verified = desk_visit.offer(self.dm_view(),source)
            if not verified or any(verified[k]!=p.get(k) for k in verified):
                beats.append("没有人接过这件货。")
                ruling["outcome"] = "blocked"
                return ruling
            p = verified
        elif not typed and self.state.get("follow_through"):
            check = inspect_receipts(self.dm_view(),source)
            if source!=text and p.get("action")=="inspect_receipts":
                compared = desk_visit.sequence(self.dm_view(),source)
                if compared and compared.get("action")=="sequence":
                    last_words,last_step = compared["steps"][-1]
                    if last_words==text and last_step.get("_clause_source")==source:
                        check = last_step
            if check:
                p = check
            elif p.get("action")=="inspect_receipts":
                beats.append("交班簿还合着。")
                ruling["outcome"] = "blocked"
                return ruling
        dest = None if p.get("action") in ("observe_scene","collect_scene","inspect_receipts","offer_at_desk","copy_checked_times","thank") else p.get("destination")
        route = None
        origin = self.location
        if p.get("action") == "companion_reply":
            line, ruling["outcome"] = companion_offer.settle_reply(self,p)
            beats.append(line)
            return ruling
        if p.get("action") == "invite":
            route, line = self.invitation(p)
            beats.append(line)
            if not route:
                ruling["outcome"] = "blocked"
                return ruling
            dest = p["trip"]
        travelled = bool(dest and dest != self.location)
        if travelled:
            if dest not in self.seed["locations"]:
                beats.append("从这里没有路过去。")
                return ruling
            for step in self._route(dest):
                edge = self._passage_to(step)
                blocker = self._crossing_blocker(edge)
                if blocker is not None:
                    ruling["outcome"] = "blocked"
                    beats.append(blocker["otherwise"])
                    return ruling
                minutes = edge["minutes"] if edge else story["travel"]
                if edge and edge.get("crossing_to", step) == step and self.clock + minutes <= self.time_limit():
                    line = next((row["text"] for row in edge.get("crossing_views", ())
                                 if self.matches(row["if"])), edge["crossing"])
                    beats.append(line)
                if self.clock + minutes <= self.time_limit():
                    self.state.pop("site",None)
                    self.leave_observers()
                interrupted = self._advance(minutes,beats,destination=step)
                if interrupted:
                    ruling["interrupted"] = True
                    return ruling
                if self.state["ending"]:
                    beats.append("钟响时，你在"+self.seed["locations"][self.location]["name"]+"。")
                    ruling["finished"] = True
                    return ruling
            beats.extend(self.description_beats())
            line = meetings.encounter(self)
            if line:
                beats.append(line)
        if route:
            self.arrive_with(p["target"],origin,route,beats)
            return ruling
        action = p.get("action")
        cost = 2
        if action=="vehicle_stop":
            line,ruling["outcome"] = vehicle_encounter.settle(self,p,source)
            beats.append(line)
        elif action in ("observe_scene","collect_scene"):
            line,ruling["outcome"] = scene_observation.apply(self,p,source)
            beats.append(line)
        elif action=="offer_at_desk":
            line,ruling["outcome"] = desk_visit.resolve_offer(self,p)
            beats.append(line)
        elif action=="inspect_receipts":
            line,ruling["outcome"] = self.inspect_receipts(p)
            beats.append(line)
        elif action=="copy_checked_times":
            line,ruling["outcome"] = desk_visit.write_checked(self,p,source)
            beats.append(line)
        elif action=="thank":
            names = [who for who in desk_visit.thanked_people(self.dm_view(),text) if who in self.present]
            for who in names:
                self.state["memories"][who].append({"at":self.clock,"speaker":"来访者","text":"对方当面向我道了谢。"})
            if names:
                beats.append("你向"+"、".join(self.name(who) for who in names)+"道了谢。")
            else:
                beats.append("你要道谢的人没在跟前。")
                ruling["outcome"]="blocked"
        elif action=="arrange_meeting":
            line,ruling["outcome"] = meetings.arrange(self,p)
            beats.append(line)
        elif action == "tell_observation":
            line,ruling["outcome"] = self.tell_observation(p)
            beats.append(line)
        elif typed and action == "show_carried":
            item = p.get("item")
            comparison = self.carried_comparison(item)
            if comparison:
                line, ruling["outcome"] = self.enact(comparison, words=text)
                cost = self.seed["rules"][comparison]["minutes"]
            else:
                line, ruling["outcome"] = self.show_carried(item)
            beats.append(line)
        elif action in ("witness","identify","testify","read_exhibit","read_group","transcribe","show_copy"):
            line,ruling["outcome"] = self.examine_together(p,p.get("_rule_text",text))
            beats.append(line)
        elif action == "relay_receipt":
            who, fact = p.get("target"), p.get("fact")
            if who not in self.present:
                ruling["outcome"] = "blocked"
                beats.append("人没在这里，话还没传到。")
            elif self.knows("player",fact):
                self.learn(fact,who,"玩家当面转告")
                report = self.state["facts"][fact]["text"]
                self.state["memories"][who].append({"at":self.clock,"speaker":"来访者","text":report})
                beats.append(self.name(who)+"把你报来的货和去路又念了一遍，记下了。")
            else:
                words = p.get("statement","")
                self.state["memories"][who].append({"at":self.clock,"speaker":"来访者自述","text":words})
                beats.append(self.name(who)+"应了一声。“我记下你这么说了，回单到了再对。”")
            collection = p.get("collect_for","")
            if who in self.present and collection.startswith("arrival:"):
                route, _, item = collection.removeprefix("arrival:").partition("/")
                rule = self.seed["rules"].get(route,{})
                desk = rule.get("arrival",{}).get("receipt_desk",{})
                if who==desk.get("who") and item in rule.get("accept_items",[]):
                    self.state.setdefault("receipt_collectors",{})[collection]=who
                    self.state["memories"][who].append({"at":self.clock,"speaker":"亲历","text":desk["accept"]})
                    beats.append(desk["accept"])
        elif action in ("lend","reclaim"):
            line,ruling["outcome"] = self.loan(p,p.get("_rule_text",text))
            beats.append(line)
        elif action == "agreement":
            line,ruling["outcome"] = self.negotiate(p,text,authorization=p.get("_rule_text"))
            beats.append(line)
            if p.get("mode") in ("accept","settle") and ruling["outcome"] == "success" and self.agreement_status(p["agreement"]) == "settled":
                cost = self.seed["rules"][self.seed["agreements"][p["agreement"]]["rule"]]["minutes"]
        elif action == "fold":
            line,ruling["outcome"] = self.fold(p,text)
            beats.append(line)
        elif action in self.note_actions:
            line,ruling["outcome"] = self.written_action(p,text)
            beats.append(line)
        elif action == "story_rule":
            key = p.get("rule")
            rule = self.seed["rules"].get(key,{})
            journey = rule.get("arrival",{})
            accompanies = bool(journey and accompanies_carrier(text))
            if accompanies and p.get("item") in rule.get("accept_items",[]):
                checks = self._bind(journey.get("accompany_requires",[]),p["item"])
                for check in checks:
                    if not self.matches(check["if"]):
                        beats.append(check["otherwise"])
                        ruling["outcome"] = "blocked"
                        return ruling
            declared = p.get("_rule_text", text)
            line,ruling["outcome"] = self.enact(key,p.get("item"),words=declared,ruling=ruling)
            if ruling["outcome"] == "success" and rule.get("spoken_default"):
                spoken = rule["spoken_default"] if typed else ritual_utterance(declared, rule["local_intent"]["speech"])
                lead = f"你说：“{spoken}”" if spoken else rule["spoken_action"]
                line = f"{lead}\n\n{line}"
                ruling["authored_speech"] = True
            beats.append(line)
            if ruling["outcome"] == "success":
                cost = rule["minutes"]
                if reward := rule.get("xp"):
                    adventure_combat.award_xp(self, reward)
                if accompanies:
                    beats.append(journey["crossing"])
                    self.state.pop("site",None)
                    self.leave_observers()
                    self._advance(journey["minutes"],beats,destination=journey["place"])
                    cost = 0
        elif action == "attend" or action == "wait":
            target = self.time_limit() if action == "attend" else p.get("until_minute")
            if action=="wait" and type(target) is int and target<=self.clock:
                beats.append("这个时刻已经到了。眼下是"+self.player_view()["time"]+"。")
                ruling["outcome"] = "blocked"
                return ruling
            if not isinstance(target,int):
                target = self.clock + 5
            cost = max(1,min(target,self.time_limit())-self.clock)
            wait_line = story["follow_through"]["waiting"] if self.state.get("follow_through") else story["waiting"]
            if isinstance(wait_line,dict):
                site = self.seed.get("landmarks",{}).get(self.state.get("site"),{})
                wait_line = site.get("waiting",wait_line.get(self.location,wait_line["default"]))
            beats.append(wait_line)
        elif action in ("ask","talk","share"):
            who,fact = p.get("target"),p.get("fact")
            if not who and len(self.present) == 1:
                who = self.present[0]
            conversation = action in ("talk", "ask")
            shortcut_reply = self._landing_shortcut_reply(who, text) if typed and action == "talk" else None
            # Authored conversational questions must go through the listener gate,
            # even when the DM supplies a different fact ID for the same sentence.
            requested = conversation and not shortcut_reply and who in self.present and self.speech_disclosures(
                who, [who], self.npc_view(who)["allowed_facts"], text, requested_only=True,
            )
            if requested:
                ruling["authored_question"] = True
            reply = self.topical_reply(who,text,p.get("question_group")) if conversation and not requested and not shortcut_reply else None
            if action == "share" and p.get("private"):
                reply = self.receive_confidence(who,fact,text)
            if shortcut_reply:
                ruling["audience"] = ruling["speakers"] = [who]
                ruling["shortcut_reply"] = shortcut_reply
            elif reply:
                beats.append(reply)
                ruling["audience"] = [who]
                ruling["voiced"] = True
            elif who not in self.present:
                ruling.update(outcome="blocked", adjudication="scene")
            elif action == "share" and fact and self.knows("player",fact):
                self.learn(fact,who,"玩家当面转告")
                ruling["audience"] = [who]
                beats.append(self.name(who)+"听你讲完，又把事情的先后跟你对了一遍。")
            elif action == "ask" and fact and not requested:
                if self.knows(who,fact):
                    line = self.seed["facts"].get(fact,{}).get("lines",{}).get(who,self.state["facts"][fact]["text"])
                    beats.append(self.hear_testimony(fact,who,line))
                    if fact in self.state.get("arrival_receipts",{}):
                        self.confirm_delivery(fact,self.name(who)+"当面答复")
                else:
                    beats.append(self.name(who)+"摇头。“这事我没见过。”")
                ruling["audience"] = [who]
            else:
                ruling["audience"] = ruling["speakers"] = [who]
        elif action == "move":
            leave = dest == self.location and not p.get("site") and self.state.get("site")
            if leave:
                self.state.pop("site")
                self.leave_observers()
                beats.append("你走回"+self.location_name()+"。")
            site_line = self.reach_landmark(p.get("site"))
            if site_line:
                beats.append(site_line)
            if not beats:
                beats.append("你就在"+self.location_name()+"。")
            cost = int(bool(leave or p.get("site")) and not travelled)
        elif action == "consider_pickup":
            beats.append("你还拿着它。" if self._holder(p.get("item"))=="player" else "你没有伸手拿它。")
            cost = 0
        elif action == "take" or action == "place":
            item = p.get("item")
            owner = self._holder(item)
            allowed = self.state["items"].get(item,{}).get("portable",False)
            if allowed and action == "take" and owner == self.location:
                self._give(item,"player")
                beats.append("你拿起"+self.state["items"][item]["name"]+"。")
            elif allowed and action == "take" and owner == "player":
                beats.append(self.state["items"][item]["name"]+"还在你手里。")
                cost = 0
            elif allowed and action == "place" and owner == "player":
                self._give(item,self.location)
                beats.append(self.state["items"][item]["name"]+"留在了"+self.seed["locations"][self.location]["name"]+"。")
            elif item in self.state["items"]:
                ruling["outcome"] = "blocked"
                beats.append("你伸手找了一圈。那件东西眼下不在手边。")
            else:
                ruling.update(outcome="blocked", adjudication="scene")
        elif action == "inspect":
            beats.extend(self.description_beats())
        else:
            ruling.update(outcome="blocked", adjudication="scene")
        if ruling.get("adjudication"):
            return ruling
        ruling["interrupted"] = bool(self._advance(0 if ruling["outcome"] == "blocked" else cost,beats,
                                                  stop_at_meeting=action in ("wait","attend"),shore_help=aid_event))
        ruling["finished"] = bool(self.state["ending"])
        if social_probe.offer(self, beats):
            ruling["authored_speech"] = True
            ruling["interrupted"] = True
        return ruling
