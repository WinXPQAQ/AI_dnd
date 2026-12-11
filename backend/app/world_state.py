"""Authoritative clock, locations, evidence and character knowledge for Emberlight."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
from itertools import groupby

import emberlight as e
import meetings
import note_relay
import scene_observation
import vehicle_encounter
from intent import follow_trace
from world_ledger import WorldLedger
import companion_offer


class WorldState(WorldLedger):
    VERSION = 2
    # Early saves recorded these copies as physical items with only a name and a holder.
    ledger_sheets = {e.COPY:("预付款抄条",e.LEDGER,"payment"),
                     "key_note":("领钥簿抄条","key_register_book","key_receipt")}

    def _record_ledger_sheet(self, key, *, newly_copied=False):
        name,source,fact = self.ledger_sheets[key]
        sheet = self.state["items"].setdefault(key,{"name":name,"holder":e.PLAYER})
        for field,value in (("written",e.FACTS[fact][0]),("author",e.PLAYER),("copied_from",source),
                            ("portable",True),("method","ink")):
            sheet.setdefault(field,value)
        if newly_copied:
            sheet.update(copied_at=self.clock,copied_where=self.location_name())


    @classmethod
    def new(cls, seed: dict, pc: dict) -> WorldState:
        npc_ids = seed["npcs"]
        items = {
            key: {"name": value["name"], "holder": holder}
            for key, holder in [(e.STEEL,e.CELLAR), (e.LEDGER,e.FORGE), (e.INCENSE,e.CELLAR)]
            for value in [seed["special_items"][key]]
        }
        for key, item in seed["special_items"].items():
            if "holder" in item:
                items.setdefault(key,deepcopy(item))
        for key, name in [(e.LETTER, "学院封蜡信件"), (e.METER, "便携测魔仪"), ("paper", "空白抄录纸"), ("badge", "灰烬灯铜徽")]:
            items[key] = {"name": name, "holder": e.PLAYER}
        items["mira_lantern"] = {"name":"铁匠的探路灯","holder":e.MIRA}
        items["reserve_key"] = {"name":"库房备用钥匙","holder":e.RON}
        state = {
            "version": cls.VERSION, "clock": e.OPENING, "location": e.SQUARE, "items": items,
            "facts": {}, "relationships": {}, "memories": {key: [] for key in npc_ids},
            "flags": {"kids": "unmet", "wick": "none", "opinion": "不知情", "cart_alert": False},
            "events": [], "ending": None, "marks": {}, "diversions": {}, "presented": {},
            "rumors": [], "placed_items": {}, "visits": {e.SQUARE: 1},
        }
        world = cls(seed, pc, state)
        for key in npc_ids:
            state["relationships"][key] = {"met": False, "helped": False, "betrayed": False, "promises": []}
        for key, (content, holders) in e.FACTS.items():
            state["facts"][key] = {"text": content, "truth": "fact", "sources": {}}
            for who in holders:
                world.learn(key, who, "亲历" if who != e.PLAYER else "村长告知")
        world.seed_initial_facts(e.OPENING)
        return world

    @classmethod
    def from_dict(cls, data: dict, seed: dict, pc: dict) -> WorldState:
        if data.get("version") == cls.VERSION:
            restored = deepcopy(data)
            for key, item in seed["special_items"].items():
                if "holder" in item:
                    restored["items"].setdefault(key,deepcopy(item))
            restored["items"].setdefault("reserve_key",{"name":"库房备用钥匙","holder":e.RON})
            for key, empty in (("marks",{}),("diversions",{}),("presented",{}),("rumors",[]),("placed_items",{}),("visits",{e.SQUARE:1})):
                restored.setdefault(key,empty)
            for fact, (content, holders) in e.FACTS.items():
                if fact not in restored["facts"]:
                    restored["facts"][fact] = {"text": content, "truth": "fact",
                        "sources": {who: {"source": "亲历", "at": e.OPENING} for who in holders}}
            for who in seed["npcs"]:
                restored["relationships"].setdefault(who,{"met":False,"helped":False,"betrayed":False,"promises":[]})
                restored["memories"].setdefault(who,[])
            known = restored["facts"]["need_incense"]["sources"]
            if known.get(e.PLAYER,{}).get("source") == "地窖清单" and not restored["flags"].get("incense_ready"):
                restored["facts"]["incense_list"]["sources"][e.PLAYER] = known.pop(e.PLAYER)
            world = cls(seed, pc, restored)
            for key in world.ledger_sheets:
                if key in restored["items"]:
                    world._record_ledger_sheet(key)
            if not restored.get("ending"):
                restored["facts"]["caught"]["text"] = e.FACTS["caught"][0]
            world.seed_initial_facts(e.OPENING)
            return world
        if data.get("version") is not None:
            raise ValueError("存档版本暂不支持")
        if "current_scene" not in data:
            raise ValueError("旧格式存档缺少场景")
        world = cls.new(seed, pc)
        scene = data["current_scene"] or {}
        location = (scene.get("location") or {}).get("id")
        if location in seed["locations"]:
            world.state["location"] = location
        # Old archives only stored a textual time and spotlight. Do not
        # fabricate item transfers, private memories or progress from prose.
        phases = {"入夜": e.REHEARSAL, "午夜": e.MIDNIGHT, "次日白昼": e.DAWN, "点灯之夜": e.CEREMONY}
        old_clock = str(scene.get("time", ""))
        for marker, moment in phases.items():
            if marker in old_clock:
                world._advance(moment, allow_interrupt=False)
                break
        return world


    @property
    def phase(self) -> str:
        if self.state["ending"]:
            return "终局"
        for start, name in [(e.CEREMONY, "点灯之夜"), (e.DAWN, "次日白昼"),
                            (e.MIDNIGHT, "午夜"), (e.REHEARSAL, "节前入夜")]:
            if self.clock >= start:
                return name
        return "节前黄昏"

    @property
    def weather(self) -> str:
        if self.clock >= e.CEREMONY:
            return "雨已停，广场上有松脂烟味"
        if self.clock >= e.DAWN:
            return "林梢滴水，薄云里透出一线日光"
        if self.clock >= e.CURTAIN:
            return "雨势转小，低处起了雾"
        return "雨打在石板路上"

    def positions(self) -> dict:
        t = self.clock
        places = {e.HEAD:e.SQUARE, e.MIRA:e.FORGE, e.PRIEST:e.CHAPEL, e.SCOUT:e.FOREST,
                  e.GUARD:e.TAVERN, e.KIDS:e.SQUARE, e.RON:e.TAVERN, e.HARLAN:e.TAVERN}
        if e.REHEARSAL <= t < e.DAWN:
            places.update({e.GUARD:e.SQUARE, e.RON:e.CHAPEL})
        if e.WHEELS <= t < e.GONE:
            places[e.HARLAN] = e.FOREST
        if e.GONE <= t and not self.flags.get("harlan_caught"):
            places[e.HARLAN] = "outside"
        if e.CURTAIN < t < e.DAWN:
            places[e.KIDS] = "home"
        if e.MIDNIGHT <= t < e.DAWN and self.flags.get("mira_searching"):
            places[e.MIRA] = e.FOREST
        if self.flags.get("harlan_caught"):
            places[e.HARLAN] = e.TAVERN
        if self.flags.get("ron_witness") and t < e.CEREMONY:
            places[e.RON] = e.TAVERN
        if self.flags.get("guard_due",0) > t:
            places[e.GUARD] = e.FOREST if t == self.flags["guard_due"] - 14 else "in_transit"
        if t >= e.CEREMONY:
            for person in (e.HEAD,e.MIRA,e.PRIEST,e.GUARD,e.SCOUT,e.KIDS,e.RON):
                places[person] = e.SQUARE
        for rumor in self.state["rumors"]:
            if rumor["start"] <= t < rumor["due"]:
                places[rumor["via"]] = "in_transit"
            elif rumor["due"] <= t < rumor["due"] + 5:
                places[rumor["via"]] = places[e.MIRA]
        for who,person in self.seed["npcs"].items():
            if "schedule" in person:
                duty = person.get("on_delivery")
                if duty and self._holder(duty["item"])!=duty["holder"] and not any(
                        move["to"]==duty["holder"] for move in self.state["items"][duty["item"]].get("transfers",[])):
                    places[who]="home"
                    continue
                places[who] = next((row["at"] for row in person["schedule"]
                                    if row.get("after",0) <= t < row.get("before",float("inf"))),"home")
        return self.escort_positions(places)


    def name(self, who: str) -> str:
        if who == e.PLAYER:
            return self.pc.get("name", "赛伦·弧光")
        return self.seed["npcs"].get(who, {}).get("name", who)


    def _discover(self, fact: str) -> str:
        self.learn(fact, e.PLAYER, "亲历")
        return self.state["facts"][fact]["text"]


    def _relation(self, who: str) -> str:
        rel = self.state["relationships"][who]
        if rel["betrayed"]:
            return "曾因受骗或泄密失信"
        if rel["helped"]:
            return "帮过忙，肯给你作保"
        if rel["promises"]:
            return "记得你的承诺"
        return "见过面" if rel["met"] else "未曾谋面"

    def _facts_for(self, who: str) -> list:
        entries = []
        for key, fact in self.state["facts"].items():
            if who not in fact["sources"]:
                continue
            truth = fact["truth"] if who == e.PLAYER or not key.startswith("alias:") else "自述，待核实"
            text = self.observed_fact(who,key,fact["text"])
            if who in (e.PLAYER,e.PRIEST) and key == "incense_list" and self.flags.get("incense_ready"):
                text = "祭台的干香已经备好。"
            if who == e.PLAYER and key == "need_incense" and self.flags.get("incense_ready"):
                text = "净化香已经交给阿拉里克。"
                if self._holder(e.INCENSE) == "altar":
                    text = "你把净化香安在了点灯的香炉里。"
                if self.state["ending"]:
                    text = "阿拉里克在点灯时用上了你带回的净化香。"
            if who == e.PLAYER and key == "steel_missing" and self.flags["wick"] == "sunsteel":
                text = "失窃的日耀钢已找回，米拉用它锻成了灯芯。"
            entries.append({"id":key, "text":text, "truth":truth,
                            "source":fact["sources"][who]["source"]})
        return entries

    def player_view(self) -> dict:
        loc = self.seed["locations"][self.location]
        minute = self.clock % (24 * 60)
        return {
            "title": self.seed["world_meta"]["title"], "phase": self.phase,
            "day": 1 + self.clock // (24 * 60), "minute": minute,
            "time": f"{self.phase} · {minute//60:02d}:{minute%60:02d}", "weather": self.weather,
            "appointment": None if self.state["ending"] else {
                "label": "灰烬灯节点灯", "when": "次日 18:00", "where": self.seed["locations"][e.SQUARE]["name"],
                "action": "我去广场参加点灯仪式。" if self.clock < e.CEREMONY else "我到灯座前参加点灯仪式。"},
            "location": {"id":self.location, "name":self.location_name(), "connections":[
                {"id":x, "name":self.seed["locations"][x]["name"]} for x in loc["connections"]]},
            "npcs": [{"id": x, "name": self.name(x)} for x in self.present],
            "meetings":meetings.notes(self), "witnesses":self.witness_notes(), "receipts":list(self.state.get("receipts",{}).values()), "agreements":self.agreement_notes(), "inventory":self.inventory_view(),
            "clues": self._facts_for(e.PLAYER), "ending":deepcopy(self.state["ending"]),
            "finished":bool(self.state["ending"]),
        }

    def dm_view(self) -> dict:
        return {
            "vehicles":self.seed.get("vehicles",{}),
            "scene_observations": self.seed.get("scene_observations",{}),
            "closing_terms": self.available_closings(),
            "player": self.player_view(), "traces":self.seed.get("traces",[]), "attendance_words":self.seed.get("attendance_words",[]), "meeting_hours":self.seed.get("meeting_hours",{}), "reading_groups":self.seed.get("reading_groups",[]), "question_groups":self.seed.get("question_groups",[]), "signal_topics":self.seed.get("signal_topics",{}), "departures":self.recent_departures(), "agreements":self.seed.get("agreements",{}), "exhibits":self.seed.get("exhibits",{}), "companions":self.seed.get("companions",{}), "time_phrases":self.seed.get("time_phrases",{}), "errands":self.seed.get("errands",[]), "loans":self.seed.get("loans",{}), "rules": self.seed.get("rules",{}), "observations":self.seed.get("observations",{}),"place_aliases":self.seed.get("place_aliases",{}),"landmarks":self.seed.get("landmarks",{}),"foldable":self.seed.get("foldable",{}), "actions": e.GUIDE, "techniques":
                ["plain","illusion","detect","message","light","hand","evidence","bargain","force","stealth"],
            "until": list(e.UNTIL), "locations": {k:v["name"] for k,v in self.seed["locations"].items()},
            "characters": {k:{"name":self.name(k), "role":e.OCCUPATIONS.get(k,""), "aliases":self.seed["npcs"][k].get("aliases",[]), "place":p} for k,p in self.positions().items()},
            "items":deepcopy(self.state["items"]), "flags":deepcopy(self.flags),
            "facts":{k:{"text":f["text"],"truth":f["truth"],"who_knows":list(f["sources"])} for k,f in self.state["facts"].items()},
            "relationships":{k:self._relation(k) for k in self.positions()},
            "local_marks":self.state["marks"].get(self.location, []),
            "diversions":{k:end for k,end in self.state["diversions"].items() if end > self.clock},
            "improvisation":"effect.op: mark|distract|place|give|take|observe；item/target 必须可触及，detail 摘自玩家。",
        }

    def npc_view(self, npc_id: str) -> dict:
        if npc_id not in self.state["relationships"]:
            raise ValueError("未知人物")
        facts = self._facts_for(npc_id)
        # A participant's unrevealed case knowledge is withheld even from its
        # speech generator. Only testimony/evidence can unlock it.
        guarded = {e.HARLAN:{"payment","tunnel","cart_mark"}, e.RON:{"tunnel"},
                   e.MIRA:{"payment"}, e.KIDS:{"witness"}}
        facts = [f for f in facts if f["id"] not in guarded.get(npc_id, ())
                 or self.knows(e.PLAYER, f["id"])]
        items = self.state["items"]
        in_hand = [v["name"] for v in items.values() if v["holder"] == npc_id]
        if npc_id == e.MIRA and self.positions().get(e.MIRA) == e.FORGE:
            visible = [items[k]["name"] for k in (e.STEEL,e.LEDGER) if items[k]["holder"] == e.FORGE]
        else:
            visible = []
        return {"id":npc_id, "name":self.name(npc_id), "role":e.OCCUPATIONS.get(npc_id,""),"available_work":self.available_work(npc_id),"agreements":self.agreement_notes(npc_id), "in_hand":in_hand, "workbench":visible, "voice":e.VOICES.get(npc_id, self.seed["npcs"][npc_id].get("voice","")),
                "location":self.positions().get(npc_id), "time":self.player_view()["time"],
                "weather":self.weather, "allowed_facts":facts, "relationship":self._relation(npc_id),
                "promises":deepcopy(self.state["relationships"][npc_id]["promises"]),
                "memory":deepcopy(self.state["memories"][npc_id][-14:])}


    def import_legacy_memory(self, npc_id: str, old: dict) -> None:
        if npc_id not in self.state["memories"]:
            return
        for text in old.get("memory", []) or []:
            if isinstance(text, str) and text.strip():
                self.state["memories"][npc_id].append({"speaker":"往日记忆","text":text,"at":None})

    def _publicize_payment(self) -> None:
        if e.MIRA in self.present:
            self.state["relationships"][e.MIRA]["betrayed"] = True
            return
        if self.state["rumors"]:
            return
        courier = next((x for x in (e.GUARD, e.HEAD, e.KIDS) if x in self.present), None)
        if courier:
            self.state["rumors"].append({"via":courier, "start":self.clock + 1,
                                         "due":min(self.clock + 32, e.CEREMONY), "delivered":False})

    def _deliver_word(self) -> str:
        for rumor in self.state["rumors"]:
            if not rumor["delivered"] and rumor["due"] <= self.clock:
                rumor["delivered"] = True
                via = self.name(rumor["via"])
                self.state["relationships"][e.MIRA]["betrayed"] = True
                self.state["memories"][e.MIRA].append({"at":self.clock,"speaker":via,
                        "text":"我在广场亲耳听见，那位学院来的把罗谢货栈预付款当众念了。"})
                if e.MIRA in self.present:
                    return via + "寻到了米拉，低声重复了一遍广场上念过的数字。"
        return ""

    def _improvise(self, effect: dict, p: dict) -> tuple:
        op = effect.get("op")
        item = str(effect.get("item") or p.get("item") or "")
        target = str(effect.get("target") or p.get("target") or "")
        holder = self._holder(item)
        if op == "altar_incense" and item == e.INCENSE:
            altar_here = self.location == e.CHAPEL or self.location == e.SQUARE and self.clock >= e.VESPERS
            if holder != e.PLAYER or not altar_here:
                return "香束和点灯的香炉还没到一处。", "blocked"
            self._give(item,"altar")
            self.flags["incense_ready"] = True
            self.learn("need_incense",e.PLAYER,"亲手安香")
            return "干香插进炉灰，香脚站稳了。点灯时只消引火。", "success"
        if op == "mark":
            if item and holder != e.PLAYER and self.state["placed_items"].get(item) != self.location:
                return "那件东西还没到手，眼下碰不到。", "blocked"
            detail = str(effect.get("detail") or "").strip()[:24]
            if not detail or detail not in p["_input"]:
                detail = "一处刻下的记号"
            label = self.state["items"][item]["name"] + "上的" + detail if item else detail
            if item:
                self.state["items"][item]["mark"] = detail
            else:
                marks = self.state["marks"].setdefault(self.location, [])
                if detail not in marks:
                    marks.append(detail)
            return "手指从" + label + "上移开，痕迹留了下来。", "success"
        if op in ("give","place"):
            if holder != e.PLAYER or (op == "give" and target not in self.present):
                return "手边没有这件物品，或接手的人不在场。", "blocked"
            if op == "give":
                return self._return_item(item,target)
            self._give(item,self.location)
            self.state["placed_items"][item] = self.location
            return self.state["items"][item]["name"] + "留在了" + self.seed["locations"][self.location]["name"] + "。", "success"
        if op == "take":
            if item == e.STEEL:
                return self._catch(str(p.get("technique") or "plain"))
            if item == e.INCENSE and self.location == e.CELLAR:
                return self._prepare(item, str(p.get("technique") or "plain"))
            if not item or self.state["placed_items"].get(item) != self.location or holder != self.location:
                return "这里没有你留下的这件东西。", "blocked"
            self._give(item,e.PLAYER)
            self.state["placed_items"].pop(item,None)
            return "原处的" + self.state["items"][item]["name"] + "回到了你手里。", "success"
        if op == "distract":
            if target not in self.present:
                return "声音传过去，那里没有可以引开的人。", "blocked"
            self.state["diversions"][target] = self.clock + 15
            return self.name(target) + "转身去看动静，原来的位置一时空了出来。", "success"
        if op == "observe":
            return self._inspect(item,str(p.get("fact") or ""),str(p.get("technique") or "plain"))
        return "还看不出这次尝试会落在哪件东西或哪个人身上。", "uncertain"

    def _event(self, kind: str) -> tuple:
        """Apply an event globally, then expose only its local sign and decision window."""
        loc = self.location
        if kind == "rehearsal":
            if loc == e.SQUARE:
                return "台布被两枚钉子扯直。纸狼里传出两个声音，争最后一声嚎该谁来。", True
            return ("广场上响了三记木梆。孩子们的总彩排开场了。", False) if loc != e.CELLAR else ("", False)
        if kind == "wheels":
            if self._holder(e.STEEL) != e.CELLAR:
                return "", False
            self._give(e.STEEL, "cart",where=(e.CELLAR,None))
            if loc == e.CELLAR:
                return "西墙那头传来铁轮接缝的两声闷响。架下的蓝布包已经被拖走，门还在晃。", True
            if loc == e.FOREST:
                return "第一盏车灯从树后探出来，又被一只手遮住。铁轮每转一圈就磕一下。", True
            return "两阵掌声之间，窄巷传来一轻一重的铁轮声，朝林边去了。", True
        if kind == "curtain":
            if self.flags["kids"] == "watching" and loc == e.SQUARE:
                self.flags["kids"] = "stayed"
                self.state["relationships"][e.KIDS]["helped"] = True
                detail = self._discover("witness")
                return "纸狼的尾巴终于竖了起来。谢幕后，小栀把你拉到台布后面。" + detail, False
            if loc == e.SQUARE:
                return "最后一声狼嚎短了一截。小栀鞠完躬，还从幕边往路上看了一眼。", False
            return "", False
        if kind == "packing" and self._holder(e.STEEL) not in (e.MIRA,e.FORGE,"wick"):
            if loc == e.FORGE:
                return "米拉把探路用的铁钩和一盏灯搁在门边，又将油囊塞进腰带。", True
            if loc == e.SQUARE:
                return "铁匠铺的炉窗暗了。门口一盏提灯亮起来，久久没有挪开。", True
        if kind == "midnight" and self._holder(e.STEEL) not in (e.MIRA,e.FORGE,"wick"):
            self.flags["mira_searching"] = True
            if self.state["relationships"][e.MIRA]["helped"] and not self.state["relationships"][e.MIRA]["betrayed"]:
                self.state["items"]["spare_lantern"] = {"name":"米拉留的第二盏灯","holder":e.MIRA}
            if loc == e.FOREST and e.MIRA not in self.present:
                return "上坡的树隙间有一点灯火，停了一会儿。水声盖过了那头的脚步。", True
            if loc == e.FOREST:
                meeting = ["林子外响起铁钩碰石头的声音。米拉一手提灯，裤脚沾着新泥。"]
                self._recently_arrived(meeting)
                return "".join(meeting), True
            if loc in (e.SQUARE,e.FORGE):
                return "米拉挂上铺门的锁，提灯往黑松林去了。", True
        if kind == "last_ferry" and self._holder(e.STEEL) == "cart":
            if loc == e.FOREST and self.state.get("site") == "ferry":
                return "渡口放下最后一块跳板。车夫把缰绳绕上手腕，马蹄已经踩上木头。", True
            return "河下游传来末班渡船的铜哨。再走一趟，今夜的渡口就收缆。", True
        if kind == "departure" and self._holder(e.STEEL) == "cart":
            self._give(e.STEEL, "outside",where=(e.FOREST,"ferry"))
            if loc == e.FOREST:
                return "渡船收起跳板，车顶那点灯隔着河越缩越小。", False
        if kind == "dawn":
            self.flags["mira_searching"] = False
            if self._holder(e.STEEL) in (e.MIRA,e.FORGE):
                self._forge_steel()
            if loc == e.CELLAR:
                return "梯口亮起一截白光。有人把头一天的积水从礼拜堂门前扫走。", False
            if self._holder(e.STEEL) == "outside" and loc in (e.FORGE,e.SQUARE,e.CHAPEL):
                self.learn("ferry_departed",e.PLAYER,"晨钟时听渡口更夫报信")
                return "晨钟响过。渡口的更夫带回一句话：昨夜那辆补过轮的车，过河后再没回来。", False
            return "天亮了，屋檐的水落成一滴一滴。", False
        if kind == "vespers":
            if self.flags.get("wick") in ("sunsteel","substitute"):
                return "礼拜堂敲过晚祷钟。灯芯已备好，广场上的人把灯座周围让出来。", True
            return "礼拜堂敲过晚祷钟。广场的人开始传灯，留给炉膛的时间只剩半个钟头。", True
        if kind == "ceremony":
            if (self._holder(e.STEEL) in (e.MIRA,e.FORGE) and
                    self.flags.get("steel_returned_at", self.clock) <= e.CEREMONY - 15):
                self._forge_steel()
            return "点灯的正钟响了。台上的人等着最后一声钟歇下。", False
        return "", False

    def _advance(self, target: int, allow_interrupt: bool = True, *, walking=False) -> tuple:
        target = max(self.clock, min(e.CEREMONY, target))
        beats = []
        moments = list(e.MOMENTS)
        moments.extend((row["at"],"arranged_meeting") for row in self.state.get("meetings",{}).values())
        if self.flags.get("guard_due",0) > self.clock:
            moments.append((self.flags["guard_due"] - 14,"guard_at_cart"))
            moments.append((self.flags["guard_due"],"guard_returns"))
        moments.extend((r["due"], "message_delivered") for r in self.state["rumors"] if not r["delivered"])
        due = sorted({entry for entry in moments if self.clock<entry[0]<=target})
        for moment,events in groupby(due,key=lambda entry:entry[0]):
            note_relay.before(self,moment,beats,observable=not walking)
            self.state["clock"] = moment
            stop_here = False
            for _,key in events:
                self.state["events"].append({"id":key,"at":moment})
                if key == "arranged_meeting":
                    sign = meetings.encounter(self)
                    if sign:
                        beats.append(sign)
                        stop_here = True
                    continue
                if key == "guard_at_cart":
                    if self._holder(e.STEEL) == "cart":
                        self.learn("guard_report",e.GUARD,"亲历")
                    sign, interrupt = "", False
                elif key == "guard_returns":
                    sign, interrupt = "", False
                    if e.GUARD in self.present and self.knows(e.GUARD,"guard_report"):
                        self.learn("guard_report",e.PLAYER,"托马斯当面转告")
                        sign = "托马斯掀开湿斗篷，摊出一小片油纸。“罗谢货栈，货名空着。我抄下签就回来了。光凭这个我扣不了车。”"
                    elif e.GUARD in self.present:
                        sign = "托马斯跑回来，空手抹了一把脸。“我到林口时，已经没人守着货了。”"
                elif key == "message_delivered":
                    sign, interrupt = self._deliver_word(), False
                else:
                    sign, interrupt = self._event(key)
                    self.remember_signal(key,sign)
                if sign:
                    beats.append(sign)
                stop_here = stop_here or (allow_interrupt and interrupt)
            if stop_here and moment<target:
                note_relay.encounter(self,beats)
                return beats, True
        note_relay.before(self,target,beats,observable=not walking)
        self.state["clock"] = target
        if not walking:
            note_relay.encounter(self,beats)
        return beats, False

    def _travel(self, destination: str, beats: list, *, moving_only: bool) -> bool:
        for stop in self._route(destination):
            cost = 14 if e.FOREST in (self.location, stop) else 5
            signs, interrupted = self._advance(self.clock + cost,walking=True)
            beats.extend(signs)
            if interrupted:
                beats.append("你在"+self.location_name()+"停住，还没走到"+self.seed["locations"][destination]["name"]+"。")
                return True
            if self.location == e.SQUARE and self.flags["kids"] == "watching":
                self.flags["kids"] = "left"
                self.state["memories"][e.KIDS].append({"at":self.clock,"speaker":"亲历","text":"赛伦看了一半离席，小栀还为他留着台前的位置。"})
            self.state.pop("site",None)
            self.leave_observers()
            self.state["location"] = stop
            note_relay.encounter(self,beats)
            meeting = meetings.encounter(self)
            if meeting:
                beats.append(meeting)
        arrival = self._arrival(destination)
        if arrival:
            beats.append(arrival)
        else:
            beats.append(self.seed["locations"][destination]["name"] + " · " + self.player_view()["time"])
        self.state["visits"][destination] = self.state["visits"].get(destination,0) + 1
        if self.state["marks"].get(destination):
            beats.append("之前留下的记号仍在：" + "、".join(self.state["marks"][destination]) + "。")
        return False

    def _arrival(self, loc: str) -> str:
        if self.clock == e.CEREMONY and loc == e.SQUARE:
            return "广场的石台只给掌灯的人留了一条缝。最前排的孩子踮起了脚。"
        if loc == e.FORGE and e.MIRA not in self.present:
            return "铁匠铺门上挂了锁，炉窗里还透着一点红。"
        if loc == e.FOREST and self.flags.get("mira_searching"):
            return "树根沿着湿泥露出半截。林口有人提灯照地。"
        if loc == e.TAVERN and e.GUARD not in self.present:
            return "窗边的凳子空着。酒账摊在桌上，纸角给墨水瓶压着。"
        if self.state["visits"].get(loc):
            return ""
        if loc == e.FORGE:
            if self.flags["wick"] != "none":
                return "铁匠铺的钳口夹着一片薄灯芯，刃边刚用油石磨过。"
            return "风箱没拉，炉心还红着。一只盖子掀开的锁箱搁在米拉的砧座上。"
        if loc == e.FOREST:
            return ("林边已经放亮。泥水退下去，露出一道新碾出来的窄辙。"
                    if self.clock >= e.DAWN else "石子路在黑松林边断了。第一道车辙斜切进松针底下。")
        return {e.SQUARE:"井栏边有人支起几张矮凳，还空着一张。",
                e.CELLAR:"地窖木梯的最后一阶是湿的。香盐架西侧，砖上露出半圈新磨的白边。",
                e.CHAPEL:"礼拜堂的木门虚掩着。祭坛旁的香炉只剩短短两截干香。",
                e.TAVERN:"酒馆门口横了一把刮泥刀，窗边有人拿酒账垫着写巡更簿。"
                }.get(loc,self.seed["locations"][loc]["name"] + "到了。")

    def _forge_steel(self) -> None:
        self.flags["wick"] = "sunsteel"
        self._give(e.STEEL, "wick",where=(e.FORGE,None))
        self.state["items"]["sunsteel_wick"] = {"name":"日耀钢灯芯","holder":e.MIRA}
        self.flags["mira_searching"] = False
        self.state["memories"][e.MIRA].append({"at":self.clock,"speaker":"亲历","text":"我已经锻成真钢灯芯，钢锭已作灯芯。"})

    def _finish(self) -> str:
        flags = self.flags
        kind = flags["wick"]
        if kind == "sunsteel":
            title = "三道錾痕"
            lines = ["米拉亲手把那根带三道錾痕的灯芯推进灯座。灰烬灯亮起来，棚下的人眯起眼，重新看清彼此的脸。"]
        elif kind == "substitute":
            title = "借来的白昼"
            if flags.get("wick_fitted"):
                lines = ["阿拉里克解下量过灯座的棉线，米拉把铜芯卡进两齿之间。亮光稳稳落到井栏，外圈的人从孩子们手里接过手灯。"]
            else:
                lines = ["铜丝上的符文一截接一截亮起。今晚这盏灯只照到井栏，井栏边的人把手灯递给了外圈的人。"]
        else:
            title = "灯熄之后"
            lines = ["空灯座里那点普通火苗终于熄了。石台下传来一声刮擦，最前排的人后退半步。"]
        lines[:0] = self.closing_agreements()
        if flags["kids"] == "stayed":
            lines.append("小栀认出你，朝你点点头。六个孩子抬出纸狼，照排演过的拍子把人群带到背风处。")
        elif flags["kids"] == "left":
            lines.append("小栀披着纸狼皮从台前跑过。昨天给你留的那张矮凳，今天坐着一个抱娃娃的小姑娘。")
        if flags.get("incense_ready"):
            lines.append("阿拉里克把补齐的净化香一束束点开，井下的响声渐渐止住。")
        elif kind == "sunsteel":
            lines.append("灯亮以后，井绳上的霜一寸寸退去。")
        elif kind == "substitute":
            lines.append("石缝里仍有一丝冷气；牧师提笔写下换灯的时日。")
        if flags.get("ron_witness"):
            if self._holder("reserve_key") == e.RON:
                self._give("reserve_key",e.HEAD)
                lines.append("罗恩把备用钥匙交到村长掌心，站在广场上说完了自己的名字和那笔钱。")
            else:
                lines.append("罗恩亮出腰带上空着的铜扣，站在广场上说完了自己的名字和那笔钱。")
        if flags.get("harlan_caught"):
            lines.append("哈兰的货签和货车一起留作了证物，托马斯收起出村的放行条。")
        elif self._holder(e.STEEL) == "outside":
            lines.append(self.known_account("departed_cart"))
        elif self._holder(e.STEEL) == e.PLAYER:
            lines.append("你衣袋里的钢锭还硌着腿。米拉的炉子已经冷了。")
        if flags.get("announced"):
            lines.append("人群早已听过你的说法。有人要求对账，也有人把孩子往自己身边拢。")
        if flags.get("watch_inquiry"):
            lines.append("奥尔德在灯座边摆了一张小桌。散场的人经过，他挨个请昨夜值更的人留下核押。")
        elif flags.get("case_recorded"):
            lines.append("散场以后，奥尔德把签过名的记录摊在桌上。有人留下来，等着听这件事怎么了结。")
        if self.state["relationships"][e.MIRA]["betrayed"]:
            lines.append("散场时，你跟米拉走到同一个屋檐下。她看见了你，转身去帮牧师收灯。")
        elif self.state["relationships"][e.MIRA]["helped"]:
            lines.append("散场时米拉留在台阶边，等你一块儿走回铺子。")
        lines.extend(self.epilogues())
        lines.extend(self.epilogues(afterward=True))
        ending = {"title":title,"text":"\n\n".join(lines)}
        self.state["ending"] = ending
        return ending["text"]

    def _ledger(self, action: str) -> tuple:
        items = self.state["items"]
        at_counter = self.location == e.FORGE and e.MIRA in self.present
        holding = self._holder(e.LEDGER) == e.PLAYER
        rel = self.state["relationships"][e.MIRA]
        if not holding and (not at_counter or self._holder(e.LEDGER) != e.FORGE):
            return "这里没有能翻看的原账。", "blocked"
        if action == "pledge":
            if self._holder(e.LETTER) != e.PLAYER:
                return "封信已经押过，不能再押第二次。", "blocked"
            self._give(e.LETTER, e.MIRA)
            self._read_signature(e.MIRA)
        if not holding and self._holder(e.LETTER) != e.MIRA and (rel["betrayed"] or not (rel["promises"] or rel["helped"])):
            return "米拉按住封皮，朝你手里的学院封信抬了下下巴。要看账，得有个担保。", "cost"
        first_warning = not self.flags.get("payment_warning")
        self.flags["payment_warning"] = True
        self._discover("payment")
        detail = self.state["facts"]["payment"]["text"]
        if first_warning and at_counter:
            detail += "米拉把账页朝你转了转。“念出去，明天村里就该有人问，我收了多少。”"
        if action == "borrow":
            if holding:
                return "原账就在你手里。", "success"
            if self._holder(e.LETTER) != e.MIRA:
                return "米拉把账推到灯下，手还按在封皮上。带走整本，得把封信留下。", "cost"
            self._give(e.LEDGER,e.PLAYER)
            rel["helped"] = not rel["betrayed"]
            return "封信留在米拉抽屉里，原账交到你手上。" + detail, "success"
        if action in ("copy","pledge"):
            if e.COPY in items and self._holder(e.COPY) != e.PLAYER:
                return detail + "先前抄下的那张纸已经换了手。", "cost"
            if self._holder("paper") != e.PLAYER and self._holder(e.COPY) != e.PLAYER:
                return detail + "你伸手找纸，纸已经送出去了。", "cost"
            if e.COPY not in items:
                self._give("paper", "used")
                self._record_ledger_sheet(e.COPY,newly_copied=True)
            rel["helped"] = not rel["betrayed"]
            owner = "原账仍在你手里。" if holding else "米拉当着你的面把原账锁回抽屉。"
            copied = detail if first_warning else "抄条上落下最后一个字。"
            return ("封蜡信件押在抽屉底下。" if action == "pledge" else "") + copied + owner, "success"
        return detail, "success"

    def _catch(self, technique: str) -> tuple:
        holder = self._holder(e.STEEL)
        if holder == e.CELLAR and self.location == e.CELLAR:
            if technique in ("detect","hand","stealth","light") or self.knows(e.PLAYER,"tunnel") or self.knows(e.PLAYER,"wrapped_steel"):
                self._give(e.STEEL, e.PLAYER)
                return "香盐架下的蓝布包里压着一块钢锭，侧边錾了三道短纹。钢锭到了你手里。", "success"
            return self._discover("tunnel") + "布包卡在架脚下，暗处还有第二道木闩。", "cost"
        if holder == "outside":
            return "渡口只剩系缆的木桩，车和钢锭已经过河。", "missed"
        if holder in (e.PLAYER,e.MIRA,e.FORGE,"wick"):
            return "钢锭已经收回。", "success"
        if self.location != e.FOREST or holder != "cart":
            return "这里还够不着运货的人。林边的小路通往渡口。", "blocked"
        if self.clock >= e.CURTAIN and not (self.knows(e.PLAYER,"cart_mark") or self.knows(e.PLAYER,"witness") or technique == "detect"):
            return self._discover("cart_mark") + "车已过了第一道岔口，辙印还新。", "cost"
        if (technique in ("illusion","hand","evidence","detect","stealth","bargain","force") or self.knows(e.PLAYER,"cart_mark")
                or self.state["diversions"].get(e.HARLAN, 0) > self.clock):
            approach = self.approach_item(e.STEEL)
            self._give(e.STEEL, e.PLAYER)
            witnesses = self.present
            if e.HARLAN in witnesses and (technique in ("evidence","illusion","force") or self.flags.get("cart_alert")):
                self.flags["harlan_caught"] = True
            detail = self._discover("caught")
            for who in witnesses:
                self.learn("caught", who, "亲眼看见钢锭与箱下的货签")
            responses = {"illusion":"两束假的巡灯挡在渡口，车夫拉紧缰绳，车轮陷进泥槽。",
                         "hand":"篷布无风掀起一角，车夫下意识踩住刹木。",
                         "detect":"测魔仪的针偏向后轴，那儿的木箱比旁边多一道新钉。",
                         "stealth":"马车在软泥里停住时，篷布被悄悄掀开。"}
            return approach + responses.get(technique,"车被拦在渡口内。") + detail, "success"
        self.flags["cart_alert"] = True
        return self._discover("cart_mark") + "车夫缩短缰绳，催马绕进岔路。", "setback"

    def _identify_returned_steel(self) -> str:
        if self.knows(e.PLAYER,"confirmed:steel_marks/"+e.MIRA):
            return ""
        verdict,_ = self.examine_together({"action":"witness","exhibit":"steel_marks","target":e.MIRA})
        return verdict

    def _prepare(self, item: str, technique: str) -> tuple:
        if item == e.INCENSE:
            here = self._holder(e.INCENSE)
            if self.location == e.CELLAR and here == e.CELLAR:
                self._give(e.INCENSE, e.PLAYER)
                return "油布底下的净化香还是干的。你带走一整束。", "success"
            if here == e.PLAYER and self.location in (e.CHAPEL,e.SQUARE) and e.PRIEST in self.present:
                self._give(e.INCENSE,e.PRIEST)
                self.flags["incense_ready"] = True
                self.learn("need_incense",e.PLAYER,"亲手交付")
                return "牧师解开香束，把干燥的内芯留给点灯时用。", "success"
            return "干香在礼拜堂地窖，须取出交给牧师。", "blocked"
        if self.clock >= e.CEREMONY:
            return "正钟已经敲响，来不及再起炉。", "missed"
        if self.location != e.FORGE or e.MIRA not in self.present:
            return "锻灯芯得用米拉铺里的炉子，也得有人掌钳。", "blocked"
        if self.clock + 15 > e.CEREMONY:
            return "炉门前的炭还没红透，正钟已经只差几分钟。先准备好的灯芯才赶得上。", "missed"
        if self.flags["wick"] == "sunsteel":
            return "真钢灯芯已经锻好，炉边还留着锤印。", "success"
        if self._holder(e.STEEL) in (e.PLAYER,e.MIRA,e.FORGE):
            verdict = self._identify_returned_steel()
            self._forge_steel()
            self.state["relationships"][e.MIRA]["helped"] = True
            return verdict+"米拉夹住带纹的那头，把另一端锤薄、折成灯芯。", "success"
        if self.clock >= e.DAWN and (item == "substitute_wick" or technique in ("light","detect","illusion")):
            self.flags["wick"] = "substitute"
            self.testimony_fact("substitute_wick_ready","米拉和你已经做成刻符铜灯芯。","player","亲手锻制")
            self.learn("substitute_wick_ready",e.MIRA,"亲手锻制")
            self.state["items"]["substitute_wick"] = {"name":"刻符铜灯芯","holder":e.MIRA}
            self.state["relationships"][e.MIRA]["helped"] = True
            if self._holder("wick_cord") in (e.PLAYER,e.MIRA,e.FORGE):
                self.flags["wick_fitted"] = True
                self._give("wick_cord",e.MIRA)
                self.learn("wick_measure",e.MIRA,"赛伦带来灯座尺寸")
                return "米拉把铜丝绕到线结处，拿锉刀修掉半分。你刻的光符刚好扣在灯座两齿之间。", "success"
            return "真钢的槽位里嵌进一圈细铜丝。试到第三次，刻下的光符才在冷炉里维持住。", "cost"
        return "米拉把一截铜丝弯成灯座的形状。若钢回不来，天亮后还能试一次刻符代光。", "blocked"

    def _confront(self, target: str, technique: str, p: dict) -> tuple:
        if target not in (e.RON,e.HARLAN):
            return "质问落在旁人身上，没能对上运货的账。", "blocked"
        explicit = p.get("evidence", [])
        explicit = explicit if isinstance(explicit, list) else []
        if p.get("fact"):
            explicit = [*explicit, p["fact"]]
        if p.get("item") in (e.LEDGER, e.COPY) and self._holder(p["item"]) == e.PLAYER:
            explicit = [*explicit, "payment"]
        shown = self.state["presented"].setdefault(target, [])
        for fact in explicit:
            if isinstance(fact,str) and fact in ("payment","witness","tunnel","caught","confession","cart_mark","missing_signature","cart_cargo","key_receipt","guard_report") and self.knows(e.PLAYER,fact):
                if fact not in shown:
                    shown.append(fact)
                self.learn(fact,target,"玩家当面出示证据")
        evidence = shown
        enough = ("caught" in evidence or len(evidence) >= 2 or
                  (technique == "bargain" and bool(explicit) and bool(evidence) and target == e.RON))
        if target == e.RON and enough:
            self.flags["ron_witness"] = True
            self.learn("confession", e.RON, "亲历")
            return self._discover("confession"), "success"
        if target == e.HARLAN and ("caught" in evidence or (enough and "confession" in evidence)):
            self.flags["harlan_caught"] = True
            return "账款、钥匙与货签终于对上。哈兰松手，把放行条放在了地上。", "success"
        if evidence:
            if target == e.RON:
                self.flags["ron_offered_lock"] = True
            return ("罗恩把钥匙塞进袖口，愿意带你认侧门的锁，但坚持说自己没有搬过货。"
                    if target == e.RON else "哈兰翻到空着的货名栏，要你指给他看交的是哪种货。"), "cost"
        if target == e.RON:
            self.learn("key_receipt",e.PLAYER,"罗恩当面翻开领钥簿")
            return "罗恩把钥匙攥进手心，只翻开画过押的那页。末行是他自己的押记，领用人和归还时辰空着。","setback"
        return "哈兰把盐和布的货单平摊在桌上，要你指出是哪一笔。","setback"

    def _inspect(self, item: str, fact: str, technique: str, *, following=False) -> tuple:
        if self.location == e.TAVERN and fact == "missing_signature":
            return self._discover(fact), "success"
        if self.location == e.FOREST and fact == "cart_cargo" and self._holder(e.STEEL) == "cart":
            if self.state.get("site") != "ferry":
                return self._discover("cart_mark") + "车不在林口，窄辙一直往渡口去。", "cost"
            if self.knows(e.PLAYER, "cart_cargo"):
                return "先前拨开的盐袋旁，箱角那三道錾纹还露着。车夫伸手去够刹木。", "cost"
            self.flags["cart_alert"] = True
            self._discover("cart_mark")
            return self._discover(fact), "success"
        if item in (e.LEDGER,e.COPY) or fact == "payment":
            if self._holder(e.COPY) == e.PLAYER and item == e.COPY:
                return self._discover("payment"), "success"
            return self._ledger("inspect")
        if item == e.INCENSE:
            holder = self._holder(item)
            if holder == e.PLAYER:
                return "隔着手里的油布能摸到干香的硬梗，扎绳还捆着。", "success"
            if holder == self.location or holder in self.present:
                return "油布松开的一角露着一束干香，香梗末端没有受潮。", "success"
            if holder == "altar" and (self.location == e.CHAPEL or
                    self.location == e.SQUARE and self.clock >= e.CEREMONY):
                return "净化香已经插在炉灰里，灰面上还留着压紧香脚的指印。", "success"
            return "手边没有可以查看的香束。", "blocked"
        if item == e.STEEL and self._holder(item) == e.PLAYER:
            return "你把手里的银亮金属转过一个角度。棱边三道錾纹并列，中间那道更深。", "success"
        if self.location == e.CELLAR:
            if item == e.STEEL and self._holder(item) != e.CELLAR:
                return "你低下身往架脚看，蓝布里已经没有那块金属了。", "success"
            if self.knows(e.PLAYER, "tunnel") or technique == "detect":
                if self._holder(e.STEEL) == e.CELLAR:
                    if self.knows(e.PLAYER,"wrapped_steel"):
                        return "门背后是一条斜坡，坡顶能看见黑松枝。蓝布包还卡在架脚；绳结就系在你这边。", "success"
                    prefix = "测魔仪的针停在香盐架的脚边。" if technique == "detect" else "木门推开半扇，门沿剐开了架脚下的布包。"
                    return prefix + self._discover("wrapped_steel"), "success"
                return "木门外是往林边去的矿道。车轴把墙上的油蹭掉了一道，地上只剩一块空蓝布。", "success"
            return self._discover("tunnel"), "success"
        if self.location == e.CHAPEL:
            self.learn("incense_list",e.PLAYER,"亲眼读木梯口的清单")
            if self.flags.get("incense_ready"):
                return "祭坛后两块地板的缝没有积灰。木梯口挂着清单，干香那一栏已经勾了。", "success"
            return "祭坛后两块地板的缝没有积灰，木梯通向地窖。清单上干香一栏空着。", "success"
        if self.location == e.FORGE:
            if technique == "detect":
                self._discover("locks")
                return "针尖挨过锁眼又靠回零刻度。箱子上没留下施法的痕迹，锁舌也是好的。", "success"
            return self._discover("locks"), "success"
        if self.location == e.FOREST:
            if following and self._holder(e.STEEL) == "cart":
                self._discover("cart_mark")
                self.approach_item(e.STEEL)
                return "你循着窄辙走到渡口。补过铁箍的车停在跳板前，车夫的手搭在刹木上。", "success"
            if self.knows(e.PLAYER,"cart_mark"):
                if self._holder(e.STEEL) == "cart":
                    if self.state.get("site") != "ferry":
                        return "林口的窄辙绕过一带低枝，往渡口去了。站在这里看不见车上的货。", "success"
                    if self.knows(e.PLAYER,"cart_cargo"):
                        return "挑开的篷角搭在车栏上，木箱侧面的货签露在外头。","success"
                    prefix = "测魔仪指向车底的木箱。" if technique == "detect" else "补过铁箍的车就停在跳板前。"
                    return prefix + "车夫的手搭在刹木上，篷布的一角还没扎紧。", "success"
                if self._holder(e.STEEL) == "outside":
                    return "两道轮印断在河水里。对岸的码头已经收了跳板。", "missed"
                if self.clock < e.WHEELS and self._holder(e.STEEL) == e.CELLAR:
                    return "泥槽底下积着雨水，还没有新轮印压过。渡口的跳板正空着，从这儿听得到林口的动静。", "success"
                return "两行辙印在渡口拐了弯，再没有第三辆车的痕迹。", "success"
            return self._discover("cart_mark"), "success"
        if self.location == e.TAVERN:
            return self._discover("missing_signature"), "success"
        return "广场东边是铁匠铺，西边的纸狼戏台刚支起来。湿石板保不住脚印。", "success"

    def _talk(self, p: dict, action: str, target: str) -> tuple:
        fact = p.get("fact","")
        if target == e.RON and p.get("topic") == "borrower":
            self.learn("key_receipt", e.PLAYER, "罗恩出示领钥簿")
            if self.knows(e.PLAYER,"confession"):
                return "罗恩垂下眼。“先前说过，我收了钱，门是我开的。这句我认。”", "unconfirmed"
            return "罗恩把拇指从空格上移开。“这儿没签名，你要我填谁？押是我的，这个我认。”", "unconfirmed"
        if target == e.GUARD and self.knows(e.GUARD,"guard_report") and not self.knows(e.PLAYER,"guard_report"):
            self.learn("guard_report",e.PLAYER,"托马斯当面转告")
            return "托马斯把油纸递过来。“林口那辆车，货名空着。这是我从单子上抄的罗谢货签。”", "success"
        if target == e.KIDS and self.flags["kids"] == "stayed":
            return self._discover("witness"), "success"
        if target and fact in self.state["facts"] and self.knows(target, fact):
            guarded = {e.MIRA:{"payment"},e.RON:{"tunnel"},e.HARLAN:{"payment","tunnel","cart_mark"},e.KIDS:{"witness"}}
            if fact not in guarded.get(target,set()) or self.knows(e.PLAYER,fact):
                already_known = self.knows(e.PLAYER,fact)
                self.learn(fact,e.PLAYER,"听" + self.name(target) + "说")
                testimony = self.seed.get("testimony",{}).get(fact,{}).get(target)
                if testimony:
                    return testimony, "success"
                if fact == "ron_rounds":
                    if e.RON in self.present:
                        return "那串备用钥匙碰了一下桌腿。罗恩就在跟前。", "success"
                    return "“罗恩管领钥匙的簿子。天亮堂时他常在酒馆，入了夜，就去礼拜堂找他。”", "success"
                if fact == "ritual_custody" and target == e.PRIEST:
                    return "阿拉里克推开祭柜。“灯座你看得见。我从米拉手里接的是打好的灯芯，原钢不进这扇门。”", "success"
                if fact == "wick_measure" and target == e.PRIEST:
                    if "wick_cord" in self.state["items"]:
                        return "阿拉里克伸出两根手指，比着两齿之间的距离。“先前那根线，两个结之间正好这么宽。”", "success"
                    self.state["items"]["wick_cord"] = {"name":"量灯座的结绳","holder":e.PRIEST}
                    self._give("wick_cord", e.PLAYER)
                    return "阿拉里克拿棉线绕过灯座，在线头打了两个结。“把这个尺寸带给米拉。让她绕铜丝时，把线结算进去。”", "success"
                if fact == "tunnel" and target == e.PRIEST:
                    return "阿拉里克指了指祭坛背后。“下木梯，往西。昨晚我听见门轴响，今早去看，门上多了油，脚底还绊了根蓝绳。”", "success"
                if fact == "key_register" and target == e.MIRA:
                    return "米拉把锁舌推到底。“我锁的。备用钥匙谁来领，归罗恩记。到底给了谁，你得跟他对。”", "success"
                if fact == "need_incense" and target == e.PRIEST:
                    if self.flags.get("incense_ready"):
                        return "阿拉里克掸掉袖口的香灰。“香备齐了，等钟响。”", "success"
                    return "“香炉还空着。地窖油布底下那一把，你摸摸受潮没有。”", "success"
                if fact == "key_receipt" and target == e.RON:
                    if already_known:
                        return "罗恩松开压住簿页的手。“押是我画的。领用人这里没写，你看清楚了？”", "success"
                    return "罗恩从衣袋里摸出一本窄簿，拇指压在末行。他的押还在，旁边留给领用人和还钥时辰的两格都是空的。", "success"
                if fact == "missing_signature" and target == e.GUARD:
                    return "托马斯用拇指按住空栏。“这一更我在井边交的班。接班的人到没到侧门，我没跟去看。这一笔我不能替人补。”", "success"
                return self.name(target) + "说起这件事。" + self.state["facts"][fact]["text"], "success"
        if target == e.MIRA and self.location == e.FOREST and self.flags.get("mira_searching"):
            rel = self.state["relationships"][e.MIRA]
            if rel["betrayed"]:
                return "米拉自己拿着灯，只空出一只手，把铁钩伸向泥里的深辙。", "cost"
            if rel["helped"]:
                return "灯光落在一处岔口。米拉把靠河的那一边留给你查看。", "success"
            return "米拉还没把铁钩交给外人，先空出一块能站稳的干地。", "success"
        if target and p.get("topic") == "case":
            return {
                e.MIRA:"米拉摇摇头。“我只认我亲手上的锁。别人的脚程，我做不了证。”",
                e.RON:"罗恩把领钥簿合上。“没记下来的那一格，我现在填谁都不合规矩。”",
                e.HARLAN:"哈兰把两手摊开。“拿单子来。一箱一箱对，你问的是哪一票？”",
                e.SCOUT:"奈娅蹲下看了眼脚边。“我认辙。没见着人，不报名字。”",
            }.get(target, self.name(target)+"摇头。“这件事我没亲眼见过。”"), "unconfirmed"
        if target:
            return "", "heard"
        return "周围的人各忙各的，话没有落到谁耳朵里。", "quiet"

    def _read_signature(self, who: str) -> str:
        alias = next((f for key,f in self.state["facts"].items()
                      if key.startswith("alias:") and f["truth"] == "false_claim" and self.knows(who,key)),None)
        if alias:
            rel = self.state["relationships"][who]
            rel["betrayed"] = True
            line = "封信上的学院署名“" + self.name(e.PLAYER) + "”与先前自报的名字不符。"
        else:
            line = "封蜡底下有学院的署名“" + self.name(e.PLAYER) + "”。"
        self.state["memories"][who].append({"at":self.clock,"speaker":"亲眼看见","text":line})
        return line

    def keep_reviewed_item(self, item, who):
        if item == e.STEEL and who == e.MIRA:
            return self._return_item(item,who)
        return super().keep_reviewed_item(item,who)

    def _return_item(self, item: str, target: str) -> tuple:
        holder = self._holder(item)
        if item == e.LETTER and holder == e.MIRA and e.MIRA in self.present:
            if self._holder(e.LEDGER) == e.PLAYER:
                return "米拉指了指你手里的原账。账归柜，押的信才能取回。", "blocked"
            self._give(e.LETTER,e.PLAYER)
            return "米拉递回学院封信，封蜡上一道细纹还在。", "success"
        if holder != e.PLAYER:
            return "手头并没有这件东西。", "blocked"
        if item == e.INCENSE:
            return self._prepare(item, "plain")
        if item in (e.STEEL, e.LEDGER, e.COPY):
            if e.MIRA not in self.present:
                return "米拉不在这里，物件仍归你保管。", "blocked"
            verdict = self._identify_returned_steel() if item == e.STEEL else ""
            self._give(item,e.FORGE if item == e.LEDGER and self.location == e.FORGE else e.MIRA)
            self.state["relationships"][e.MIRA]["helped"] = True
            if item == e.STEEL:
                self.flags["steel_returned_at"] = self.clock
                self.flags["mira_searching"] = False
                if self.location != e.FORGE:
                    return verdict+"米拉接过钢锭，掂出分量，把提灯拨向回铺子的路。", "success"
                return verdict+"米拉用炉钳接住钢锭，把它放到炉门前预热。", "success"
            return "米拉点清页码，把账收好。", "success"
        if target in self.present:
            self._give(item,target)
            return self.name(target) + "收下了" + self.state["items"][item]["name"] + "。", "success"
        return "东西还在你手里。", "blocked"

    def _share(self, p: dict, target: str) -> tuple:
        source = str(p.get("source") or e.PLAYER)
        fact = str(p.get("fact") or "")
        if source != e.PLAYER and source not in self.present:
            return "传话人不在场，话尚未带到。", "blocked"
        if target not in self.present or not self.knows(source, fact):
            return "眼前的人没能从知情者那里听到这条消息。", "blocked"
        receivers = [target] if p.get("private") or p.get("technique") == "message" else self.present
        if target == e.HEAD and source == e.PLAYER and fact in ("confession","caught"):
            cited = p.get("evidence",[])
            for person in receivers:
                for key in ("caught","confession"):
                    if (key == fact or isinstance(cited,list) and key in cited) and self.knows(source,key):
                        self.learn(key,person,"赛伦当面交代")
            self.flags["case_recorded"] = True
            return "奥尔德把你带来的凭据一一记下，署上自己的名字。“散场以后，在我这桌对。现在先给人留条点灯的路。”", "success"
        for person in receivers:
            by = "来访者" if source == e.PLAYER else self.name(source)
            self.learn(fact, person, "听" + by + "转告")
        if source != e.PLAYER and not p.get("private"):
            self.learn(fact,e.PLAYER,"听" + self.name(source) + "转告")
        if source == e.PLAYER and fact == "payment" and target != e.MIRA and e.MIRA in receivers:
            self.state["relationships"][e.MIRA]["betrayed"] = True
        if fact == "missing_signature" and target == e.HEAD:
            self.flags["watch_inquiry"] = True
            return "奥尔德在那一栏旁做了个记号。“明晚人在广场，我挨个核押。这页给我留着。”", "success"
        return "消息在" + self.name(target) + "这里有了来路。", "success"

    def _recently_arrived(self, beats: list) -> None:
        if e.MIRA not in self.present or not self.flags.get("mira_searching") or self.location != e.FOREST:
            return
        rel = self.state["relationships"][e.MIRA]
        if rel["betrayed"]:
            response = "米拉看清是你，手掌盖住灯焰，不肯把挂钥匙的腰带让到你跟前。"
        elif rel["helped"]:
            response = "她从挎包里翻出第二盏灯，在自己那盏上借了火。"
        elif not rel["met"]:
            response = "米拉用铁钩在两人中间横了一下，先问来人的姓名。"
        else:
            response = "米拉看见熟面孔，抬了抬灯。"
        if self.flags.get("forest_greeting") != response:
            beats.append(response)
            self.flags["forest_greeting"] = response

    def _lantern(self, item: str) -> tuple:
        if self.location != e.FOREST or e.MIRA not in self.present:
            return "这儿没有米拉那盏探路灯。", "blocked"
        if self._holder("spare_lantern") == e.PLAYER or self._holder("mira_lantern") == e.PLAYER:
            return "灯已经在你手上，铜柄还有余温。", "success"
        rel = self.state["relationships"][e.MIRA]
        if rel["betrayed"]:
            return "米拉自己提着灯。“账是我让你看的。你把我的名字念给多少人听了？”", "blocked"
        if not rel["helped"]:
            return "米拉只把灯往前挪了一尺。“你是哪家的？我认得村里所有上山的靴子。”", "cost"
        if self._holder("spare_lantern") == e.MIRA:
            item = "spare_lantern"
        self._give(item,e.PLAYER)
        return "灯柄落进你手里。“你照着前头，我看辙。”", "success"

    def _action(self, action: str, p: dict, target: str, audience: list) -> tuple:
        item = str(p.get("item") or "")
        fact = str(p.get("fact") or "")
        technique = str(p.get("technique") or "plain")
        if action in scene_observation.ACTIONS:
            return scene_observation.apply(self,p,p["_input"])
        if action=="arrange_meeting":
            return meetings.arrange(self,p)
        if action == "tell_observation":
            return self.tell_observation(p)
        if action in ("witness","identify","testify","read_exhibit","read_group","transcribe","show_copy"):
            return self.examine_together(p,p.get("_rule_text",p["_input"]))
        if action in ("lend","reclaim"):
            return self.loan(p,p.get("_rule_text",p["_input"]))
        if action == "agreement":
            return self.negotiate(p,p["_input"],authorization=p.get("_rule_text"))
        if action == "fold":
            return self.fold(p,p["_input"])
        if action in self.note_actions:
            return self.written_action(p,p["_input"])
        if action == "story_rule":
            return self.enact(p.get("rule"),p.get("item"),words=p.get("_rule_text",p["_input"]))
        if action == "reflect":
            clues = self._facts_for(e.PLAYER)
            return next((f["text"] for f in reversed(clues) if f["id"] == fact),
                        clues[-1]["text"] if clues else "四周暂时安静。"), "success"
        if action == "hail_cart":
            return vehicle_encounter.settle(self,{"vehicle":"freight_cart","mode":"employer"},p["_input"])
        if action == "vehicle_stop":
            return vehicle_encounter.settle(self,p,p["_input"])
        if action == "dispatch":
            if e.GUARD not in self.present:
                return "托马斯不在跟前，这句话没人替你带走。", "blocked"
            if self.knows(e.GUARD,"guard_report"):
                self.learn("guard_report",e.PLAYER,"托马斯当面转告")
                return "托马斯展开那张抄了货签的油纸。“我查过这一辆。罗谢货栈，货名空着。”", "success"
            if self._holder(e.STEEL) != "cart" or self.clock + 14 >= e.GONE:
                return "托马斯侧耳听了听。“眼下没车能截在这头。得有车影，我才知道拦哪一辆。”", "missed"
            self.flags["guard_due"] = self.clock + 28
            return "托马斯把巡更梆子搁在井沿，独自往林口跑去。“你在这儿等，我去看货单。”", "success"
        if item in ("spare_lantern","mira_lantern") and action in ("ask","borrow","talk"):
            return self._lantern(item)
        if (action == "copy" and item == "key_register_book") or (action == "borrow" and item == "reserve_key"):
            if e.RON not in self.present:
                return "钥匙和领钥簿都随罗恩带着。", "blocked"
            if item == "reserve_key":
                if not self.flags.get("ron_witness"):
                    return "罗恩捂住那串钥匙。“信上的印我认。钥匙交出去，领用人这一栏谁来签？”他把领钥簿翻到押记那一页。", "cost"
                if self._holder("reserve_key") != e.RON:
                    return "罗恩翻过腰带，挂钥匙的扣已经空了。", "blocked"
                self._give("reserve_key",e.PLAYER)
                return "罗恩解开铜扣，把备用钥匙递到你掌心。", "success"
            if "key_note" in self.state["items"] and self._holder("key_note") != e.PLAYER:
                return "先前的领钥簿抄条已经换了手。罗恩手上只有原簿。", "cost"
            if self._holder("paper") != e.PLAYER and self._holder("key_note") != e.PLAYER:
                return "罗恩把簿子朝你挪过来。手头没有空纸，末行的押记和两处空栏仍看得清。"+self._discover("key_receipt"), "cost"
            if self._holder("key_note") != e.PLAYER:
                self._give("paper","used")
                self._record_ledger_sheet("key_note",newly_copied=True)
            self._discover("key_receipt")
            if "作证" in p.get("_input",""):
                return "罗恩把你的抄条贴着原簿一格格对过去。“空的地方你都留着了。我只认这张纸跟簿子一样。”他把原簿揣回衣袋。", "success"
            return "末行只抄得下罗恩的押。领用人和还钥时辰，你在纸上也留了两格空白。簿子还在罗恩手里。", "success"
        if action in ("ask","talk"):
            return self._talk(p,action,target)
        if action in ("copy","borrow","pledge") and item in ("",e.COPY,e.LEDGER,e.LETTER):
            if p.get("statement") and e.MIRA in self.present:
                self.state["relationships"][e.MIRA]["promises"].append(str(p["statement"])[:200])
            return self._ledger(action)
        if action in ("return","borrow") and item:
            if action == "borrow" and item == e.INCENSE:
                return self._prepare(item, technique)
            if action == "borrow" and item == e.STEEL:
                return self._catch(technique)
            return self._return_item(item,target) if action == "return" else ("这件物品没有借出。", "blocked")
        if action == "inspect":
            following = p.get("follow") and follow_trace(self.dm_view(),p["_input"]) is not None
            return self._inspect(item,fact,technique,following=following)
        if action == "prepare":
            return self._prepare(item,technique)
        if action == "intercept":
            return self._catch(technique)
        if action == "confront":
            return self._confront(target,technique,p)
        if action == "promise" and target:
            words = str(p.get("statement") or "替对方守住托付的事")[:200]
            rel = self.state["relationships"][target]
            if words not in rel["promises"]:
                rel["promises"].append(words)
            if (target == e.MIRA and not rel["betrayed"] and self.location == e.FORGE
                    and any(term in p["_input"] for term in ("账","保密","预付款","商号","抄","名字不","人名"))):
                return self._ledger("inspect")
            return "", "success"
        if action == "introduce" and audience:
            alias = str(p.get("statement") or "").strip()[:80]
            if not alias or alias not in p["_input"]:
                return "", "blocked"
            key = "alias:" + sha256(alias.encode()).hexdigest()[:10]
            real_name = self.pc.get("name","赛伦·弧光")
            record = self.state["facts"].setdefault(key,{"text":"来人自称“" + alias + "”。",
                                      "truth":"fact" if alias in real_name else "false_claim", "sources":{}})
            self.learn(key,e.PLAYER,"自述")
            for who in audience:
                self.learn(key,who,"听本人自述")
            return record["text"], "success"
        if action == "share" and item == e.LETTER and target in self.present and self._holder(e.LETTER) == e.PLAYER:
            return self._read_signature(target), "success"
        if action == "share":
            return self._share(p,target)
        if action == "announce":
            if self.location != e.SQUARE:
                return "这儿的人声传不到广场。", "blocked"
            if not fact and item in (e.LEDGER, e.COPY):
                fact = "payment"
            disclosed = fact if fact in self.state["facts"] else "steel_missing"
            if not self.knows(e.PLAYER,disclosed):
                return "目前还拿不出能公开的证据。", "blocked"
            if disclosed == "payment":
                if not self.flags.get("payment_warning"):
                    self.flags["payment_warning"] = True
                    return "广场上有人正把你的话往后传。一旦念出商号，米拉迟早会从邻居那里听到。", "cost"
                self._publicize_payment()
            self.flags.update({"announced":True, "opinion":"议论账款" if disclosed == "payment" else "知情，等待交代"})
            for who in self.present:
                self.learn(disclosed,who,"广场亲耳听闻")
            return "广场上的木勺和锤声相继停下。站得近的人把你的话重复给身后的人。", "success"
        if action == "improvise":
            effect = p.get("effect")
            if isinstance(effect, dict) and effect.get("op"):
                return self._improvise(effect, p)
            if technique in ("illusion","stealth","force") and self.location == e.FOREST and self._holder(e.STEEL) == "cart":
                return self._catch(technique)
            if technique in ("detect","light","hand","stealth"):
                return self._inspect(item,fact,technique)
            if technique == "message" and fact:
                return self._share(p,target)
            if technique in ("bargain","evidence") and target in (e.RON,e.HARLAN):
                return self._confront(target,technique,p)
            if self.location == e.SQUARE and e.REHEARSAL <= self.clock < e.CURTAIN and target == e.KIDS:
                self.flags["kids"] = "watching"
                return "纸狼的尾巴重新立起来，小栀给你留了台前的一张凳。", "success"
            if technique == "illusion":
                return "一团虚影按你的手势在雨幕里成形。离它最近的人停下脚步看了一眼。", "success"
            if technique == "message" and target in audience:
                return "近旁的人没听见这句低语。", "success"
            return "眼下缺一个着力点。东西要交给谁，或这道法术要落在哪里，还看不出来。", "uncertain"
        return "手边还缺一件能照这个办法处理的东西。", "uncertain"

    def apply(self, proposal: dict, player_text: str, *, typed=False) -> dict:
        p = proposal if isinstance(proposal, dict) else {}
        bound = None if typed else (vehicle_encounter.guard(self,p,player_text)
                                    or scene_observation.resolve(self.seed,player_text))
        if bound:
            p = bound
        elif p.get("action") in scene_observation.ACTIONS:
            p = {k:v for k,v in p.items() if k not in ("destination","site")}
        action = str(p.get("action") or "ask")
        target = str(p.get("target") or "")
        dest = str(p.get("destination") or "")
        origin = self.location
        beats = []
        result = {"beats":beats,"speakers":[],"audience":[],"npc_cues":{},"outcome":"success",
                  "interrupted":False,"finished":bool(self.state["ending"])}
        if result["finished"]:
            result["outcome"] = "finished"
            return result
        if action == "dm_adjudicate":
            result["adjudication"] = "scene"
            return result
        if action == "companion_reply":
            line, result["outcome"] = companion_offer.settle_reply(self,p)
            beats.append(line)
            return result
        if action == "invite":
            route, line = self.invitation(p)
            beats.append(line)
            if not route:
                result["outcome"] = "blocked"
                if target in self.present:
                    signs,result["interrupted"] = self._advance(self.clock+1)
                    beats.extend(signs)
                return result
            origin = self.location
            result["interrupted"] = self._travel(p["trip"], beats, moving_only=True)
            if not result["interrupted"]:
                self.arrive_with(target,origin,route,beats)
            return result
        showing_carried = typed and action == "show_carried"
        if not showing_carried and action not in e.GUIDE and action not in scene_observation.ACTIONS and action not in ("vehicle_stop","story_rule","tell_observation","fold","agreement","lend","reclaim","witness","identify","testify","read_exhibit","read_group","transcribe","show_copy","arrange_meeting") and action not in self.note_actions:
            action = "improvise"
        if (p.get("after_curtain") is True and action == "intercept" and self.location == e.SQUARE
                and self.flags["kids"] == "watching" and self.clock < e.CURTAIN):
            signs, interrupted = self._advance(e.CURTAIN)
            beats.extend(signs)
            if interrupted:
                result["interrupted"] = True
                return result
        if action in ("attend","watch") and not dest:
            dest = e.SQUARE
        if dest and dest != self.location:
            if dest not in self.seed["locations"]:
                beats.append("眼前没有通往那里的路。")
                result["outcome"] = "blocked"
                return result
            try:
                result["interrupted"] = self._travel(dest, beats, moving_only=action == "move")
            except ValueError:
                beats.append("从这里走不过去。")
                result["outcome"] = "blocked"
                return result
            if result["interrupted"]:
                return result
            self._recently_arrived(beats)
        if action in ("wait","watch","attend"):
            try:
                minutes = max(1,min(1440,int(p.get("minutes") or 30)))
            except (ValueError, TypeError, OverflowError):
                minutes = 30
            if action == "watch":
                if self.location != e.SQUARE or self.clock >= e.CURTAIN:
                    beats.append("彩排在入夜的广场上；这里已经赶不上这一场。")
                    result["outcome"] = "blocked"
                    return result
                if self.clock < e.REHEARSAL:
                    signs, _ = self._advance(e.REHEARSAL)
                    beats.extend(signs)
                if self.flags["kids"] != "watching":
                    beats.append("小栀给你勾来一张矮凳：“排了一个月，今天头回有人肯看。”")
                self.flags["kids"] = "watching"
                self.state["relationships"][e.KIDS]["met"] = True
                until = e.CURTAIN
            elif action == "attend":
                until = e.CEREMONY
            else:
                target_clock = p.get("until_minute")
                until = target_clock if type(target_clock) is int else e.UNTIL.get(str(p.get("until") or ""), self.clock + minutes)
            stop_time = max(self.clock,until)
            if action=="wait" and until<=self.clock:
                beats.append("这个时刻已经到了。眼下是"+self.player_view()["time"]+"。")
                result["outcome"] = "blocked"
                return result
            previous = self.flags.pop("wait_window", None)
            affirmed = previous == stop_time and (action == "attend" or p.get("continue_wait") is True)
            started = self.clock
            signs, interrupted = self._advance(stop_time, allow_interrupt=not affirmed)
            if action in ("wait","attend") and self.clock - started >= 60:
                beats.append(self.wait_passage(started,interrupted))
            if interrupted:
                self.flags["wait_window"] = stop_time
            beats.extend(signs)
            result["interrupted"] = interrupted
            if self.clock == e.CEREMONY and action == "attend" and self.location == e.SQUARE:
                beats.append(self._finish())
                result["finished"] = True
            elif not beats:
                beats.append("风从屋檐底下穿过。等候的这段时间过去了。")
            return result
        previous_wait_window = self.flags.pop("wait_window", None)
        if action == "move":
            if dest == self.location and not p.get("site") and self.state.pop("site",None):
                self.leave_observers()
                beats.append("你走回"+self.location_name()+"。")
            site_line = self.reach_landmark(p.get("site"))
            if site_line:
                beats.append(site_line)
            if not beats:
                beats.append("你就在" + self.seed["locations"][self.location]["name"] + "。")
            return result

        present = self.present
        direct = action in ("ask","talk","confront","introduce","promise","share")
        if target and target not in present and (direct or p.get("private")):
            beats.append(self.name(target) + "不在这里，话没有传到。")
            result["outcome"] = "blocked"
            return result
        if not target:
            if action in ("copy","borrow","pledge","promise") and e.MIRA in present:
                target = e.MIRA
            elif direct and len(present) == 1:
                target = present[0]
        private = bool(p.get("private")) or p.get("technique") == "message"
        verbal = direct or action in ("copy","borrow","return","pledge","announce") or (action == "improvise" and target)
        audience = ([target] if target in present else []) if private else list(present)
        if not verbal:
            audience = []
        result["audience"] = audience
        # Mark labels are quoted from the player's actual words, never invented lore.
        p = dict(p, _input=player_text)
        reply = self.topical_reply(target,player_text,p.get("question_group")) if action in ("ask","talk") else None
        if action == "share" and private:
            reply = self.receive_confidence(target,p.get("fact"),player_text)
        if reply:
            line,outcome = reply,"success"
            result["voiced"] = True
        elif showing_carried:
            line, outcome = self.show_carried(p.get("item"))
        else:
            line, outcome = self._action(action,p,target,audience)
        if outcome == "uncertain":
            if previous_wait_window is not None and self.location == origin:
                self.flags["wait_window"] = previous_wait_window
            result.update(outcome="blocked", adjudication="scene", audience=[])
            return result
        if action == "inspect" and self.state["marks"].get(self.location):
            line += " 之前留下的记号仍在：" + "、".join(self.state["marks"][self.location]) + "。"
        result["outcome"] = outcome
        if line:
            beats.append(line)
        if target and target in present and verbal:
            self.state["relationships"][target]["met"] = True
        if outcome in ("success","cost") and line:
            participant = None
            if action in ("pledge","copy","borrow") and e.MIRA in present and p.get("item") in ("",None,e.LEDGER,e.COPY,e.LETTER,"mira_lantern","spare_lantern"):
                participant = e.MIRA
            elif action in ("prepare","return"):
                participant = e.PRIEST if p.get("item") == e.INCENSE else e.MIRA
            if participant in present:
                self.state["memories"][participant].append({"speaker":"亲历", "at":self.clock, "text":line})

        low, high = e.DURATIONS.get(action,(2,5))
        try:
            cost = min(high,max(low,int(p.get("minutes") or low)))
        except (ValueError,TypeError,OverflowError):
            cost = low
        if action == "agreement" and outcome == "success" and p.get("mode") in ("accept","settle") and self.agreement_status(p["agreement"]) == "settled":
            cost = self.seed["rules"][self.seed["agreements"][p["agreement"]]["rule"]]["minutes"]
        if action == "story_rule" and outcome == "success":
            cost = self.seed["rules"][p["rule"]]["minutes"]
        signs, result["interrupted"] = self._advance(self.clock + cost)
        beats.extend(signs)
        # Resolve speakers only after movement, action effects and schedules.
        if target in self.present and verbal and target in audience:
            result["speakers"] = [target]
            if line:
                result["npc_cues"][target] = [line]
        return result
