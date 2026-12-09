import json
import shutil
from pathlib import Path

import pytest

from game_engine import GameEngine
from intent import station_request
from test_engine_turns import ScriptedModel
from test_scenario_framework import new_world


WORDS = "我把药筐提到东栈桥，告诉乔姐诊所已经断药，请她收下药筐，我拿钥匙扣牢舱门，尽快出船。"


def game(tmp_path, *, key="player", cargo="player", booked=False):
    source = Path(__file__).resolve().parents[1]/"data/stories/tidepost"
    for f in source.glob("*.json"):
        shutil.copy(f,tmp_path)
    model = ScriptedModel()
    model.proposal = {"action":"ask","target":"qiao"}
    engine = GameEngine(str(tmp_path),llm=model)
    data = json.loads(engine.snapshot_path.read_text())
    w = data["world"]
    w.update(location="office",clock=994)
    w["items"]["key"]["holder"] = key
    w["items"]["meds"]["holder"] = cargo
    if booked:
        w["flags"]["booked"] = "mail"
        w["items"]["mail"]["holder"] = "boat"
    engine.snapshot_path.write_text(json.dumps(data))
    return engine,model


@pytest.mark.parametrize(("key","cargo","occupied","expected"),[
    ("player","player",False,"success"),
    ("office","player",False,"blocked"),
    ("player","shed",False,"blocked"),
    ("player","player",True,"blocked"),
])
def test_operator_hears_report_before_loading_exact_cargo(tmp_path,key,cargo,occupied,expected):
    engine,model = game(tmp_path,key=key,cargo=cargo,booked=occupied)
    result = engine.process_turn(WORDS)
    d=json.loads(engine.snapshot_path.read_text())["world"]
    assert d["turn_log"][-1]["outcome"]==expected and model.plans==0
    if cargo=="shed":
        assert d["location"]=="office" and len(d["turn_log"])==1
        return
    assert [r["intent"]["action"] for r in d["turn_log"]]==["take","move","share","story_rule"]
    assert d["location"]=="pier" and d["items"]["meds"]["holder"]==("boat" if expected=="success" else cargo)
    assert d["items"]["mail"]["holder"]==("boat" if occupied else "shed")
    assert sum(t["to"]=="boat" for t in d["items"]["meds"].get("transfers",[]))==int(expected=="success")
    assert any(m["text"]=="诊所已经断药" and m.get("听到方式")=="听来访者当面转述" for m in d["memories"]["qiao"])
    assert not any(m["text"]=="诊所已经断药" for m in d["memories"]["yu"])
    assert "qiao" not in d["facts"]["clinic"]["sources"]
    restored = GameEngine(str(tmp_path),conversation_id=engine.session_id,llm=model)
    assert restored.session_payload()["world_view"]==result["world_view"]


@pytest.mark.parametrize("words",[
    "告诉乔姐诊所已经断药，请她收下药筐，能用钥匙扣牢舱门吗？",
    "告诉乔姐诊所已经断药，请她收下药筐，不要扣牢舱门。",
    "请她收下药筐，我拿钥匙扣牢舱门。",
    "告诉小余诊所已经断药，请她收下药筐，我拿钥匙扣牢舱门。",
])
def test_load_request_needs_a_committed_action_and_unambiguous_operator(words):
    assert station_request(new_world("tidepost").dm_view(),words) is None


@pytest.mark.parametrize(("rule","words"),[
    ("ship_meds","请乔姐收下药筐，不要扣牢舱门。"),
    ("ship_meds","我能用钥匙扣牢舱门吗？"),
    ("ship_mail","请乔姐收下药筐，我拿钥匙扣牢舱门。"),
])
def test_model_cannot_book_a_different_cargo_or_turn_a_question_into_delivery(rule,words):
    w = new_world("tidepost")
    w.state["location"]="pier"
    w._give("mail","player")
    w._give("meds","player")
    assert w.apply({"action":"story_rule","rule":rule},words)["outcome"]=="blocked"
    assert w._holder("meds")==w._holder("mail")=="player" and not w.flags.get("booked")
