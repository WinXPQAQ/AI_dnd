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

    def _option(self, turn, kind, entity, label, text, proposal):
        target = entity["id"]
        message = json.dumps(["aidnd-action-v1", *self.scope, turn, kind, target], separators=(",", ":")).encode()
        identifier = hmac.digest(self.secret, message, "sha256").hex()
        return ActionOption(identifier, label, kind, target, text, proposal)

    def available(self, world_view, turn):
        if world_view["finished"]:
            return
        for place in world_view["location"]["connections"]:
            name = place["name"]
            yield self._option(turn, "move", place, f"前往{name}", f"我前往{name}。",
                               {"action": "move", "destination": place["id"]})
        for person in world_view["npcs"]:
            name = person["name"]
            yield self._option(turn, "talk", person, f"与{name}搭话", f"我向{name}说：“你好。”",
                               {"action": "talk", "target": person["id"], "utterance": "你好。"})
        if world_view["npcs"]:
            for item in world_view["inventory"]:
                name = item["name"]
                yield self._option(turn, "show", item, f"出示{name}", f"我出示{name}。",
                                   {"action": "show_carried", "item": item["id"]})
