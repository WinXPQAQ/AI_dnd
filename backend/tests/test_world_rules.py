import json
from pathlib import Path

import pytest

import emberlight as e
from world_state import WorldState


STORY = Path(__file__).resolve().parents[1] / "data/stories/emberlight_demo_v1"


@pytest.fixture
def world():
    seed = json.loads((STORY / "story_seed.json").read_text())
    pc = json.loads((STORY / "pc_seren_arclight.json").read_text())
    return WorldState.new(seed, pc)


def act(w, action, **p):
    return w.apply({"action": action, **p}, p.get("statement", "玩家行动"))


def test_ledger_ownership_loan_return_and_save(world):
    act(world, "move", destination=e.FORGE)
    assert act(world, "borrow", item=e.LEDGER)["outcome"] == "cost"
    act(world, "pledge", item=e.LETTER, target=e.MIRA, statement="我答应保密")
    assert world._holder(e.LEDGER) == e.FORGE and world._holder(e.COPY) == e.PLAYER
    assert world._holder(e.LETTER) == e.MIRA and world.knows(e.PLAYER, "payment")
    act(world, "borrow", item=e.LEDGER)
    assert act(world,"return",item=e.LETTER)["outcome"] == "blocked"
    act(world,"return",item=e.LEDGER)
    act(world,"return",item=e.LETTER)
    restored = WorldState.from_dict(json.loads(json.dumps(world.to_dict())), world.seed, world.pc)
    assert restored.to_dict() == world.to_dict()
    assert restored.player_view() == world.player_view()
    assert restored._holder(e.LEDGER) == e.FORGE and restored._holder(e.LETTER) == e.PLAYER
