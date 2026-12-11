"""Resolve deterministic combat in stories that define encounters."""
from bisect import bisect_right
import re


_UPGRADES = {"攻击": "attack", "防御": "defense", "生命": "hp"}
_COMBAT_ACTIONS = {"combat_attack", "combat_upgrade", "combat_status"}
_DESCRIBED_ATTACK = re.compile(
    r"我?(?:(?:握紧|举起)(?:兵刃|武器)(?:迎上去|冲上去)?|迎上去|冲上去|(?:拔|抽出?)[刀剑][，,]?\s*)攻击(.+)"
)
_REPEAT_ATTACK = re.compile(r"我?再(?:砍|劈|斩)一刀")


def initialize(world):
    if "combat" not in world.seed or "combat" in world.state:
        return
    hero = world.seed["combat"]["player"]
    world.state["combat"] = {
        "hp": hero["hp"], "max_hp": hero["hp"], "attack": hero["attack"],
        "defense": hero["defense"], "xp": 0, "unspent_points": 0,
        "active": None, "enemy_hp": 0, "defeated": [],
    }


def _level(world):
    thresholds = world.seed["combat"]["level_xp"]
    return bisect_right(thresholds, world.state["combat"]["xp"]) + 1


def _available(world):
    if world.state["ending"]:
        return ()
    encounters = world.seed["combat"]["encounters"]
    record = world.state["combat"]
    if record["active"]:
        return (record["active"],)
    return tuple(key for key, enemy in encounters.items()
                 if key not in record["defeated"] and enemy["location"] == world.location
                 and world.matches(enemy.get("requires", {})))


def _enemy_view(world, key):
    enemy = world.seed["combat"]["encounters"][key]
    record = world.state["combat"]
    current_hp = record["enemy_hp"] if record["active"] == key else enemy["hp"]
    return {"id": key, "name": enemy["name"], "hp": current_hp, "max_hp": enemy["hp"],
            "attack": enemy["attack"], "defense": enemy["defense"]}


def player_view(world):
    record = world.state["combat"]
    level = _level(world)
    thresholds = world.seed["combat"]["level_xp"]
    encounters = [_enemy_view(world, key) for key in _available(world)]
    return {**{key: record[key] for key in ("hp", "max_hp", "attack", "defense", "xp", "unspent_points")},
            "level": level, "next_level_xp": thresholds[level - 1] if level <= len(thresholds) else None,
            "encounter": encounters[0] if record["active"] and encounters else None,
            "available_encounters": encounters}


def explicit_intent(world, text):
    """Recognize only direct player commands against the current encounter menu."""
    if "combat" not in world.seed:
        return None
    words = text.strip().rstrip("。！!").rstrip()
    if words == "查看属性":
        return {"action": "combat_status"}
    upgrade = re.fullmatch(r"加(攻击|防御|生命)", words)
    if upgrade:
        return {"action": "combat_upgrade", "stat": _UPGRADES[upgrade[1]]}
    if _REPEAT_ATTACK.fullmatch(words):
        active = world.state["combat"]["active"]
        return {"action": "combat_attack", "target": active} if active in _available(world) else None
    if words in ("攻击", "继续攻击"):
        available = _available(world)
        return {"action": "combat_attack", "target": available[0] if len(available) == 1 else None}
    described = _DESCRIBED_ATTACK.fullmatch(words)
    if described or words.startswith("攻击"):
        name = (described[1] if described else words[2:]).strip()
        enemies = world.seed["combat"]["encounters"]
        matches = [key for key in _available(world) if enemies[key]["name"] == name]
        if matches or (not described and not name.endswith(("吗", "么", "呢"))
                       and re.fullmatch(r"[\w·-]{1,16}", name)):
            return {"action": "combat_attack", "target": matches[0] if len(matches) == 1 else None}
    return None


def crossing_intent(world, text):
    """Bind an authored way across an encounter to the ordinary passage rule."""
    words = re.sub(r"[\s，,]", "", text).rstrip("。！!")
    for passage in world.seed.get("passages", ()):
        crossing = passage.get("crossing_intent", {})
        if crossing.get("from") == world.location and words in crossing["phrases"]:
            destination = next(place for place in passage["ends"] if place != world.location)
            return {"action": "move", "destination": destination}
    return None


def _block(ruling, message):
    ruling["outcome"] = "blocked"
    ruling["beats"].append(message)


def _summary(world):
    hero = player_view(world)
    text = (f"等级 {hero['level']}，生命 {hero['hp']}/{hero['max_hp']}，"
            f"攻击 {hero['attack']}，防御 {hero['defense']}，经验 {hero['xp']}。")
    if hero["unspent_points"]:
        text += f"还有 {hero['unspent_points']} 点可分配。"
    return text


def _upgrade(world, stat, ruling):
    record = world.state["combat"]
    if record["active"]:
        return _block(ruling, "先解决眼前的对手，再分配升级点数。")
    if stat not in _UPGRADES.values() or not record["unspent_points"]:
        return _block(ruling, "当前无法分配这个属性。每升一级可选攻击、防御或生命之一。")
    record["unspent_points"] -= 1
    if stat == "hp":
        record["max_hp"] += 4
        record["hp"] += 4
    else:
        record[stat] += 1
    narration = world.seed["combat"].get("narration", {}).get("upgrades", {})
    ruling["beats"].append(narration.get(stat) or _summary(world))


def award_xp(world, amount):
    record = world.state["combat"]
    previous_level = _level(world)
    record["xp"] += amount
    level = _level(world)
    gained = level - previous_level
    record["unspent_points"] += gained
    if gained:
        level_up = world.seed["combat"].get("narration", {}).get("level_up")
        return level_up or f"你升到 {level} 级，获得 {gained} 点。可以提升攻击、防御或生命。"
    return None


def _attack(world, target, ruling):
    if target not in _available(world):
        return _block(ruling, "眼下没有这个可以攻击的对手。请选择当前场景中的敌人。")
    record = world.state["combat"]
    enemy = world.seed["combat"]["encounters"][target]
    if not record["active"]:
        record.update(active=target, enemy_hp=enemy["hp"])

    damage = min(record["enemy_hp"], max(1, record["attack"] - enemy["defense"]))
    record["enemy_hp"] -= damage
    name = enemy["name"]
    narration = enemy.get("narration", {})
    if record["enemy_hp"] or not narration.get("victory"):
        ruling["beats"].append(narration.get("strike") or
                               f"你攻击{name}，造成 {damage} 点伤害。{name}的生命剩余 {record['enemy_hp']}。")
    if not record["enemy_hp"]:
        record["active"] = None
        record["defeated"].append(target)
        if enemy.get("victory_flag"):
            world.flags[enemy["victory_flag"]] = True
        ruling["beats"].append(narration.get("victory") or f"你击败了{name}，获得 {enemy['xp']} 点经验。")
        if level_up := award_xp(world, enemy["xp"]):
            ruling["beats"].append(level_up)
    else:
        damage = min(record["hp"], max(1, enemy["attack"] - record["defense"]))
        record["hp"] -= damage
        ruling["beats"].append(narration.get("counter") or
                               f"{name}反击，造成 {damage} 点伤害。你的生命剩余 {record['hp']}/{record['max_hp']}。")
        if not record["hp"]:
            record["active"] = None
            world.state["settled"] = True
            world.state["ending"] = {"title": "旅程止步", "text": f"你在与{name}的战斗中倒下。旅程到此为止。",
                                     "receipts": []}
            ruling["finished"] = True
            return
    ruling["interrupted"] = bool(world._advance(1, ruling["beats"]))
    ruling["finished"] = bool(world.state["ending"])
    if ruling["interrupted"] or ruling["finished"]:
        record["active"] = None


def apply(world, proposal, text, ruling, *, typed=False):
    """Return whether combat handled or blocked this action."""
    if "combat" not in world.seed:
        return False
    action = proposal.get("action")
    if action not in _COMBAT_ACTIONS:
        if not world.state["combat"]["active"]:
            return False
        _block(ruling, "战斗还在进行。请选择攻击眼前的对手，或查看属性。")
        return True
    if world.state["ending"]:
        ruling["finished"] = True
        _block(ruling, "这趟冒险已经结束。")
        return True

    if not typed:
        explicit = explicit_intent(world, text)
        if not explicit or any(proposal.get(key) != value for key, value in explicit.items()):
            _block(ruling, "请明确选择一个战斗动作。")
            return True
    if action == "combat_attack":
        _attack(world, proposal.get("target"), ruling)
    elif action == "combat_upgrade":
        _upgrade(world, proposal.get("stat"), ruling)
    else:
        ruling["beats"].append(_summary(world))
    return True
