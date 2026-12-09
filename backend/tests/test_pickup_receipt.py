import json

import pytest

import pickup_receipt
from test_witness_dialogue import open_story


WORDS = "取出有三道錾纹的钢，用纸给车夫留张收据，我亲自带回去让米拉辨认。"


def load_cart(tmp_path,paper=True):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    world=game.world_state
    world.state.update(clock=1213,location="forest_edge",site="ferry")
    world._give("sunsteel_ingot","cart")
    world.learn("cart_cargo","player","掀开篷布")
    if not paper:
        world._give("paper","used")
    game._store(world,game.get_transcript_entries(),0)
    return game,model


def test_player_leaves_an_accurate_receipt_before_seeking_the_expert(tmp_path):
    game,model=load_cart(tmp_path)
    result=game.process_turn(WORDS,expected_turn=0,request_id="leave-with-driver")
    world=game.world_state
    note=world.state["items"]["note_paper"]
    assert model.plans==0 and world._holder("sunsteel_ingot")=="player"
    assert note["name"]=="取物收据" and note["holder"]=="ferry_carter" and note["author"]=="player"
    assert note["pickup"]=={"at":1213,"from":"cart","to":"player","ordinal":2,
                            "item":"sunsteel_ingot","place":"forest_edge","site":"ferry"}
    assert "20:13" in note["written"] and "渡口" in note["written"] and "錾纹" in note["written"]
    assert "日耀钢" not in note["written"] and "罗谢" not in note["written"]
    assert world._holder("paper")=="used" and world.location=="forge" and world.flags["wick"]=="none"
    assert world.knows("player","confirmed:steel_marks/mira_blacksmith")
    assert not world.knows("ferry_carter","confirmed:steel_marks/mira_blacksmith")
    assert any(m.get("note")=="note_paper" and m["text"]==note["written"] for m in world.state["memories"]["ferry_carter"])
    assert result["narration"].index("接过取物收据")<result["narration"].index("我打的")
    persisted=json.loads(game.snapshot_path.read_text())
    game.process_turn(WORDS,expected_turn=0,request_id="leave-with-driver")
    assert json.loads(game.snapshot_path.read_text())==persisted
    world.state.update(location="forest_edge",site="ferry")
    world.state["memories"]["ferry_carter"].append({"note":"newer_letter","text":"另一张信。"})
    game._store(world,game.get_transcript_entries(),1)
    recall=game.process_turn("问赶车人，那张取物收据上写了什么？")
    assert note["written"] in recall["narration"] and "另一张信" not in recall["narration"]


@pytest.mark.parametrize(("paper","words"),[
    (False,WORDS),(True,WORDS.replace("给车夫","给小栀的奶奶"))
])
def test_missing_paper_or_recipient_keeps_the_pickup_but_cancels_the_rest(tmp_path,paper,words):
    game,model=load_cart(tmp_path,paper)
    result=game.process_turn(words)
    world=game.world_state
    assert model.plans==0 and world._holder("sunsteel_ingot")=="player"
    assert world.location=="forest_edge" and world.state["site"]=="ferry"
    assert "取物收据" not in [r["name"] for r in world.state["items"].values()]
    assert not world.knows("player","confirmed:steel_marks/mira_blacksmith")
    assert "还没" in result["narration"]


def test_without_a_request_for_a_receipt_paper_stays_blank(tmp_path):
    game,model=load_cart(tmp_path)
    game.process_turn(WORDS.replace("用纸给车夫留张收据，",""))
    w=game.world_state
    assert model.plans==0 and w._holder("paper")=="player" and w._holder("sunsteel_ingot")=="player"
    assert w.location=="forge" and w.knows("player","confirmed:steel_marks/mira_blacksmith")


def test_another_story_uses_its_own_transfer_recipient_expert_and_workplace(tmp_path):
    game,model=open_story(tmp_path,"tidepost")
    w=game.world_state
    w.state.update(clock=978,location="shed")
    game._store(w,game.get_transcript_entries(),0)
    words="提起冷藏药筐，用纸给阿佟留张收据，我亲自带回潮尺邮所让小余辨认。"
    result=game.process_turn(words)
    w=game.world_state
    receipts=[n for n in w.state["items"].values() if n.get("pickup")]
    assert model.plans==0 and len(receipts)==1
    note=receipts[0]
    assert note["holder"]=="tong" and note["pickup"]["from"]=="shed" and "冷藏药筐" in note["written"]
    assert w._holder("meds")=="player" and w.location=="office" and w.knows("yu","seen:clinic_tag")
    assert "签收" not in note["written"] and not w.state.get("pending_arrivals")
    assert "只认收件人" in result["narration"]


def test_a_proposed_receipt_is_not_enough_without_a_matching_physical_transfer(tmp_path):
    game,_=load_cart(tmp_path)
    w=game.world_state
    step=pickup_receipt.sequence(w.dm_view(),WORDS)["steps"][1][1]
    result=w.apply(step,step["_clause_source"])
    assert result["outcome"]=="blocked" and w._holder("paper")=="player"
    assert not any(v.get("pickup") for v in w.state["items"].values())
