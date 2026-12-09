import json
import shutil
from pathlib import Path

from agents.dm_agent import DMAgent
from game_engine import GameEngine
from test_engine_turns import ScriptedModel
from test_scenario_framework import act, new_world


QUESTION = "我蹲下和阿佟一起看推车，问他旧石堤能不能步行送邮袋，谁收，走一趟要多久。"


def test_asking_for_walking_directions_keeps_the_cargo_and_clock_at_the_conversation(tmp_path):
    for path in (Path(__file__).resolve().parents[1] / "data/stories/tidepost").glob("*.json"):
        shutil.copy(path,tmp_path)
    model = ScriptedModel()
    model.proposal = {"action":"story_rule","rule":"land","item":"mail"}
    engine = GameEngine(str(tmp_path),llm=model)
    saved = json.loads(engine.snapshot_path.read_text())
    saved["world"].update(clock=979,location="shed")
    engine.snapshot_path.write_text(json.dumps(saved))
    result = engine.process_turn(QUESTION)
    world = json.loads(engine.snapshot_path.read_text())["world"]
    assert model.plans == 0
    assert [(r["intent"]["action"],r["outcome"]) for r in world["turn_log"]]==[("ask","success")]
    assert all(term in result["narration"] for term in ("阿佟","背邮袋","第二级","堤口到对岸","六分钟","没掐过表","小余"))
    assert "青岬招考处" not in result["narration"]
    assert world["location"]=="shed" and world["clock"]==981
    assert world["items"]["mail"]["holder"]=="shed" and not world.get("receipts") and not world["flags"].get("cart")
    assert world["facts"]["foot_time"]["sources"]["player"]["source"]=="阿佟当面答复"
    assert "player" not in world["facts"]["mail_address"]["sources"]


def test_changing_the_listener_changes_which_parts_can_be_answered():
    w = new_world("tidepost")
    missing = DMAgent.explicit_intent(w.dm_view(),QUESTION)
    assert missing["target"]=="tong" and w.apply(missing,QUESTION)["outcome"]=="blocked"
    assert not w.knows("player","foot_time") and not w.knows("player","mail_address")
    words = QUESTION.replace("阿佟","小余")
    plan = DMAgent.explicit_intent(w.dm_view(),words)
    line = "".join(w.apply(plan,words)["beats"])
    assert all(term in line for term in ("我没走过","青岬招考处","阿佟"))
    assert w.knows("player","mail_address") and not w.knows("player","foot_time")


def test_asking_about_the_flooded_path_and_commissioning_a_cart_are_distinct():
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    early = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    w.state["clock"] = 998
    late = "".join(w.apply(DMAgent.explicit_intent(w.dm_view(),QUESTION),QUESTION)["beats"])
    assert "别下堤" in late and "背邮袋能走" not in late and w._holder("mail")=="shed"
    act(early,"story_rule",rule="repair")
    request = "我把防潮邮袋当面交给阿佟，请他用修好的车走旧石堤，把六封回执送到对岸招考处盖收件章。"
    plan = DMAgent.explicit_intent(early.dm_view(),request)
    assert plan["action"]=="story_rule" and plan["rule"]=="land"
    assert early.apply(plan,request)["outcome"]=="success" and early._holder("mail")=="tong"
