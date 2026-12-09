from copy import deepcopy

import pytest

from test_scenario_framework import act
from test_witness_dialogue import open_story


TWO_RECEIPTS = "我请乔姐和值班员当面核对舱里蜡封完好的邮袋，收下六封回执，盖今天的收件章；同时向阿佟要诊所签下的药筐回单。"
RETRIEVE = "用舱扣钥匙开锁，取出防潮邮袋，拿到窗口提交给值班员。"
ASK_SAILOR = "乔姐，你在这儿等着核单，能给我看一眼船运邮袋的收件回单吗？"


def land(game, boat, cart=None):
    w = game.world_state
    act(w,"move",destination="shed")
    if cart:
        act(w,"story_rule",rule="repair")
        assert act(w,"story_rule",rule="land",item=cart)["outcome"]=="success"
    act(w,"take",item=boat)
    act(w,"move",destination="pier")
    assert act(w,"story_rule",rule="ship_"+boat)["outcome"]=="success"
    act(w,"story_rule",rule="board_deck")
    act(w,"wait",until_minute=1020)
    assert w.location=="opposite" and w.clock==1028
    game._store(w,game.get_transcript_entries(),0)
    return w


@pytest.mark.parametrize(("boat","cart","words"),[
    ("mail","meds",TWO_RECEIPTS),
    ("meds","mail","我请乔姐和值班员核对船运药筐的收件时间，再向阿佟要招考处签下的邮袋回单。"),
])
def test_counter_and_other_carrier_each_answer_only_for_the_named_cargo(tmp_path,boat,cart,words):
    game,model=open_story(tmp_path,"tidepost")
    w=land(game,boat,cart)
    items=deepcopy(w.state["items"])
    text=game.process_turn(words)["narration"]
    w=game.world_state
    facts={"arrival:boat/"+boat:"qiao","arrival:land/"+cart:"tong"}
    assert model.plans==0 and model.voices==[]
    assert set(w.state["follow_through"]["checked"])=={f+"/"+who for f,who in facts.items()}
    for fact,who in facts.items():
        at=w.state["arrival_receipts"][fact]["at"]
        assert f"{at//60:02d}:{at%60:02d}" in text
        assert w.name(who) in w.state["facts"][fact]["sources"]["player"]["source"]
    assert w.state["items"]==items


def test_empty_hold_existing_receipt_vocative_book_and_close(tmp_path):
    game,model=open_story(tmp_path,"tidepost")
    w=land(game,"mail","meds")
    items=deepcopy(w.state["items"])
    text=game.process_turn(RETRIEVE)["narration"]
    assert "船舱里没有防潮邮袋" in text and "17:08" in text
    assert set(game.world_state.state["follow_through"]["checked"])=={"arrival:boat/mail/register"}
    text=game.process_turn(ASK_SAILOR)["narration"]
    assert "乔姐" in text and "原先" not in text and "17:08" in text
    assert "arrival:boat/mail/qiao" in game.world_state.state["follow_through"]["checked"]
    assert not game.world_state.knows("player","arrival:land/meds")
    game.process_turn("我翻交班簿，核对邮袋和药筐的签收。")
    assert "arrival:land/meds/register" in game.world_state.state["follow_through"]["checked"]
    game.process_turn(game.world_state.player_view()["appointment"]["action"])
    assert game.world_state.clock==1040 and game.world_state.state["ending"]
    assert game.world_state.state["items"]==items and model.plans==0


def test_requesting_a_stamp_then_reading_two_register_entries_preserves_both_sources(tmp_path):
    game,_=open_story(tmp_path,"tidepost")
    w=land(game,"meds","mail")
    stock=deepcopy(w.state["items"])
    words="我请阿佟拿出招考回执的收件章，再翻值班员桌上的交班簿查药筐和邮袋各是什么时辰收件的。"
    reply=game.process_turn(words)
    finding=reply["narration"]
    assert "章留在窗口" in finding and "17:08" in finding
    assert set(game.world_state.state["follow_through"]["checked"])=={
        "arrival:land/mail/tong","arrival:land/mail/register","arrival:boat/meds/register"}
    assert game.world_state.state["items"]==stock


@pytest.mark.parametrize(("who","absent"),[("乔姐",True),("阿佟",False)])
def test_absent_or_other_signatory_cannot_speak_for_a_completed_delivery(tmp_path,who,absent):
    game,model=open_story(tmp_path,"tidepost")
    w=land(game,"mail","meds")
    if absent:
        w.state["relocations"]["qiao"]="pier"
        game._store(w,game.get_transcript_entries(),0)
    text=game.process_turn(who+"，能给我看一下邮袋的回单吗？")["narration"]
    assert "交班簿" in text and "17:08" not in text
    assert not game.world_state.state["follow_through"]["checked"] and model.plans==0


def test_cargo_never_sent_cannot_be_recovered_at_the_receiving_bank(tmp_path):
    game,model=open_story(tmp_path,"tidepost")
    w=land(game,"meds")
    items=deepcopy(w.state["items"])
    text=game.process_turn(RETRIEVE)["narration"]
    assert "船舱里没有防潮邮袋" in text and "没在这一页" in text
    assert game.world_state.state["items"]==items and game.world_state._holder("mail")=="shed"
    assert not game.world_state.state["follow_through"]["checked"] and model.plans==0


def test_other_counter_carrier_cargo_and_container_names(tmp_path):
    game,model=open_story(tmp_path,"tidepost")
    seed=game.seed
    seed["npcs"]["qiao"].update(name="林澄",aliases=[])
    desk=seed["scenario"]["follow_through"]["receipt_desk"]
    desk["recipients"]=["库吏"]
    seed["cargo_holds"]={"boat":{"name":"驳车厢","terms":["车厢"],"receiving_place":"opposite"}}
    slip=next(s["receipt"] for s in seed["scenario"]["settlement"] if s.get("receipt",{}).get("fact")=="arrival:boat/mail")
    slip["text"]="库吏点收了末班驳车送来的蓝布卷。"
    w=game.world_state
    w.state["items"]["mail"].update(name="蓝布卷",aliases=["布卷"])
    game._store(w,game.get_transcript_entries(),0)
    w=land(game,"mail")
    items=deepcopy(w.state["items"])
    question="林澄，能让我看一下布卷的签收联吗？"
    text=game.process_turn(question)["narration"]
    assert "林澄" in text and "蓝布卷" in text and "17:08" in text
    text=game.process_turn("从车厢取出蓝布卷，递给库吏。")["narration"]
    assert "驳车厢里没有蓝布卷" in text and "17:08" in text
    assert game.world_state.state["items"]==items and model.plans==0
