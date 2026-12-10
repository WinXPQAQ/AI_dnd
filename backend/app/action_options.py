"""Bind player shortcuts to a public entity, archive, and turn."""

import hmac
import json
from dataclasses import dataclass


@dataclass(frozen=True)
class ActionOption:
    id: str
    label: str
    kind: str
    target_id: str
    text: str
    proposal: dict

    def public_view(self):
        return {"id": self.id, "label": self.label, "kind": self.kind, "target_id": self.target_id}


class ActionOptions:
    def __init__(self, secret, story_scope, session_id):
        self.secret = secret.encode() if isinstance(secret, str) else secret
        self.scope = (story_scope, session_id)

    def _option(self, turn, kind, entity, label, text, proposal, *, subject=None):
        target = entity["id"]
        binding = ["aidnd-action-v1", *self.scope, turn, kind, target]
        if subject is not None:
            binding.append(subject)
        message = json.dumps(binding, separators=(",", ":")).encode()
        identifier = hmac.digest(self.secret, message, "sha256").hex()
        return ActionOption(identifier, label, kind, target, text, proposal)

    def available(self, world_view, turn, *, world=None):
        if world_view["finished"]:
            return
        combat = world_view.get("combat")
        if combat is not None:
            yield from self._combat_options(turn, combat)
            if combat["encounter"] is not None:
                return
        authored = world.seed.get("scene_actions") if world is not None else None
        scene = authored.get(world_view["location"]["id"], {}) if authored is not None else {}
        if authored is not None:
            yield from self._inspections(world, scene, turn)
            appointment = world_view.get("appointment")
            if scene.get("close") and appointment and world.available_closings():
                text = appointment["action"]
                place = world_view["location"]
                yield self._option(turn, "appointment", place, scene["close"], text,
                                   {"action": "attend", "destination": place["id"]}, subject=text)
        for place in world_view["location"]["connections"]:
            name = place["name"]
            yield self._option(turn, "move", place, f"前往{name}", f"我前往{name}。",
                               {"action": "move", "destination": place["id"]})
        for person in world_view["npcs"]:
            yield self._talk(turn, person, scene, world=world, contextual=authored is not None)
        if world_view["npcs"]:
            for item in world_view["inventory"]:
                if authored is not None and item["id"] not in scene.get("show", []):
                    continue
                name = item["name"]
                yield self._option(turn, "show", item, f"出示{name}", f"我出示{name}。",
                                   {"action": "show_carried", "item": item["id"]})

    def _combat_options(self, turn, combat):
        encounter = combat["encounter"]
        if encounter is None and combat["unspent_points"]:
            for stat, label, text in (("attack", "攻击 +1", "加攻击"), ("defense", "防御 +1", "加防御"),
                                      ("hp", "生命上限 +4", "加生命")):
                yield self._option(turn, "combat_upgrade", {"id": stat}, label, text,
                                   {"action": "combat_upgrade", "stat": stat})
        opponents = (encounter,) if encounter is not None else combat["available_encounters"]
        for opponent in opponents:
            text = f"攻击{opponent['name']}"
            label = f"{text}（生命 {opponent['hp']}/{opponent['max_hp']}）"
            yield self._option(turn, "combat_attack", opponent, label, text,
                               {"action": "combat_attack", "target": opponent["id"]})

    def _talk(self, turn, person, scene, *, world, contextual):
        name = person["name"]
        topic = scene.get("talk", {}).get(person["id"], {})
        topic = next((view for view in topic.get("views", []) if world.matches(view["if"])), topic)
        prompt = topic.get("question", "眼下有什么需要留意的？" if contextual else "你好。")
        prefix = f"我问{name}" if contextual else f"我向{name}说"
        label = topic.get("label", f"与{name}搭话")
        return self._option(turn, "talk", person, label, f"{prefix}：“{prompt}”",
                            {"action": "talk", "target": person["id"], "utterance": prompt},
                            subject=prompt if contextual else None)

    def _inspections(self, world, scene, turn):
        for entry in scene.get("inspect", []):
            if not world.matches(entry.get("if", {})):
                continue
            key = entry["rule"]
            rule = world.seed["rules"].get(key)
            if not rule or not all(world.matches(check["if"]) for check in rule.get("requires", [])):
                continue
            if not rule.get("repeatable") and key in world.state.get("completed_rules", []):
                continue
            yield self._option(turn, "inspect", {"id": key}, entry["label"], entry["text"],
                               {"action": "story_rule", "rule": key})
