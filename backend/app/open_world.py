"""The open adventure ledger. Models propose operations, this module settles them."""
from __future__ import annotations

from collections import deque
from copy import deepcopy
from dataclasses import dataclass
import re
import logging
from unicodedata import normalize

import open_observations as observations
import open_timeline as timeline


logger = logging.getLogger(__name__)
_HIDE_FURNISHINGS = {"pillow": "枕", "枕头": "枕", "sock": "袜", "袜子": "袜", "袜筒": "袜"}
_SPOT_LABELS = (
    ("corner", "角落"), ("floor", "地上"), ("ground", "地上"),
    ("window", "窗边"), ("door", "门边"), ("table", "桌旁"), ("bed", "床边"),
)
DOCUMENT_DAMAGE = re.compile(
    r"撕碎|撕烂|撕毁|撕.{0,8}(?:成碎|成两半)|剪碎|剪毁|烧毁|烧光|烧成.{0,4}灰|"
    r"损毁|已毁坏|浸烂|泡烂|磨灭|不可辨认|无法辨认|辨认不出|看不清|字迹.{0,6}(?:模糊|不清|消失)|"
    r"(?:撕掉|剪掉|涂掉|烧掉|刮掉).{0,8}(?:姓名|号码|票面|文字|字迹)"
)
_IMPROVISED_NAME = re.compile(
    r"[：:。！!？?；;\n]|凶器|罪证|认罪|供状|供词|招供|指认|承认|真凶|杀(?:人|了|死)|谋杀|遇害|万能钥匙|开锁钥匙"
)
_UNVERIFIED_ITEM = "临场物件，来历未核实"


def _spot_name(where, default="地上"):
    text = words(where, 80) if isinstance(where, str) and where.strip() else ""
    if not text:
        return default
    if re.search(r"[\u4e00-\u9fff]", text):
        return text
    low = text.lower()
    for token, label in _SPOT_LABELS:
        if token in low:
            return label
    return default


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
    interruptible: bool = False
    events: tuple = ()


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


def _concealment_key(text):
    return re.sub(r"的(?=后|前|底|下|上|内|外|旁|里)", "", folded(text))


CLUE_SIGNALS = (
    re.compile(r"血(?:迹|泊|手印|溅|流|腥)|鲜血"),
    re.compile(r"挣扎|搏斗|打斗|拖拽|遇害|尸体|第二个受害|主人.{0,5}(?:离开|离去)|(?:慌忙|匆忙)(?:离开|离去)"),
    re.compile(r"一个身影|蜷缩.{0,6}(?:铺|地|角落)|一动不动|倒在(?:血泊|地上|铺)"),
    re.compile(r"可疑(?:的)?翻找|有人翻(动|找)过|被翻找过|(?:只是|刚才|我在|偷偷)(?:在)?翻找"),
    re.compile(r"暗窗|气窗|半开(?:的)?(?:车窗|窗户|窗)"),
    re.compile(r"敲(?:门(?:声|的声音)|击声)|门外.{0,8}(?:脚步|有人|敲门)"),
)


def unsupported_clue(text, evidence=""):
    return any(signal.search(text) and not signal.search(evidence) for signal in CLUE_SIGNALS)


def rows(records):
    return [{"id": key, **record} for key, record in records.items()]


def _restore_state(current, previous):
    # Turn processing may hold references to NPCs and the observation list.
    for key in current.keys() - previous.keys():
        del current[key]
    for key, value in previous.items():
        existing = current.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            _restore_state(existing, value)
        elif isinstance(existing, list) and isinstance(value, list):
            existing[:] = value
        else:
            current[key] = value


class OpenWorld:
    def __init__(self, seed, pc, state):
        self.seed = seed["open_world"]
        self.title = seed["world_meta"]["title"]
        self.pc = pc
        self.state = state
        self.events = timeline.schedule(self.seed)
        timeline.upgrade(self)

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
            "item_version": 1,
        })
        observations.install_initial_knowledge(world)
        return world

    @classmethod
    def from_dict(cls, state, seed, pc):
        state = deepcopy(state)
        for key, passage in seed["open_world"]["passages"].items():
            if "bolt_from" in passage and key in state["passages"]:
                state["passages"][key].setdefault("bolt_from", passage["bolt_from"])
        world = cls(seed, pc, state)
        if state.get("observation_version", 1) < 2:
            observations.install_initial_knowledge(world)
        if state.get("item_version", 0) < 1:
            world._upgrade_items()
        return world

    def _upgrade_items(self):
        items = self.state["items"]
        authored_gear = {f"{actor}_gear_{index}" for actor, npc in self.people.items() if npc.get("dynamic")
                         for index, _ in enumerate(
                             self.seed.get("roles", {}).get(npc["role"], {}).get("equipment", ()), 1)}
        for key, item in items.items():
            state = item.get("state", "")
            if "placement" not in item and item["holder"] in self.places and state.startswith("落在"):
                item.update(placement=state.removeprefix("落在"), state="物态待核验", condition_unknown=True)
            elif DOCUMENT_DAMAGE.search(state):
                item["unreadable"] = True
            if key not in self.seed["items"] and key not in authored_gear and "provenance" not in item:
                item.update(provenance={"kind": "improvised"}, description=state,
                            state=_UNVERIFIED_ITEM)
        for note in self.state["observations"]:
            if note.get("kind") != "observation" or note.get("action"):
                continue
            holdings = note.get("holdings", {})
            key = note.get("item") or (next(iter(holdings)) if len(holdings) == 1 else None)
            item = items.get(key)
            if item and self._improvised(item):
                note.update(text=f"{item['name']}：{_UNVERIFIED_ITEM}。", fact=None, unverified=True)
        tainted = {note["id"] for note in self.state["observations"] if note.get("unverified")}
        for note in self.state["observations"]:
            if note["kind"] == "claim" and note.get("origins") and tainted.issuperset(note["origins"]):
                note.update(text="这项转述的来源尚未核实。", fact=None, unverified=True)
        self.state["item_version"] = 1

    @staticmethod
    def _improvised(item):
        return item.get("provenance", {}).get("kind") == "improvised"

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
        if actor in self.state["transit"]:
            return None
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

    def known_passage(self, actor, key):
        edge = self.seed["passages"].get(key, self.state["passages"][key])
        return ("known_by" not in edge or actor in edge["known_by"]
                or self.position(actor) in edge["ends"])

    def reachable_places(self, actor):
        here = self.position(actor)
        seen = {here}
        queue = deque([here])
        while queue:
            place = queue.popleft()
            for key, other, passage in self.neighbors(place):
                if not self.known_passage(actor, key) or other in seen or passage.get("locked") or passage.get("closed"):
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

    def retrievable_hidden(self, actor):
        place = self.position(actor)
        visible = self.visible_items(actor)
        return {
            key: item for key, item in self.state["items"].items()
            if item.get("hidden") and item.get("hidden_by") == actor and not item.get("concealed_from_holder")
            and not item.get("fixed") and (item["holder"] == place or item["holder"] in visible)
        }

    def knows(self, actor):
        return [observations.project(self, row, actor) for row in self.state["observations"]
                if actor in row["audience"] and not row.get("unverified")]

    def known_name(self, actor, other):
        if other != "player" or actor == "player" or self.seed["npcs"].get(actor, {}).get("recognizes_player"):
            return self.name(other)
        if any(row.get("speaker") == "player" and
               re.search(r"(?:我(?:叫|是)|在下)\s*" + re.escape(self.name(other)), row["text"])
               for row in self.state["observations"] if row["kind"] == "speech" and actor in row["audience"]):
            return self.name(other)
        return "那位旅客"

    def _remember_person(self, actor, place, *, departed=False):
        person = self.people[actor]
        self.state["encountered"][actor] = {
            "id": actor, "name": person["name"], "role": person["role"],
            "last_seen": self.place_name(place), **({"departed": True} if departed else {}),
        }

    def observe_people(self):
        for actor in self.here("player"):
            self._remember_person(actor, self.location)

    def record(self, text, source, audience, *, fact=None, kind="observation", addressed_to=None, speaker=None,
               private=False, at=None, **metadata):
        audience = sorted(set(audience))
        if not audience:
            return
        entries = self.state["observations"]
        if kind == "observation" and not metadata and any(
            (row["text"], row["source"], row["audience"], row["fact"]) == (text, source, audience, fact)
            for row in entries
        ):
            return
        entries.append({"id": f"note_{len(entries) + 1}", "text": text, "source": source,
                        "audience": audience, "at": self.clock if at is None else at, "fact": fact, "kind": kind,
                        "addressed_to": addressed_to, "speaker": speaker, "private": private, **metadata})

    def record_action(self, actor, verb, audience, *, target=None, suffix="", source=None, **metadata):
        text = self.name(actor) + verb + (self.name(target) if target else "") + suffix
        self.record(text, source or self.place_name(self.position(actor)), audience,
                    actor=actor, target=target, action=[verb, suffix], **metadata)
        return observations.project(self, self.state["observations"][-1], "player")["text"]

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
            "phase": self.seed.get("phase", ""), "weather": self.seed.get("weather", ""), "location": {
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
                          **({"bolt_from": passage["bolt_from"]} if passage.get("bolt_from") else {}),
                          "minutes": passage["minutes"]}
                         for key, other, passage in self.neighbors(here)],
            "present": [{"id": other, "name": self.known_name(actor, other),
                         "role": self.people.get(other, {}).get("role", "旅客"),
                         "rank": self.people.get(other, {}).get("rank", 0)} for other in self.here(actor)],
            "items": [{"id": key, "name": item["name"], "holder": item["holder"], "state": item.get("state", ""),
                       **({"placement": item["placement"]} if item.get("placement") else {})}
                      for key, item in self.visible_items(actor).items()] + [
                      {"id": key, "name": item["name"], "holder": item["holder"], "state": item.get("state", ""),
                       "hidden_by_self": True, "concealment": item.get("concealment", "")}
                      for key, item in self.retrievable_hidden(actor).items()],
            "known": [{k: row[k] for k in ("id", "text", "source", "at", "fact", "kind")}
                      for row in keep.values() if row["kind"] != "claim"],
            "beliefs": observations.beliefs(known),
        }

    def apply(self, actor, call):
        require(isinstance(call, dict) and isinstance(call.get("tool"), str) and
                isinstance(call.get("args"), dict), "这个动作没有对象或做法。")
        tool, args = call["tool"], call["args"]
        allowed = _PLAYER_TOOLS if actor == "player" else _NPC_TOOLS
        require(tool in allowed and self.position(actor) is not None, "现在没有人能做这一步。")
        previous = self.to_dict()
        try:
            outcome = getattr(self, "_" + tool)(actor, **args)
            self.observe_people()
        except Exception as error:
            _restore_state(self.state, previous)
            if isinstance(error, TypeError):
                logger.debug("Invalid open TRPG tool arguments for %s", tool, exc_info=True)
                raise RulingError("这个动作缺少有效的对象或做法。") from None
            raise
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
        if unsupported_clue(name):
            raise RulingError("新增地点不能添写案情。")
        if unsupported_clue(scene):
            scene = f"你看清了{name}的轮廓。"
        self.places[place] = dict(name=name, scene=scene, dynamic=True, kind=words(kind, 32))
        self.state["passages"][f"extension_{place}"] = dict(ends=[self.position(actor), place], minutes=minutes)
        return Outcome("", public=False)

    def _create_npc(self, actor, npc, name, role, goal, place=None):
        npc = identifier(npc)
        name, goal, role = words(name, 48), words(goal), words(role, 32)
        require(npc not in ("player", *self.people) and name not in {self.name(x) for x in ("player", *self.people)},
                "此人已有记录。")
        here = self.position(actor)
        if place is not None and self.resolve_place(actor, place) != here:
            place = self.resolve_place(actor, place)
            require(self.state.get("last_knock", {}).get(actor) == [here, place], "得先与门内的人接触。")
            self.places.setdefault(place, {**self.seed["locations"][place], "dynamic": True}
                                  if place in self.seed["locations"] else self.places[place])
        else:
            place = here
        profile = self.seed.get("roles", {}).get(role, {})
        require(not profile.get("unique") or all(person["role"] != role for person in self.people.values()),
                "这个岗位的人已经有了。")
        require(not profile or self.places[place].get("kind") in profile["kinds"], "这个岗位此刻不会在这里。")
        require(not any(term in role for term in self.seed.get("reserved_roles", ())),
                "这个身份不能临时创建。")
        if unsupported_clue(goal) or goal.startswith(("隐瞒自己", "掩盖自己")):
            goal = "想弄清周围的情况，尽量少打扰旁人。"
        equipment = {f"{npc}_gear_{i}": {"holder": npc, **obj}
                     for i, obj in enumerate(profile.get("equipment", ()), 1)}
        require(self.state["items"].keys().isdisjoint(equipment), "装备编号已经用过。")
        self.people[npc] = dict(name=name, role=role, persona=" ".join((profile.get("brief", ""), goal)),
                                rank=profile.get("rank", 0), at=place, agenda=[], dynamic=True)
        self.state["items"].update(equipment)
        for fact in profile.get("facts", ()):
            self.record(self.seed["facts"][fact]["text"], "职务所知", [npc], fact=fact)
        nearby = place == self.location
        return Outcome(f"{name}出现在附近。" if nearby else "", public=nearby)

    def _create_item(self, actor, item, name, state):
        item = identifier(item)
        name, state = words(name, 48), words(state, 100)
        existing = {**self.seed["items"], **self.state["items"]}
        label = folded(name).replace("_", "")
        require(item not in existing and label and not unsupported_clue(name) and not _IMPROVISED_NAME.search(name)
                and all(label != folded(obj["name"]).replace("_", "") for obj in existing.values()),
                "临场物件需要一个独立的普通名称。")
        place = self.position(actor)
        self.state["items"][item] = dict(name=name, state=_UNVERIFIED_ITEM, description=state, holder=place,
                                         provenance={"kind": "improvised", "actor": actor,
                                                     "place": place, "at": self.clock})
        return Outcome(f"附近有{name}。")

    def _route(self, start, goal, *, blocked, actor=None):
        queue = deque([(start, [])])
        seen = {start}
        while queue:
            place, path = queue.popleft()
            if place == goal:
                return path
            for key, other, edge in self.neighbors(place):
                if actor and actor != "player" and not self.known_passage(actor, key):
                    continue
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

    def materialize(self, place):
        if place not in self.places:
            self.places[place] = {**self.seed["locations"][place], "dynamic": True}

    def _move(self, actor, to):
        to = self.resolve_place(actor, to) or identifier(to)
        start = self.position(actor)
        route = self._route(start, to, blocked=False, actor=actor)
        stopped_at = None
        if route is None:
            blocked = self._route(start, to, blocked=True, actor=actor) or []
            barrier = next((index for index, (_, _, edge) in enumerate(blocked)
                            if edge.get("locked") or edge.get("closed")), None)
            if barrier is None:
                raise RulingError("眼下没有通到那里的路。")
            stopped_at, _, edge = blocked[barrier]
            door = edge.get("name", "前面的门")
            condition = "锁着" if edge.get("locked") else "关着"
            if actor != "player" or barrier == 0:
                raise RulingError(f"{door}{condition}，路在门前断了。", observation=f"{door}{condition}，你没能过去。")
            route = blocked[:barrier]
            to = route[-1][1]
        if not route:
            return Outcome("")
        followers = [other for other in self.here(actor) if self.people.get(other, {}).get("following") == actor]
        if actor == "player":
            self.observe_people()
        elif start == self.position("player"):
            for traveler in (actor, *followers):
                if traveler != "player":
                    self._remember_person(traveler, start, departed=True)
        minutes = sum(edge["minutes"] for _, _, edge in route)
        events = []
        if minutes:
            timeline.depart(self, actor, route, followers)
            if actor != "player":
                leaving = start == self.position("player")
                return Outcome(f"{self.name(actor)}转身离开了你的视线。" if leaving else "", public=leaving)
            # Synchronous player movement consumes only the time actually travelled.
            # Outcome.minutes is the remaining time for the turn runner to settle.
            while actor in self.state["transit"]:
                leg = self.state["transit"][actor]["legs"][0]
                events.extend(self.advance(leg["at"] - self.clock))
        else:
            for _, place, _ in route:
                self.materialize(place)
                if actor == "player" and place not in self.state["discovered"]:
                    self.state["discovered"].append(place)
            if actor == "player":
                self.state["location"] = to
            else:
                self.people[actor]["at"] = to
                self.people[actor].pop("following", None)
            for follower in followers:
                self.people[follower]["at"] = to
        if actor == "player":
            self.record(self.places[self.location]["scene"], self.place_name(self.location), ["player"])
            if self.location != to:
                return Outcome(f"前路已断，你停在{self.place_name(self.location)}。", events=tuple(events))
            company = "、".join(self.name(other) for other in followers if self.position(other) == to)
            movement = f"你走到{self.place_name(to)}。" + (f"{company}一路同行。" if company else "")
            if stopped_at:
                edge = self.state["passages"][stopped_at]
                if edge.get("locked") or edge.get("closed"):
                    door = edge.get("name", "前面的门")
                    condition = "锁着" if edge.get("locked") else "关着"
                    observation = f"{door}{condition}，你停在门外。"
                    self.record(observation, self.place_name(to), ["player"])
                    movement += observation
            return Outcome(movement, events=tuple(events))
        if to == self.position("player"):
            return Outcome(f"{self.name(actor)}走到{self.place_name(to)}。")
        if start == self.position("player"):
            return Outcome(f"{self.name(actor)}转身离开了你的视线。")
        return Outcome("", public=False)

    def _door(self, actor, passage):
        here = self.position(actor)
        if isinstance(passage, str):
            for key, other, edge in self.neighbors(here):
                if key == passage and "name" in edge:
                    return edge
            target_place = self.resolve_place(actor, passage)
            if target_place == here:
                own_door = [edge for _, _, edge in self.neighbors(here) if edge.get("name") and (
                    edge.get("bolt_from") == here or folded(edge["name"]) == folded(self.place_name(here) + "门")
                )]
                if len(own_door) == 1:
                    return own_door[0]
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
        if actor != "player" and self.position(actor) == self.position("player") and not door.get("closed"):
            raise RulingError("你们已经在一处，不必再敲门。")
        name = door["name"]
        here = self.position(actor)
        towards = next(endpoint for endpoint in door["ends"] if endpoint != here)
        self.state.setdefault("last_knock", {})[actor] = [here, towards]
        if actor == "player" and self.seed["locations"].get(towards, {}).get("occupied") and not any(
            self.position(other) == towards for other in self.people
        ):
            resident = f"{towards}_resident"
            if resident not in self.people:
                self._create_npc(actor, resident, f"{self.place_name(towards)}的旅客", "旅客",
                                 "刚被吵醒，想问清外面发生了什么，再回去歇息。", place=towards)
        actors = [other for other in ("player", *self.people) if self.position(other) in door["ends"]]
        text = (f"你的手指在{name}上敲了几下。" if actor == "player"
                else f"{name}上传来几下敲击声。")
        self.record(f"{name}上传来几下敲击声。", name, actors, kind="knock", speaker=actor)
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
        if visible := [other for other in self.people if self.position(other) == towards]:
            text += " 你看见" + "、".join(self.name(other) for other in visible) + "。"
            if actor == "player":
                for other in visible:
                    self._remember_person(other, towards)
        self.record(text, place["name"], [actor])
        return Outcome(text, public=here == self.location)

    def _unlock(self, actor, passage, key=None):
        door = self._door(actor, passage)
        require(door is not None, "手够不到那道门。")
        require(door.get("locked"), "这道门没有上锁。")
        inside_latch = door.get("bolt_from") == self.position(actor)
        item = self.visible_items(actor).get(identifier(key)) if (key is not None and not inside_latch) else None
        require(inside_latch or item and item["holder"] == actor and item.get("key")
                and item["key"] == door.get("lock"),
                "手里没有能拨开这道锁的钥匙。")
        door["locked"] = False
        verb = (f"拨开{door['name']}的内闩。" if inside_latch
                else f"用{item['name']}解开{door['name']}的锁。")
        text = self.record_action(actor, verb, [actor, *self.here(actor)], item=None if inside_latch else key)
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

    def _lock(self, actor, passage, key=None):
        door = self._door(actor, passage)
        item = self.visible_items(actor).get(identifier(key)) if key is not None else None
        require(door and door.get("closed"), "门还没有关上。")
        inside_latch = key is None and door.get("bolt_from") == self.position(actor)
        require(inside_latch or item and item["holder"] == actor and item.get("key")
                and item["key"] == door.get("lock"), "手上的钥匙与这扇门的锁对不上。")
        door["locked"] = True
        return Outcome(f"{self.subject(actor)}锁上{door['name']}。", public=self.position(actor) == self.location)

    def _can_search_person(self, actor, target):
        return isinstance(target, str) and (target == actor or
                target in self.here(actor) and self.people.get(actor, {}).get("rank", 0) >= 2)

    def _inspect_container(self, actor, key, container):
        inside = {item: obj for item, obj in self.state["items"].items() if obj["holder"] == key}
        revealed = [obj["name"] for obj in inside.values() if obj.get("hidden")]
        for obj in inside.values():
            obj["hidden"] = False
        holdings = {key: container["holder"], **dict.fromkeys(inside, key)}
        if detail := container.get("inspect"):
            extras = [name for name in revealed if name not in detail]
            text = detail + ("里面还找到了" + "、".join(extras) + "。" if extras else "")
        elif inside:
            text = f"打开{container['name']}，里面放着" + "、".join(obj["name"] for obj in inside.values()) + "。"
        else:
            text = f"{container['name']}：" + (container.get("state") or "里面没有其他发现。")
        self.record(text, self.place_name(self.position(actor)), [actor], fact=container.get("fact"),
                    item=key, holdings=holdings, unverified=self._improvised(container) and not inside)
        return Outcome(text, 1, actor == "player")

    def _inspect(self, actor, item=None, search=None, target=None, within=None):
        place = self.position(actor)
        if item is None:
            if target is not None:
                require(isinstance(target, str), "需要说清要搜查的人或位置。")
                person = self.resolve_actor(target)
                if person is not None:
                    require(self._can_search_person(actor, person), "眼下无法翻查这个人的衣物。")
                    target = person
                elif target in self.visible_items(actor):
                    require(within in (None, target), "要查看的容器不明确。")
                    within, target = target, None
                else:
                    if search is None or search in ("搜查", "搜索", "查找", "翻找", "查看", "检查"):
                        search = target
                    target = None
            require(search is not None or within is not None, "还没有确定要查看哪一处。")
            search = words(search, 80) if search is not None else "查看"
            if within is not None:
                require(not target and isinstance(within, str) and within in self.visible_items(actor),
                        "够不到要查看的容器。")
                return self._inspect_container(actor, within, self.visible_items(actor)[within])
            search_key = folded(search)
            concealment_query = _concealment_key(search)
            room = self.resolve_place(actor, search) if target is None else None
            require(room in (None, place), "你得先到那里才能搜查。")
            same_place = room is not None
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
                if within or whole_area or any(name and name in concealment_query for name in map(_concealment_key, names)):
                    found.append((key, obj))
            if target:
                found = [(key, obj) for key, obj in self.state["items"].items() if obj["holder"] == target
                         and (obj.get("concealed_from_holder") or
                              target != actor and obj.get("hidden") and
                              (search in ("全身", "衣物") or
                               obj.get("concealment") and obj["concealment"] in search))]
            for _, obj in found:
                obj["hidden"] = False
                obj["concealed_from_holder"] = False
                obj.pop("hidden_by", None)
            if not found and not target and not within:
                visible_container = next(
                    ((key, obj) for key, obj in self.visible_items(actor).items()
                     if key == search or (folded(obj["name"]) and folded(obj["name"]) in search_key)),
                    None,
                )
                if visible_container:
                    return self._inspect_container(actor, *visible_container)
            text = ("你翻找了一阵，发现" + "、".join(obj["name"] for _, obj in found) + "。" if found
                    else "你翻找了一阵，没再发现其他物件。")
            minutes = 3
        else:
            obj = self.visible_items(actor).get(identifier(item))
            require(obj, "那个东西眼下看不到。")
            cannot_verify = obj.get("unreadable") or obj.get("condition_unknown") or self._improvised(obj)
            inspected = None if cannot_verify else obj.get("inspect")
            text = inspected or (obj["name"] + ("：" + obj["state"] if obj.get("state") else "。"))
            minutes = 0
        audience = [actor, *self.here(actor)] if target and target != actor else [actor]
        if item is None:
            text = self.record_action(actor, text.removeprefix("你"), audience, target_id=target,
                                      holdings={key: obj["holder"] for key, obj in found})
        else:
            unverified = self._improvised(obj)
            fact = None if cannot_verify else obj.get("fact")
            self.record(text, self.place_name(place), audience, fact=fact, unverified=unverified,
                        actor=actor, item=item, holdings={item: obj["holder"]})
        return Outcome(text, minutes, "player" in audience)

    def _take(self, actor, item, method="pick_up"):
        place = self.position(actor)
        obj = self.state["items"].get(identifier(item))
        require(obj and not obj.get("fixed"), "没有可以拿起的这件东西。")
        holder = obj["holder"]
        own_hidden = obj.get("hidden") and obj.get("hidden_by") == actor and not obj.get("concealed_from_holder")
        require(own_hidden or not (obj.get("hidden") or obj.get("concealed_from_holder")), "得先找出这件东西的藏处。")
        if method == "search_person":
            require(holder != actor and self._can_search_person(actor, holder), "眼下无法翻查这个人的衣物。")
        else:
            require(method == "pick_up" and holder == place or
                    method == "container" and holder in self.visible_items(actor) or
                    method == "stealth" and holder in self.here(actor),
                    "这个东西不在手边，需要接触持有者或先找出藏处。")
        obj.update(holder=actor, hidden=False, concealed_from_holder=False)
        obj.pop("hidden_by", None)
        default = self.seed["items"].get(item, {})
        if default.get("placed_state") and default["placed_state"] == obj.get("state") and not obj.get("altered"):
            obj["state"] = default.get("carried_state", "")
        obj.pop("placement", None)
        obj.pop("concealment", None)
        public = place == self.location and method != "stealth" or actor == "player"
        audience = [actor] if method == "stealth" else [actor, *self.here(actor)]
        text = self.record_action(actor, f"拿到了{obj['name']}。", audience, item=item, holdings={item: actor})
        return Outcome(text, 1, public)

    def _transfer(self, actor, item, to, method="hand"):
        place = self.position(actor)
        obj = self.visible_items(actor).get(identifier(item))
        require(obj and obj["holder"] == actor, "手上没有这件东西。")
        require(to in self.here(actor) and method in ("hand", "plant"), "双方不在一处，没办法把东西交过去。")
        obj.update(holder=to, hidden=method == "plant", concealed_from_holder=method == "plant",
                   concealment="衣袋" if method == "plant" else "")
        obj.pop("hidden_by", None)
        obj.pop("placement", None)
        planted = method == "plant"
        visible = place == self.location and (not planted or actor == "player")
        text = self.record_action(actor, f"把{obj['name']}" + ("放进" if planted else "交给"),
                                  [actor] if planted else [actor, *self.here(actor)],
                                  target=to, suffix="的衣袋。" if planted else "。", item=item, holdings={item: to})
        return Outcome(text, 1, visible)

    def _show(self, actor, item, to):
        item = identifier(item)
        obj = self.visible_items(actor).get(item)
        require(obj and obj["holder"] == actor and to in self.here(actor), "此刻无法出示这件东西。")
        text = self.record_action(actor, "向", [actor, to], target=to, suffix=f"出示{obj['name']}。",
                                  item=item, holdings={item: actor})
        if self.seed["items"].get(item, {}).get("registration_document") and to == self.state.get("boarding", {}).get("actor"):
            if not self._readable_document(item, actor):
                text += "票面无法核验，登记尚未完成。"
                return Outcome(text, public="player" in (actor, to))
            self.state["boarding"].setdefault("verified_documents", {})[actor] = item
            registered = self._register(to, actor)
            return Outcome(text + registered.text, registered.minutes, "player" in (actor, to))
        return Outcome(text, public="player" in (actor, to))

    def _drop(self, actor, item, where="地上"):
        item = identifier(item)
        visible = self.visible_items(actor)
        obj = visible.get(item)
        require(obj and obj["holder"] == actor, "手上没有这件东西。")
        where = _spot_name(where, "地上")
        place = self.position(actor)
        obj.update(holder=place, hidden=False, concealed_from_holder=False, concealment="", placement=where)
        obj.pop("hidden_by", None)
        text = self.record_action(actor, f"把{obj['name']}留在{where}。", [actor, *self.here(actor)],
                                  item=item, holdings={item: place})
        return Outcome(text, 1, place == self.location)

    def _hide(self, actor, item, where, in_item=None, carried=False):
        visible = self.visible_items(actor)
        obj = visible.get(identifier(item))
        require(obj and obj["holder"] == actor, "手上没有这件东西。")
        where = _spot_name(words(where, 80), "暗处")
        if isinstance(in_item, str) and in_item not in self.state["items"]:
            furnishing = _HIDE_FURNISHINGS.get(folded(in_item))
            if furnishing and furnishing in where:
                in_item = None
        require(type(carried) is bool and not (carried and in_item is not None), "藏放位置不明确。")
        personal = carried or any(term in where for term in ("袜筒", "我的口袋", "自己的口袋", "我衣袋", "我身上"))
        holder = actor if personal else self.position(actor)
        if in_item is not None:
            require(isinstance(in_item, str) and in_item in visible and in_item != item, "摸不到那个容器。")
            holder = in_item
        obj.update(holder=holder, hidden=True, hidden_by=actor, concealment=where)
        obj.pop("placement", None)
        text = self.record_action(actor, f"把{obj['name']}藏在{where}。", [actor], item=item, holdings={item: holder})
        return Outcome(text, 1, actor == "player")

    def _alter_item(self, actor, item, state):
        obj = self.visible_items(actor).get(identifier(item))
        require(obj and not obj.get("fixed"), "手边没有可以这样处理的物件。")
        state = words(state, 110)
        obj["altered"] = True
        if DOCUMENT_DAMAGE.search(state):
            obj["unreadable"] = True
        if self._improvised(obj):
            obj["condition"] = state
            text = f"{obj['name']}已被处理，来历仍未核实。"
        else:
            obj["state"] = state
            text = f"{obj['name']}现在{state}。"
        self.record(text, self.place_name(self.position(actor)), [actor, *self.here(actor)], item=item,
                    unverified=self._improvised(obj))
        return Outcome(text, 1, self.position(actor) == self.location)

    def _speak(self, actor, text, to=None, quiet=False, facts=None, medium="local", references=None):
        text = words(text, 1200 if actor == "player" else 440)
        require(type(quiet) is bool and medium in ("local", "call"), "这里无法传话。")
        nearby = self.here(actor)
        if medium == "call":
            require(to in nearby or isinstance(to, str) and self.position(to) in self.visible_places(actor),
                    "声音传不到那么远。")
            if to not in nearby:
                nearby = [*nearby, to]
        require(to is None or isinstance(to, str) and to in nearby, "说话的人和听话的人不在一处。")
        require(not quiet or to in self.here(actor), "低声说话需要一个在场的对象。")
        audience = [actor, to] if quiet else [actor, *nearby]
        known = self.knows(actor)
        cited = observations.evidence(known, facts, references)
        require(cited is not None, "这个角色没有亲历或听过那条信息。")
        utterance = folded(text)
        if not cited:
            # Verbatim relays through the direct speech path have no model-supplied IDs.
            for note in reversed(known):
                if not (note["fact"] or note["kind"] == "claim"):
                    continue
                quotation = folded(note["text"])
                if len(quotation) >= 5 and quotation in utterance:
                    cited[note.get("origin_id", note["id"])] = note["id"]
                    break
        if actor != "player":
            # Uncited banter or bluffing never grants a fact. Reject copied hidden evidence too.
            seen = {row["fact"] for row in known}
            for key, fact in self.seed["facts"].items():
                claim = folded(fact["text"])
                if key not in seen and claim and claim in utterance:
                    require(any(claim in folded(row["text"]) for row in known), "这条信息没有来源。")
        self.record(text, self.name(actor), audience, kind="speech", addressed_to=to,
                    speaker=actor, private=quiet, origins=list(cited))
        for origin, basis in cited.items():
            self.record(text, self.name(actor), [a for a in audience if a != actor], kind="claim",
                        speaker=actor, private=quiet, origin_id=origin, basis_id=basis)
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
        text = self.record_action(actor, "安排", [actor, *self.here(actor)], target=target,
                                  suffix=f"{status}。", source=npc["name"])
        return Outcome(text, 1, self.position(actor) == self.location)

    def _intend(self, actor, next_step):
        self.people[actor]["intention"] = words(next_step, 120) if next_step else None
        return Outcome("", public=False)

    def _readable_document(self, item, holder):
        obj = self.visible_items(holder).get(item)
        return (self.seed["items"].get(item, {}).get("registration_document") and obj and obj["holder"] == holder
                and not obj.get("unreadable") and not obj.get("condition_unknown"))

    def _register(self, actor, target):
        boarding = self.state.get("boarding", {})
        require(boarding.get("actor") == actor and self.people[actor]["rank"] >= 3 and
                isinstance(target, str) and target in self.here(actor), "需要到场的铁警当面登记。")
        registered = boarding.setdefault("registered", [])
        if target in registered:
            return Outcome("", public=False)
        document = boarding.get("verified_documents", {}).get(target)
        require(self._readable_document(document, target), "需要先核验当面出示的有效证件。")
        registered.append(target)
        text = self.record_action(actor, "在登记簿记下", [actor, *self.here(actor)],
                                  target=target, suffix="的姓名。", source="铁警登记")
        return Outcome(text, 1, self.location == self.position(actor))

    def _wait(self, actor, minutes=5, until=None, interruptible=None):
        require(interruptible is None or type(interruptible) is bool, "等待的方式不明确。")
        if until is not None:
            require(type(until) is int and 0 <= until - self.clock <= 1440, "等待的时刻不明确。")
            return Outcome("", until - self.clock, interruptible=interruptible is not False)
        require(type(minutes) is int and 0 < minutes <= 60, "需要说清这次要等多久。")
        return Outcome("", minutes, interruptible=interruptible is True)

    def _ending_holdings(self):
        items = self.state["items"]
        visible = self.visible_items("player")
        remembered = {}
        for note in self.knows("player"):
            if note["kind"] != "observation":
                continue
            remembered.update(note.get("holdings", {}))
            # Existing v2 saves have action operands but no holder snapshot.
            item, action = note.get("item"), note.get("action")
            if "holdings" not in note and item in items and action:
                name, verb = items[item]["name"], action[0]
                if verb in (f"把{name}交给", f"把{name}放进"):
                    remembered[item] = note.get("target")
                elif verb == f"拿到了{name}。" or action == ["向", f"出示{name}。"]:
                    remembered[item] = note.get("actor")
                elif verb.startswith(f"把{name}藏在"):
                    remembered.pop(item, None)
        for item in dict.fromkeys(self.seed.get("ending_items", remembered)):
            if item not in items:
                continue
            name = items[item]["name"]
            if item in visible:
                if visible[item]["holder"] != "player":
                    yield f"{name}还在{self.place_name(self.location)}。"
                continue
            holder = remembered.get(item)
            if holder == "player" or holder in self.people:
                yield f"你最后确认时，{name}在{self.subject(holder)}手中。"
            elif holder in items:
                yield f"你最后确认时，{name}在{items[holder]['name']}里。"
            elif holder in self.places or holder in self.seed["locations"]:
                yield f"你最后确认时，{name}留在{self.place_name(holder)}。"

    def finish(self):
        if self.state["ending"] is None:
            view = self.player_view()
            place = self.place_name(self.location)
            lines = [f"{view['time']}，你在{place}结束这局。"]
            if inventory := "、".join(item["name"] for item in view["inventory"]):
                lines.append(f"你随身带着{inventory}。")
            lines.extend(self._ending_holdings())
            if status := self.state.get("actor_status", {}).get("player"):
                lines.append(f"你{status}。")
            present = {person["id"] for person in view["npcs"]}
            for person in view["npcs"]:
                status = person.get("status")
                lines.append(f"{person['name']}在{place}" + (f"，{status}。" if status else "。"))
            for actor, person in self.state["encountered"].items():
                if actor in present:
                    continue
                name, last_seen = person["name"], person["last_seen"]
                if person.get("departed"):
                    lines.append(f"你见到{name}离开{last_seen}，此后未再见到。")
                else:
                    lines.append(f"你上次见到{name}是在{last_seen}。")
            self.state["ending"] = {"title": "本局收场", "text": "".join(lines)}
        return self.state["ending"]

    def next_checkpoint(self, limit):
        return timeline.next_checkpoint(self, limit)

    def approach(self, actor, destination, *, enter_open=False):
        here = self.position(actor)
        if here is None or here == destination:
            return None
        route = (self._route(here, destination, blocked=False, actor=actor)
                 or self._route(here, destination, blocked=True, actor=actor))
        if not route:
            return None
        reached, minutes = here, 0
        for key, place, edge in route:
            if place == destination and edge.get("name") and (
                not enter_open or edge.get("locked") or edge.get("closed")
            ):
                return reached, key, minutes
            if edge.get("locked") or edge.get("closed"):
                return None
            reached = place
            minutes += edge["minutes"]
        return reached, None, minutes

    def visit(self, actor, destination, *, enter_open=False):
        approach = self.approach(actor, destination, enter_open=enter_open)
        if not approach:
            return []
        reached, passage, _ = approach
        outcomes = []
        if reached != self.position(actor):
            outcomes.append(self.apply(actor, {"tool": "move", "args": {"to": reached}}))
        if passage:
            trip = self.state["transit"].get(actor)
            if trip:
                trip["knock"] = passage
            elif reached != self.position("player") or self.state["passages"][passage].get("closed"):
                outcomes.append(self.apply(actor, {"tool": "knock", "args": {"passage": passage}}))
        return outcomes

    def _board_police(self, event):
        actor = event["actor"]
        procedure = event["boarding"]
        edge = self.state["passages"][procedure["entry_passage"]]
        self.state["transit"].pop(actor, None)
        self.people[actor]["at"] = procedure["entry"]
        edge.update(closed=True, locked=True)
        self.state["boarding"] = {"at": event["at"], "actor": actor, "sealed": True, "contact": None}
        self.observe_people()
        current = self.places.get(self.location) or self.seed["locations"][self.location]
        outside = current.get("kind") == "车外"
        text = procedure["outside_notice"] if outside else procedure["notice"]
        self.record(text, "铁警到场", ["player"], event_id=event["id"], actor=actor)
        messages = [text]
        if outside or self.position("player") is None:
            return messages
        for outcome in self.visit(actor, self.location, enter_open=True):
            if outcome.public and outcome.text:
                messages.append(outcome.text)
        if actor in self.state["transit"]:
            self.state["boarding"]["approaching"] = self.location
        else:
            messages.extend(self._boarding_notice(actor))
        return messages

    def _boarding_notice(self, actor):
        here = self.position(actor)
        if here == self.location or any(other == self.location for _, other, _ in self.neighbors(here)):
            self.state["boarding"]["contact"] = self.location
            self.state["boarding"]["waiting_at_door"] = here != self.location
            text = ("铁警在你面前停下，等你出示证件。"
                    if here == self.location else "铁警停在门外，等你开门登记、接受检查。")
            self.record(text, "铁警到场", ["player", actor])
            return [text]
        return []

    def advance(self, minutes):
        return timeline.advance(self, minutes)

    def boarding_contact(self):
        events = []
        boarding = self.state.get("boarding", {})
        if "approaching" in boarding and self.position(boarding["actor"]) is not None:
            if boarding.pop("approaching") == self.position("player"):
                return self._boarding_notice(boarding["actor"])
        if boarding.get("waiting_at_door") and boarding["contact"] == self.position("player"):
            officer = boarding["actor"]
            here = self.position(officer)
            if any(other == self.location and not (edge.get("closed") or edge.get("locked"))
                   for _, other, edge in self.neighbors(here)):
                self.apply(officer, {"tool": "move", "args": {"to": self.location}})
                boarding["waiting_at_door"] = False
                if self.position(officer) is None:
                    boarding["approaching"] = self.location
                    return events
                text = f"{self.name(officer)}走到你面前，翻开登记簿，等你出示证件。"
                self.record(text, "铁警到场", ["player", officer])
                events.append(text)
        return events


_PLAYER_TOOLS = frozenset({
    "create_location", "create_npc", "create_item", "move", "unlock", "lock", "open", "close",
    "inspect", "peek", "knock", "take", "transfer", "show", "drop", "hide", "alter_item", "speak", "wait",
})
_NPC_TOOLS = frozenset({
    "move", "unlock", "lock", "open", "close", "inspect", "take", "transfer", "show", "drop", "hide",
    "alter_item", "peek", "knock", "speak", "follow", "order", "intervene", "intend", "register",
})
