import json
import shutil
from pathlib import Path

import pytest

from game_engine import GameEngine
from test_engine_turns import ScriptedModel


EMBER_WORDS = "我照着罗谢货签抄好字样，取出箱里有三道錾纹的钢，抱在怀里，告诉赶车人可以跟我去米拉那里当面对质。"
POST_WORDS = "我照着药签抄下收货地址，提起冷藏药筐，邀请阿佟跟我去旧石堤。"


def open_at_checkpoint(tmp_path, story, *, paper=True, steel="cart"):
    source = Path(__file__).resolve().parents[1]/"data/stories"/story
    for path in source.glob("*.json"):
        shutil.copy(path,tmp_path)
    model = ScriptedModel()
    model.proposal = {"action":"invite","target":"ferry_carter","trip":"forge"}
    engine = GameEngine(str(tmp_path),llm=model)
    saved = json.loads(engine.snapshot_path.read_text())
    world = saved["world"]
    if story=="tidepost":
        world.update(location="shed",clock=977)
    else:
        world.update(location="forest_edge",site="ferry",clock=1209)
        world["items"]["sunsteel_ingot"].update(holder=steel,transfers=[{"at":1165,"from":"cellar","to":"cart"}])
        world["facts"]["cart_cargo"]["sources"]["player"] = {"at":1201,"source":"查看货车木箱"}
        world["items"]["paper"]["holder"] = "player" if paper else "used"
    engine.snapshot_path.write_text(json.dumps(saved))
    return engine,model


@pytest.mark.parametrize(("story","words","copy","exhibit","original","person","place"),[
    ("emberlight_demo_v1",EMBER_WORDS,"copy_paper","steel_marks","sunsteel_ingot","ferry_carter","forest_edge"),
    ("tidepost",POST_WORDS,"copy_blank","clinic_tag","meds","tong","shed"),
])
def test_write_take_and_invite_commit_in_order(tmp_path,story,words,copy,exhibit,original,person,place):
    engine,model = open_at_checkpoint(tmp_path,story)
    result = engine.process_turn(words)
    restored = GameEngine(str(tmp_path),conversation_id=engine.session_id,llm=model)
    assert restored.session_payload()["world_view"] == result["world_view"]
    w = json.loads(restored.snapshot_path.read_text())["world"]
    log = w["turn_log"]
    assert [(r["turn"],r["intent"]["action"],r["outcome"]) for r in log] == [
        (1,"transcribe","success"),(1,"story_rule","success"),(1,"invite","blocked")]
    assert w["items"][copy]["copied_from"]==exhibit and w["items"][copy]["holder"]=="player"
    assert w["items"][original]["holder"]=="player" and w["location"]==place
    assert log[2]["intent"]["target"]==person
    assert w["items"][copy]["copied_at"] < w["items"][original]["transfers"][-1]["at"]
    assert model.plans==0


@pytest.mark.parametrize(("paper","steel","actions"),[
    (False,"cart",["transcribe"]),
    (True,"outside",["transcribe","story_rule"]),
])
def test_unfinished_steps_are_named_and_never_applied(tmp_path,paper,steel,actions):
    engine,model = open_at_checkpoint(tmp_path,"emberlight_demo_v1",paper=paper,steel=steel)
    result = engine.process_turn(EMBER_WORDS)
    w = json.loads(engine.snapshot_path.read_text())["world"]
    assert [r["intent"]["action"] for r in w["turn_log"]]==actions
    assert w["turn_log"][-1]["outcome"]=="blocked" and "还没开始" in result["narration"]
    assert ("copy_paper" in w["items"])==paper and w["items"]["sunsteel_ingot"]["holder"]==steel
    assert w["location"]=="forest_edge" and model.plans==0


def test_looking_at_an_existing_copy_does_not_use_fresh_paper(tmp_path):
    engine,model = open_at_checkpoint(tmp_path,"tidepost")
    model.proposal = {"action":"transcribe","exhibit":"clinic_tag"}
    engine.process_turn("我看看他抄好的药签写着什么。")
    w = json.loads(engine.snapshot_path.read_text())["world"]
    assert "copy_blank" not in w["items"] and w["items"]["blank"]["holder"]=="player"


def test_label_and_loose_item_can_be_handled_after_leaving_original_shelf(tmp_path):
    engine,model = open_at_checkpoint(tmp_path,"tidepost")
    saved = json.loads(engine.snapshot_path.read_text())
    saved["world"]["location"] = "pier"
    saved["world"]["items"]["meds"]["holder"] = "pier"
    engine.snapshot_path.write_text(json.dumps(saved))
    engine.process_turn("我照着药签抄好收件人，提起冷藏药筐。")
    w = json.loads(engine.snapshot_path.read_text())["world"]
    assert [r["intent"]["action"] for r in w["turn_log"]]==["transcribe","take"]
    assert w["items"]["meds"]["holder"]=="player" and w["items"]["copy_blank"]["copied_from"]=="clinic_tag"
    assert model.plans==0
