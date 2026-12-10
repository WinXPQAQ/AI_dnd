import json
import shutil
from pathlib import Path

import pytest

from game_engine import GameEngine
from test_engine_turns import ScriptedModel


ORIGINAL = "我把冷藏药筐拿起来。石堤断了，我要先看能不能让冰撑到下一班。"


@pytest.fixture
def shelf(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data/stories/tidepost"
    for path in source.glob("*.json"):
        shutil.copy(path,tmp_path)
    model = ScriptedModel()
    model.proposal = {"action":"story_rule","rule":"land","item":"meds"}
    engine = GameEngine(str(tmp_path),llm=model)
    saved = json.loads(engine.snapshot_path.read_text())
    saved["world"].update(clock=1006,location="shed")
    engine.snapshot_path.write_text(json.dumps(saved))
    return engine, model


@pytest.mark.parametrize(("words","item","feature","fact","other"), [
    (ORIGINAL,"meds","没写能保冷几小时","clinic","mail_address"),
    ("我拿起防潮邮袋，看看袋口的蜡印。","mail","蜡印还完整","mail_address","clinic"),
])
def test_lift_and_assess_keeps_the_source_of_the_observation(shelf, words, item, feature, fact, other):
    engine,model = shelf
    view = engine.process_turn(words)
    assert feature in view["narration"] and view["world_view"]["location"]["id"]=="shed"
    world = json.loads(engine.snapshot_path.read_text())["world"]
    assert [(r["intent"]["action"],r["outcome"]) for r in world["turn_log"]] == [
        ("take","success"),("read_exhibit","success")]
    assert world["items"][item]["holder"]=="player" and len(world["items"][item]["transfers"])==1
    assert "亲自检视" in world["facts"][fact]["sources"]["player"]["source"]
    assert "player" not in world["facts"][other]["sources"]
    assert model.plans==0


def test_remote_item_cannot_be_picked_up_or_inspected(shelf):
    engine,model = shelf
    saved = json.loads(engine.snapshot_path.read_text())
    saved["world"]["items"]["meds"]["holder"]="clinic"
    engine.snapshot_path.write_text(json.dumps(saved))
    view = engine.process_turn(ORIGINAL)
    world = json.loads(engine.snapshot_path.read_text())["world"]
    assert world["items"]["meds"]["holder"]=="clinic" and world["clock"]==1006
    assert "看不清" not in view["narration"] and "渗水" not in view["narration"]
    assert world["turn_log"][0]["outcome"]=="blocked" and len(world["turn_log"])==1
    assert "player" not in world["facts"]["clinic"]["sources"] and model.plans==0


@pytest.mark.parametrize(("words","observed"), [
    ("我不把冷藏药筐拿起来，只查看药签。",True),
    ("如果我把冷藏药筐拿起来，余冰够吗？",False),
    ("我不要拿起冷藏药筐。",False),
    ("假如我把药筐拿起来呢？",False),
    ("查看冷藏药筐。",True),
])
def test_inspecting_or_considering_is_not_a_pickup(shelf,words,observed):
    engine,model=shelf
    view=engine.process_turn(words)
    world=json.loads(engine.snapshot_path.read_text())["world"]
    assert world["items"]["meds"]["holder"]=="shed" and model.plans==0
    assert ("player" in world["facts"]["clinic"]["sources"])==observed
    assert ("正往外渗水" in view["narration"])==observed


def test_deadline_in_the_travel_clause_does_not_move_the_pickup_to_the_destination():
    from intent import carrying_trip
    from test_scenario_framework import act, new_world
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    for item,label in (("meds","冷藏药筐"),("mail","防潮邮袋")):
        run = type(w).from_dict(w.to_dict(),w.seed,w.pc)
        words = "我提起"+label+"，趁冰没化光带它回潮尺邮所。"
        plan = carrying_trip(run.dm_view(),words)
        first,second = plan["steps"]
        assert first[1] == {"action":"take","item":item}
        assert second[1] == {"action":"move","destination":"office"}
        for phrase,step in plan["steps"]:
            assert run.apply(step,phrase)["outcome"] == "success"
        assert run.location=="office" and run._holder(item)=="player"
    assert carrying_trip(w.dm_view(),"我提起冷藏药筐，问阿佟能不能带它回潮尺邮所？") is None


@pytest.mark.parametrize(("holder", "destination", "minutes", "steps", "ending_holder"), [
    ("shed", "office", 5, [("take", "success"), ("move", "success")], "player"),
    ("player", "office", 3, [("take", "success"), ("move", "success")], "player"),
    ("tong", "shed", 0, [("take", "blocked")], "tong"),
    ("pier", "shed", 0, [("take", "blocked")], "pier"),
])
def test_carry_back_takes_the_mail_before_travelling(shelf, holder, destination, minutes, steps, ending_holder):
    engine, model = shelf
    saved = json.loads(engine.snapshot_path.read_text())
    start = saved["world"]["clock"]
    saved["world"]["items"]["mail"]["holder"] = holder
    engine.snapshot_path.write_text(json.dumps(saved))
    model.proposal = {"action": "place", "destination": "office", "item": "mail", "detail": "防潮邮袋"}

    result = engine.process_turn("我把防潮邮袋搬回潮尺邮所")

    world = json.loads(engine.snapshot_path.read_text())["world"]
    assert result["world_view"]["location"]["id"] == destination
    assert world["clock"] - start == minutes
    mail = world["items"]["mail"]
    assert mail["holder"] == ending_holder
    transfers = mail.get("transfers", [])
    if holder == "shed":
        assert transfers == [{"at": start, "from": "shed", "to": "player", "place": "shed", "site": None}]
    else:
        assert transfers == []
    assert [(row["intent"]["action"], row["outcome"]) for row in world["turn_log"]] == steps
    assert model.plans == 0


def test_carry_back_resolves_aliases_and_ignores_final_punctuation(shelf):
    from intent import carrying_trip

    engine, _ = shelf
    plan = carrying_trip(engine.world_state.dm_view(), "将邮袋搬回到邮所！")
    assert [step for _, step in plan["steps"]] == [
        {"action": "take", "item": "mail"},
        {"action": "move", "destination": "office"},
    ]


@pytest.mark.parametrize("words", [
    "如果我把防潮邮袋搬回潮尺邮所呢？",
    "我不把防潮邮袋搬回潮尺邮所。",
    "我说：‘我把防潮邮袋搬回潮尺邮所。’",
    "我把防潮邮袋搬回潮尺邮所旁的小巷。",
])
def test_carry_back_only_grounds_an_explicit_return_to_a_known_place(shelf, words):
    from intent import carrying_trip

    engine, _ = shelf
    assert carrying_trip(engine.world_state.dm_view(), words) is None


@pytest.mark.parametrize("ambiguous", ["item", "destination"])
def test_carry_back_does_not_choose_between_matching_aliases(shelf, ambiguous):
    from intent import carrying_trip

    engine, _ = shelf
    world = engine.world_state.dm_view()
    if ambiguous == "item":
        world["items"]["meds"]["aliases"].append("邮袋")
    else:
        world["place_aliases"]["pier"].append("邮所")
    assert carrying_trip(world, "我把邮袋搬回邮所") is None
