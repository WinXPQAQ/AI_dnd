"""The open adventure ledger. Models propose operations, this module settles them."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass
import re
import logging
from unicodedata import normalize


logger = logging.getLogger(__name__)


class RulingError(ValueError):
    """A proposed action conflicts with the current world."""

    def __init__(self, reason, *, observation=None):
        super().__init__(reason)
        self.observation = observation


@dataclass(frozen=True)
class Outcome:
    text: str
    minutes: int = 0
    public: bool = True


def require(condition, reason):
    if not condition:
        raise RulingError(reason)


def identifier(value):
    require(isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,39}", value), "这个对象没有可用的编号。")
    return value


def words(value, limit=240):
    require(isinstance(value, str) and 0 < len(value.strip()) <= limit, "这一步缺少具体内容。")
    return value.strip()


def folded(text):
    return re.sub(r"[^\w\u3400-\u9fff]", "", normalize("NFKC", text)).casefold()


def rows(records):
    return [{"id": key, **record} for key, record in records.items()]


class OpenWorld:
    def __init__(self, seed, pc, state):
        self.seed = seed["open_world"]
        self.title = seed["world_meta"]["title"]
        self.pc = pc
        self.state = state

    @classmethod
    def new(cls, seed, pc):
        setup = seed["open_world"]
        world = cls(seed, pc, {
            "clock": setup["clock"], "location": setup["start"],
            "locations": {key: deepcopy(row) for key, row in setup["locations"].items() if row.get("initial")},
            "passages": deepcopy(setup["passages"]), "npcs": deepcopy(setup["npcs"]),
            "items": deepcopy(setup["items"]),
            "discovered": [key for key, row in setup["locations"].items() if row.get("initial")],
            "observations": [], "fired_events": [], "npc_agenda_done": {}, "encountered": {}, "ending": None,
        })
        for key, fact in setup["facts"].items():
            for knower in fact["knowers"]:
                world.record(fact["text"], "开场前已知", [knower], fact=key)
        return world

    @classmethod
    def from_dict(cls, state, seed, pc):
        return cls(seed, pc, deepcopy(state))

    def to_dict(self):
        return deepcopy(self.state)

    @property
    def clock(self):
        return self.state["clock"]

    @property
    def location(self):
        return self.state["location"]

    @property
    def people(self):
        return self.state["npcs"]

    @property
    def places(self):
        return self.state["locations"]

    def position(self, actor):
        if actor == "player":
            return self.location
        npc = self.people.get(actor)
        return npc["at"] if npc and npc.get("arrives_at", -1) <= self.clock else None

    def name(self, actor):
        return self.pc["name"] if actor == "player" else self.people[actor]["name"]

    def subject(self, actor):
        return "你" if actor == "player" else self.name(actor)

    def resolve_actor(self, value):
        if value == "player" or isinstance(value, str) and value in self.people:
            return value
        if not isinstance(value, str):
            return None
        actors = [actor for actor in ("player", *self.people) if self.name(actor) == value]
        return actors[0] if len(actors) == 1 else None

    def place_name(self, place):
        return self.places.get(place, self.seed["locations"].get(place, {})).get("name", place)

    def here(self, actor):
        place = self.position(actor)
        return [other for other in ("player", *self.people)
                if other != actor and place is not None and self.position(other) == place]

    def visible_places(self, actor):
        here = self.position(actor)
        return [other for _, other, _ in self.neighbors(here) if other in self.places]

    def reachable_places(self, actor):
        here = self.position(actor)
        seen = {here}
        queue = deque([here])
        while queue:
            place = queue.popleft()
            for _, other, passage in self.neighbors(place):
                if other in seen or passage.get("locked") or passage.get("closed"):
                    continue
                seen.add(other)
                queue.append(other)
                yield other

    def neighbors(self, place):
        for key, passage in self.state["passages"].items():
            a, b = passage["ends"]
            if place in (a, b):
                yield key, b if place == a else a, passage

    def visible_items(self, actor):
        place = self.position(actor)
        return {
            key: item for key, item in self.state["items"].items()
            if item["holder"] == actor and not item.get("concealed_from_holder")
            or item["holder"] == place and not item.get("hidden")
        }

    def knows(self, actor):
        return [row for row in self.state["observations"] if actor in row["audience"]]

    def observe_people(self):
        for actor in self.here("player"):
            person = self.people[actor]
            self.state["encountered"][actor] = {
                "id": actor, "name": person["name"], "role": person["role"],
                "last_seen": self.place_name(self.location),
            }

    def record(self, text, source, audience, *, fact=None, kind="observation", addressed_to=None, speaker=None):
        audience = sorted(set(audience))
        if not audience:
            return
        entries = self.state["observations"]
        if kind != "speech" and any(
            (row["text"], row["source"], row["audience"]) == (text, source, audience) for row in entries
        ):
            return
        entries.append({"id": f"note_{len(entries) + 1}", "text": text, "source": source,
                        "audience": audience, "at": self.clock, "fact": fact, "kind": kind,
                        "addressed_to": addressed_to, "speaker": speaker})

    def player_view(self):
        location = self.location
        discovered = self.state["discovered"]
        nearby = []
        for key, other, passage in self.neighbors(location):
            if other in discovered:
                nearby.append({"id": other, "name": self.place_name(other),
                               "status": "上锁" if passage.get("locked") else "关闭" if passage.get("closed") else "可通行"})
        npcs = [{"id": npc_id, "name": npc["name"], "role": npc["role"],
                 **({"dynamic": True} if npc.get("dynamic") else {}),
                 **({"status": status} if (status := self.state.get("actor_status", {}).get(npc_id) or (
                     "同行中" if npc.get("following") == "player" else None)) else {})}
                for npc_id in self.here("player") for npc in (self.people[npc_id],)]
        return {
            "mode": "open_trpg", "title": self.title, "day": 1 + self.clock // 1440, "minute": self.clock,
            "time": f"{self.clock // 60 % 24:02d}:{self.clock % 60:02d}",
            "phase": "深夜", "weather": "暴雨", "location": {
                "id": location, "name": self.place_name(location), "connections": nearby,
            },
            "discovered_locations": [{"id": key, "name": self.place_name(key),
                                      **({"dynamic": True} if self.places[key].get("dynamic") else {})}
                                     for key in discovered],
            "npcs": npcs,
            "inventory": [{"id": key, "name": item["name"],
                           "state": f"藏在{item['concealment']}" if item.get("hidden") and item.get("concealment")
                           else item.get("state", "")}
                          for key, item in self.visible_items("player").items() if item["holder"] == "player"],
            "clues": [{k: row[k] for k in ("id", "text", "source")} for row in self.knows("player")
                      if row["kind"] != "speech"],
            "ending": self.state["ending"], "finished": self.state["ending"] is not None,
        }

    def actor_context(self, actor):
        here = self.position(actor)
        known = self.knows(actor)
        keep = {row["id"]: row for row in known if row["fact"] is not None}
        keep.update((row["id"], row) for row in known[-20:])
        return {
            "place": {"id": here, "name": self.place_name(here),
                      "scene": self.places.get(here, self.seed["locations"].get(here, {})).get("scene", "")},
            "passages": [{"id": key, "to": other, "name": self.place_name(other),
                          "locked": bool(passage.get("locked")), "closed": bool(passage.get("closed")),
                          "minutes": passage["minutes"]}
                         for key, other, passage in self.neighbors(here)],
            "present": [{"id": other, "name": self.name(other),
                         "role": self.people.get(other, {}).get("role", "旅客"),
                         "rank": self.people.get(other, {}).get("rank", 0)} for other in self.here(actor)],
            "items": [{"id": key, "name": item["name"], "holder": item["holder"], "state": item.get("state", "")}
                      for key, item in self.visible_items(actor).items()],
            "known": [{k: row[k] for k in ("text", "source", "at", "fact", "kind")}
                      for row in keep.values()],
        }

    def apply(self, actor, call):
        require(isinstance(call, dict) and isinstance(call.get("tool"), str) and
                isinstance(call.get("args"), dict), "这个动作没有对象或做法。")
        tool, args = call["tool"], call["args"]
        allowed = _PLAYER_TOOLS if actor == "player" else _NPC_TOOLS
        require(tool in allowed and self.position(actor) is not None, "现在没有人能做这一步。")
        try:
            outcome = getattr(self, "_" + tool)(actor, **args)
        except TypeError:
            logger.debug("Invalid open TRPG tool arguments for %s", tool, exc_info=True)
            raise RulingError("这个动作缺少有效的对象或做法。") from None
        self.observe_people()
        return outcome

    def _create_location(self, actor, place, name=None, scene=None, minutes=1, kind="其他"):
        place = identifier(place)
        anchor = self.seed["locations"].get(place)
        if anchor:
            self.places.setdefault(place, {**anchor, "dynamic": True})
            return Outcome("", public=False)
        require(place not in self.places, "这个地点已有记录。")
        require(type(minutes) is int and 0 <= minutes <= 15, "这段新通道的距离不合理。")
        name, scene = words(name, 64), words(scene)
        require(name not in {row["name"] for row in (*self.seed["locations"].values(), *self.places.values())},
                "这处地点已经有了。")
        self.places[place] = dict(name=name, scene=scene, dynamic=True, kind=words(kind, 32))
        self.state["passages"][f"extension_{place}"] = dict(ends=[self.position(actor), place], minutes=minutes)
        return Outcome("", public=False)

    def _create_npc(self, actor, npc, name, role, goal):
        npc = identifier(npc)
        name, goal, role = words(name, 48), words(goal), words(role, 32)
        require(npc not in ("player", *self.people) and name not in {self.name(x) for x in ("player", *self.people)},
                "此人已有记录。")
        place = self.position(actor)
        profile = self.seed.get("roles", {}).get(role, {})
        require(not profile.get("unique") or all(person["role"] != role for person in self.people.values()),
                "这个岗位的人已经有了。")
        require(not profile or self.places[place].get("kind") in profile["kinds"], "这个岗位此刻不会在这里。")
        require("警" not in role, "列车上没有临时出现的警察。")
        equipment = {f"{npc}_gear_{i}": {"holder": npc, **obj}
                     for i, obj in enumerate(profile.get("equipment", ()), 1)}
        require(self.state["items"].keys().isdisjoint(equipment), "装备编号已经用过。")
        self.people[npc] = dict(name=name, role=role, persona=" ".join((profile.get("brief", ""), goal)),
                                rank=profile.get("rank", 0), at=place, agenda=[], dynamic=True)
        self.state["items"].update(equipment)
        for fact in profile.get("facts", ()):
            self.record(self.seed["facts"][fact]["text"], "职务所知", [npc], fact=fact)
        return Outcome(f"{name}出现在附近。")

    def _create_item(self, actor, item, name, state):
        item = identifier(item)
        name, state = words(name, 48), words(state, 100)
        require(item not in self.state["items"], "这件物品已有记录。")
        self.state["items"][item] = dict(name=name, state=state, holder=self.position(actor))
        return Outcome(f"附近有{name}。")

    def _route(self, start, goal, *, blocked):
        queue = deque([(start, [])])
        seen = {start}
        while queue:
            place, path = queue.popleft()
            if place == goal:
                return path
            for key, other, edge in self.neighbors(place):
                if other not in seen and (blocked or not (edge.get("locked") or edge.get("closed"))):
                    queue.append((other, [*path, (key, other, edge)]))
                    seen.add(other)
        return None

    def resolve_place(self, actor, text, *, partial=False):
        if not isinstance(text, str):
            return None
        locations = {**self.seed["locations"], **self.places}
        if text in locations:
            return text
        name = folded(text)
        here = self.position(actor)
        matches = []
        for place, row in locations.items():
            authored = self.seed["locations"].get(place, row)
            aliases = [row["name"], *authored.get("aliases", ()), *authored.get("aliases_from", {}).get(here, ())]
            if partial:
                matches.extend(((len(key), name.rfind(key)), place) for alias in aliases
                               if (key := folded(alias)) and key in name)
            elif any(name == folded(alias) for alias in aliases):
                matches.append(((len(name), 0), place))
        if matches:
            length = max(score for score, _ in matches)
            best = {place for score, place in matches if score == length}
            if len(best) == 1:
                return best.pop()
        return None

    def _move(self, actor, to):
        to = self.resolve_place(actor, to) or identifier(to)
        start = self.position(actor)
        route = self._route(start, to, blocked=False)
        if route is None:
            blocked = self._route(start, to, blocked=True) or []
            passage = next((edge for _, _, edge in blocked if edge.get("locked") or edge.get("closed")), None)
            if passage:
                door = passage.get("name", "前面的门")
                raise RulingError(f"{door}关着，路在门前断了。", observation=f"{door}关着，你没能过去。")
            raise RulingError("眼下没有通到那里的路。")
        if not route:
            return Outcome("")
        followers = [other for other in self.here(actor) if self.people.get(other, {}).get("following") == actor]
        for _, place, _ in route:
            if place not in self.places:
                self.places[place] = {**self.seed["locations"][place], "dynamic": True}
            if actor == "player" and place not in self.state["discovered"]:
                self.state["discovered"].append(place)
        if actor == "player":
            self.state["location"] = to
        else:
            self.people[actor]["at"] = to
            self.people[actor].pop("following", None)
        for follower in followers:
            self.people[follower]["at"] = to
        public = actor == "player" or self.location in (start, to)
        if actor == "player":
            self.record(self.places[to]["scene"], self.place_name(to), ["player"])
        if not public:
            return Outcome("", sum(edge["minutes"] for _, _, edge in route), False)
        company = "、".join(self.name(other) for other in followers)
        movement = (f"{self.subject(actor)}走到{self.place_name(to)}。" if actor == "player" or to == self.location
                    else f"{self.name(actor)}转身离开了你的视线。")
        return Outcome(movement + (f"{company}一路同行。" if company and actor == "player" else ""),
                       sum(edge["minutes"] for _, _, edge in route))

    def _door(self, actor, passage):
        here = self.position(actor)
        if isinstance(passage, str):
            for key, other, edge in self.neighbors(here):
                if key == passage and "name" in edge:
                    return edge
            target_place = self.resolve_place(actor, passage)
            if target_place:
                for _, other, edge in self.neighbors(here):
                    if other == target_place and "name" in edge:
                        return edge
        passage = identifier(passage)
        return next((edge for key, _, edge in self.neighbors(here)
                     if key == passage and "name" in edge), None)

    def _knock(self, actor, passage):
        door = self._door(actor, passage)
        require(door is not None, "手够不到那道门。")
        if actor != "player" and self.position(actor) == self.location and not door.get("closed"):
            raise RulingError("你们已经在一处，不必再敲门。")
        actors = [other for other in ("player", *self.people) if self.position(other) in door["ends"]]
        name = door["name"]
        text = f"你的手指在{name}上敲了几下。" if actor == "player" else f"{name}上传来几下敲击声。"
        self.record(text, name, actors)
        return Outcome(text, public="player" in actors)

    def _peek(self, actor, towards=None):
        here = self.position(actor)
        if towards is None or towards == here:
            place = self.places.get(here) or self.seed["locations"][here]
            return Outcome(place["scene"], public=here == self.location)
        towards = self.resolve_place(actor, towards)
        edge = next((passage for _, other, passage in self.neighbors(here) if other == towards), None)
        place = self.places.get(towards) or self.seed["locations"].get(towards)
        if not edge or not place:
            return Outcome("你往外望了望，视线够不到那边。", public=here == self.location)
        if edge.get("locked") or edge.get("closed"):
            return Outcome(f"{edge.get('name', '那道门')}关着，从这里看不清另一边。", public=here == self.location)
        text = place["scene"]
        if visible := [self.name(other) for other in self.people if self.position(other) == towards]:
            text += " 你看见" + "、".join(visible) + "。"
        self.record(text, place["name"], [actor])
        return Outcome(text, public=here == self.location)

    def _unlock(self, actor, passage, key):
        door = self._door(actor, passage)
        require(door is not None, "手够不到那道门。")
        require(door.get("locked"), "这道门没有上锁。")
        item = self.visible_items(actor).get(identifier(key))
        require(item and item["holder"] == actor and item.get("key") == door["lock"],
                "手里没有能拨开这道锁的钥匙。")
        door["locked"] = False
        text = f"{self.subject(actor)}用{item['name']}解开{door['name']}的锁。"
        self.record(text, self.place_name(self.position(actor)), [actor, *self.here(actor)])
        return Outcome(text, public=self.position(actor) == self.location)

    def _open(self, actor, passage):
        door = self._door(actor, passage)
        require(door is not None, "手够不到那道门。")
        require(not door.get("locked"), "门闩被锁舌扣住。")
        door["closed"] = False
        return Outcome(f"{self.subject(actor)}打开{door.get('name', '门')}。", public=self.position(actor) == self.location)

    def _close(self, actor, passage):
        door = self._door(actor, passage)
        require(door is not None, "手够不到那道门。")
        door["closed"] = True
        return Outcome(f"{self.subject(actor)}关上{door.get('name', '门')}。", public=self.position(actor) == self.location)

    def _lock(self, actor, passage, key):
        door = self._door(actor, passage)
        item = self.visible_items(actor).get(identifier(key))
        require(door and door.get("closed") and item and item["holder"] == actor and
                item.get("key") and item["key"] == door.get("lock"), "手上的钥匙与这扇门的锁对不上。")
        door["locked"] = True
        return Outcome(f"{self.subject(actor)}锁上{door['name']}。", public=self.position(actor) == self.location)

    def _inspect(self, actor, item=None, search=None, target=None, within=None):
        place = self.position(actor)
        if item is None:
            require(search is not None, "还没有确定要查看哪一处。")
            search = words(search, 80)
            if target is not None:
                if within is None and isinstance(target, str) and target in self.visible_items(actor):
                    within, target = target, None
                else:
                    require(isinstance(target, str) and (target == actor or
                            target in self.here(actor) and self.people.get(actor, {}).get("rank", 0) >= 2),
                            "眼下无法翻查这个人的衣物。")
            if within is not None:
                require(not target and isinstance(within, str) and within in self.visible_items(actor),
                        "够不到要查看的容器。")
                c_obj = self.visible_items(actor)[within]
                inside = [obj for obj in self.state["items"].values() if obj["holder"] == within]
                for obj in inside:
                    obj["hidden"] = False
                detail = c_obj.get("inspect") or ""
                if detail:
                    text = detail
                elif inside:
                    text = f"打开{c_obj['name']}，里面放着" + "、".join(obj["name"] for obj in inside) + "。"
                else:
                    text = f"{c_obj['name']}：" + (c_obj.get("state") or "里面没有其他发现。")
                self.record(text, self.place_name(place), [actor], fact=c_obj.get("fact"))
                return Outcome(text, 1, actor == "player")
            search_key = folded(search)
            same_place = self.resolve_place(actor, search) == place
            whole_area = same_place or any(term in search_key for term in ("整个房间", "整个包厢", "全屋", "全车厢"))
            if same_place:
                search = self.place_name(place)
            found = []
            for key, obj in self.state["items"].items():
                if obj["holder"] != (within or place) or not obj.get("hidden"):
                    continue
                original = self.seed["items"].get(key, {})
                names = [obj.get("concealment", "")]
                if names[0] == original.get("concealment"):
                    names.extend(original.get("concealment_aliases", ()))
                if within or whole_area or any(folded(name) in search_key for name in names if folded(name)):
                    found.append(obj)
            if target:
                found = [obj for obj in self.state["items"].values() if obj["holder"] == target
                         and (obj.get("concealed_from_holder") or
                              target != actor and obj.get("hidden") and
                              (search in ("全身", "衣物") or
                               obj.get("concealment") and obj["concealment"] in search))]
            for obj in found:
                obj["hidden"] = False
                obj["concealed_from_holder"] = False
            if not found and not target and not within:
                visible_container = next(
                    ((key, obj) for key, obj in self.visible_items(actor).items()
                     if key == search or (folded(obj["name"]) and folded(obj["name"]) in search_key)),
                    None,
                )
                if visible_container:
                    c_key, c_obj = visible_container
                    inside = [obj for obj in self.state["items"].values() if obj["holder"] == c_key]
                    for obj in inside:
                        obj["hidden"] = False
                    detail = c_obj.get("inspect") or ""
                    if detail:
                        text = detail
                    elif inside:
                        text = f"打开{c_obj['name']}，里面放着" + "、".join(obj["name"] for obj in inside) + "。"
                    else:
                        text = f"{c_obj['name']}：" + (c_obj.get("state") or "里面没有其他发现。")
                    self.record(text, self.place_name(place), [actor], fact=c_obj.get("fact"))
                    return Outcome(text, 1, actor == "player")
            text = ("你翻找了一阵，发现" + "、".join(obj["name"] for obj in found) + "。" if found
                    else "你翻找了一阵，没再发现其他物件。")
            minutes = 3
        else:
            obj = self.visible_items(actor).get(identifier(item))
            require(obj, "那个东西眼下看不到。")
            text = obj.get("inspect") or (obj["name"] + ("：" + obj["state"] if obj.get("state") else "。"))
            minutes = 0
        audience = [actor, *self.here(actor)] if target and target != actor else [actor]
        self.record(text, self.place_name(place), audience, fact=obj.get("fact") if item else None)
        return Outcome(text, minutes, "player" in audience)

    def _take(self, actor, item, method="pick_up"):
        place = self.position(actor)
        obj = self.state["items"].get(identifier(item))
        require(obj and not obj.get("fixed"), "没有可以拿起的这件东西。")
        holder = obj["holder"]
        container = self.visible_items(actor).get(holder)
        require(
            holder == place and not obj.get("hidden") or container and method == "container" or
            holder in self.here(actor) and method in ("search_person", "stealth"),
            "这个东西不在手边，需要接触持有者或先找出藏处。",
        )
        obj.update(holder=actor, hidden=False, concealed_from_holder=False)
        default = self.seed["items"].get(item, {})
        if default.get("placed_state") == obj.get("state"):
            obj["state"] = default.get("carried_state", "")
        public = place == self.location and method != "stealth" or actor == "player"
        text = f"{self.subject(actor)}拿到了{obj['name']}。"
        audience = [actor] if method == "stealth" else [actor, *self.here(actor)]
        self.record(text, self.place_name(place), audience)
        return Outcome(text, 1, public)

    def _transfer(self, actor, item, to, method="hand"):
        place = self.position(actor)
        obj = self.visible_items(actor).get(identifier(item))
        require(obj and obj["holder"] == actor, "手上没有这件东西。")
        require(to in self.here(actor) and method in ("hand", "plant"), "双方不在一处，没办法把东西交过去。")
        obj.update(holder=to, hidden=method == "plant", concealed_from_holder=method == "plant",
                   concealment="衣袋" if method == "plant" else "")
        text = (f"{self.subject(actor)}把{obj['name']}放进{self.subject(to)}的衣袋。"
                if method == "plant" else f"{self.subject(actor)}把{obj['name']}交给{self.subject(to)}。")
        visible = place == self.location and (method == "hand" or actor == "player")
        if method == "hand":
            audience = [actor, *self.here(actor)]
        else:
            audience = [actor]
        self.record(text, self.place_name(place), audience)
        return Outcome(text, 1, visible)

    def _hide(self, actor, item, where, in_item=None, carried=False):
        obj = self.visible_items(actor).get(identifier(item))
        require(obj and obj["holder"] == actor, "手上没有这件东西。")
        where = words(where, 80)
        require(type(carried) is bool and not (carried and in_item), "藏放位置不明确。")
        personal = carried or any(term in where for term in ("袜筒", "我的口袋", "自己的口袋", "我衣袋", "我身上"))
        holder = actor if personal else self.position(actor)
        if in_item is not None:
            require(in_item in self.visible_items(actor) and in_item != item, "摸不到那个容器。")
            holder = in_item
        obj.update(holder=holder, hidden=True, concealment=where)
        text = f"{self.subject(actor)}把{obj['name']}藏在{where}。"
        self.record(text, self.place_name(self.position(actor)), [actor])
        return Outcome(text, 1, actor == "player")

    def _alter_item(self, actor, item, state):
        obj = self.visible_items(actor).get(identifier(item))
        require(obj and not obj.get("fixed"), "手边没有可以这样处理的物件。")
        state = words(state, 110)
        obj["state"] = state
        text = f"{obj['name']}现在{state}。"
        self.record(text, self.place_name(self.position(actor)), [actor, *self.here(actor)])
        return Outcome(text, 1, self.position(actor) == self.location)

    def _speak(self, actor, text, to=None, quiet=False, facts=None, medium="local"):
        text = words(text, 1200 if actor == "player" else 440)
        require(type(quiet) is bool and medium in ("local", "call"), "这里无法传话。")
        nearby = self.here(actor)
        if medium == "call":
            require(to in nearby or isinstance(to, str) and self.position(to) in self.visible_places(actor),
                    "声音传不到那么远。")
            if to not in nearby:
                nearby = [*nearby, to]
        require(to is None or isinstance(to, str) and to in nearby, "说话的人和听话的人不在一处。")
        require(not quiet or to is not None, "低声说话需要一个在场的对象。")
        audience = [actor, to] if quiet else [actor, *nearby]
        available = {row["fact"]: row for row in self.knows(actor) if row["fact"] is not None}
        facts = [] if facts is None else facts
        require(isinstance(facts, list) and all(isinstance(fact, str) and fact in available for fact in facts),
                "这个角色没有亲历或听过那条信息。")
        self.record(text, self.name(actor), audience, kind="speech", addressed_to=to, speaker=actor)
        for fact in facts:
            self.record(available[fact]["text"], self.name(actor) + "的证词", audience, fact=fact, kind="claim")
        return Outcome(text, public="player" in audience)

    def _follow(self, actor, target=None):
        npc = self.people[actor]
        require(target is None or target in self.here(actor) and target != actor, "要同行的人已经离开了。")
        if target is None:
            npc.pop("following", None)
            text = f"{npc['name']}停下了脚步。"
        else:
            npc["following"] = target
            text = f"{npc['name']}跟上{self.name(target)}。"
        return Outcome(text, public=self.position(actor) == self.location)

    def _order(self, actor, target, text):
        npc = self.people[actor]
        require(isinstance(target, str) and target in self.people and target in self.here(actor) and npc["rank"] >= 2 and
                npc["rank"] > self.people[target]["rank"], "此刻这个人无权当面对对方下令。")
        return self._speak(actor, text, to=target)

    def _intervene(self, actor, target, status):
        require(isinstance(target, str) and target in self.here(actor), "眼下接触不到这人。")
        npc = self.people[actor]
        require(status in ("接受照料", "受保护", "暂时扣留", "已放行") and
                (status not in ("暂时扣留", "已放行") or npc["rank"] >= 2), "现在没有处置权限。")
        self.state.setdefault("actor_status", {})[target] = status
        text = f"{npc['name']}处置{self.name(target)}。{self.name(target)}{status}。"
        self.record(text, npc["name"], [actor, *self.here(actor)])
        return Outcome(text, 1, self.position(actor) == self.location)

    def _intend(self, actor, next_step):
        self.people[actor]["intention"] = words(next_step, 120) if next_step else None
        return Outcome("", public=False)

    def _wait(self, actor, minutes=5):
        require(type(minutes) is int and 0 < minutes <= 60, "需要说清这次要等多久。")
        return Outcome("", minutes)

    def _end(self, actor, title, text):
        title, text = words(title, 72), words(text, 480)
        self.state["ending"] = dict(title=title, text=text)
        return Outcome(text)

    def advance(self, minutes):
        before = self.clock
        self.state["clock"] += minutes
        events = []
        for event in self.seed["events"]:
            actor = event["actor"]
            if before < event["at"] <= self.clock and actor not in self.state["fired_events"]:
                self.state["fired_events"].append(actor)
                self.people[actor]["at"] = event["place"]
                self.observe_people()
                if self.location == event["place"] or self.location in self.visible_places(actor):
                    events.append(event["text"])
                    self.record(event["text"], "现场", ["player"])
        return events


_PLAYER_TOOLS = frozenset({
    "create_location", "create_npc", "create_item", "move", "unlock", "lock", "open", "close",
    "inspect", "peek", "knock", "take", "transfer", "hide", "alter_item", "speak", "wait", "end",
})
_NPC_TOOLS = frozenset({
    "move", "unlock", "lock", "open", "close", "inspect", "take", "transfer", "hide",
    "alter_item", "peek", "knock", "speak", "follow", "order", "intervene", "intend",
})
