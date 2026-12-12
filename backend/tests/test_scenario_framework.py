import json
from pathlib import Path


from scenario_world import ScenarioWorld
from world_state import WorldState


STORIES = Path(__file__).resolve().parents[1] / "data/stories"


def new_world(name):
    root = STORIES / name
    seed = json.loads((root / "story_seed.json").read_text())
    pc = json.loads(next(root.glob("pc_*.json")).read_text())
    return (ScenarioWorld if "scenario" in seed else WorldState).new(seed,pc)


def act(world, action, **params):
    return world.apply({"action":action,**params},"试玩行动")


def test_route_deadline_prevents_late_dispatch_and_does_not_move_cargo_or_create_receipt():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    w.state["clock"]=995
    assert act(w,"story_rule",rule="land",item="meds")["outcome"]=="blocked"
    assert not w.state.get("pending_arrivals") and not w.player_view()["receipts"]
    assert w._holder("meds")=="shed" and w.positions()["tong"]=="shed"
