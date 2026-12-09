import json
import shutil

import pytest

import receipt_signature
from game_engine import GameEngine
from test_engine_turns import ScriptedModel
from test_scenario_framework import STORIES, act, new_world


REQUEST = "提药筐回潮尺邮所，告诉小余邮袋几点由谁走哪条路送了，请她在便笺上签字留底。"


def dispatched():
    world = new_world("tidepost")
    act(world,"move",destination="shed")
    act(world,"story_rule",rule="repair")
    act(world,"story_rule",rule="land",item="mail")
    act(world,"take",item="meds")
    return world


def test_reporting_then_signing_through_the_player_turn(tmp_path):
    for source in (STORIES/"tidepost").glob("*.json"):
        shutil.copy(source,tmp_path)
    world = dispatched()
    engine = GameEngine(str(tmp_path),llm=ScriptedModel())
    save = json.loads(engine.snapshot_path.read_text())
    save["world"] = world.to_dict()
    engine.snapshot_path.write_text(json.dumps(save))
    result = engine.process_turn(REQUEST)
    state = json.loads(engine.snapshot_path.read_text())["world"]
    signed = state["items"]["signed_blank"]
    assert state["location"]=="office" and signed["author"]=="yu" and signed["basis"]=="reported"
    assert state["items"]["blank"]["holder"]=="used" and signed["holder"]=="player"
    assert "据来人口述" in signed["written"] and "阿佟" in signed["written"]
    assert signed["written"] in result["narration"]
    assert state["facts"][signed["signed_fact"]]["sources"]["yu"]["source"]=="玩家当面转告"
    assert "yu" not in state["facts"]["arrival:land/mail"]["sources"]
    assert "signature:signed_blank" in {row["id"] for row in result["world_view"]["clues"]}
    assert any(m.get("note")=="signed_blank" for m in state["memories"]["yu"])
    restored = type(world).from_dict(state,world.seed,world.pc)
    line = act(restored,"read_note",item="signed_blank")["beats"]
    assert signed["written"] in "".join(line) and "自己的便条" not in "".join(line)


def test_known_handoff_signer_can_document_what_they_personally_received():
    w=dispatched()
    act(w,"wait",until_minute=w.clock+8)
    w.state["location"]="opposite"
    words="请阿佟在便笺上签名留一份邮袋交接的底。"
    p=receipt_signature.intent(w.dm_view(),words)
    assert w.apply(p,words)["outcome"]=="success"
    note=w.state["items"]["signed_blank"]
    assert note["basis"]=="witnessed" and note["written"].startswith("亲见") and "阿佟" in note["written"]


@pytest.mark.parametrize("words",[
    "请阿佟就亲手接走防潮邮袋这件事在便笺上签名。",
    "请阿佟在便笺上签名，证明你亲手接走防潮邮袋。",
    "请阿佟在便笺上签名，写明防潮邮袋由你当面接过。",
    "请阿佟在便笺上签名，注明这次防潮邮袋的交接。",
])
def test_signature_subject_can_follow_the_request_without_changing_the_record(words):
    w=dispatched()
    act(w,"wait",until_minute=w.clock+8)
    w.state["location"]="opposite"
    p=receipt_signature.intent(w.dm_view(),words)
    assert p and w.apply(p,words)["outcome"]=="success"
    note=w.state["items"]["signed_blank"]
    assert (note["author"], note["basis"], note["signed_fact"])==("tong","witnessed","receipt:land/mail/mail")
    assert w.apply(p,words)["outcome"]=="already"


@pytest.mark.parametrize("qualifier",[
    "证明防潮邮袋已经到岸","写明诊所收下了防潮邮袋","证明防潮邮袋由小余交给诊所",
    "证明你亲手接走防潮邮袋和另一箱回执",
])
def test_handoff_does_not_authorize_a_signature_to_an_unrelated_assertion(qualifier):
    w=dispatched()
    act(w,"wait",until_minute=w.clock+8)
    w.state["location"]="opposite"
    words="请阿佟在便笺上签名，"+qualifier+"。"
    p=receipt_signature.intent(w.dm_view(),words)
    assert p and w.apply(p,words)["outcome"]=="blocked"
    assert w._holder("blank")=="player" and "signed_blank" not in w.state["items"]


def test_reporting_clauses_still_reach_the_right_signer_with_a_trailing_subject():
    w=dispatched()
    w.state["location"]="office"
    words="告诉小余防潮邮袋已经交给阿佟，请她在纸上签名，写明这次防潮邮袋的交接。"
    p=receipt_signature.intent(w.dm_view(),words)
    assert [(step["action"],step["target"]) for _,step in p["steps"]]==[("share","yu"),("sign_handover","yu")]
    for source,step in p["steps"]:
        assert w.apply({**step,"_rule_text":step.get("_clause_source",source)},source)["outcome"]=="success"
    assert w.state["items"]["signed_blank"]["basis"]=="reported"
    assert not w.knows("yu","arrival:land/mail")


@pytest.mark.parametrize(("words","move"),[
    ("请小余在便笺上签字证明邮袋已经送到。","office"),
    ("请小余替阿佟签字证明邮袋交运。","office"),
    ("请小余在便笺上签名确认邮袋交运。","pier"),
    ("请小余在空白便笺上签名，稍后我来补写。","office"),
])
def test_refusal_fabricates_neither_signature_nor_knowledge(words,move):
    w=dispatched()
    w.state["location"]=move
    p=receipt_signature.intent(w.dm_view(),words) or {"action":"sign_handover","target":"yu","fact":"receipt:land/mail/mail"}
    assert w.apply(p,words)["outcome"]=="blocked"
    assert w._holder("blank")=="player" and "signed_blank" not in w.state["items"]
    assert not w.knows("yu","arrival:land/mail")


def test_emberlight_report_signing_uses_the_same_custody_fact():
    w=new_world("emberlight_demo_v1")
    act(w,"story_rule",destination="forge",rule="work_stage_light")
    act(w,"story_rule",destination="village_square",rule="hand_stage_light")
    words="告诉村长薄铜戏灯交给了小栀，请他在纸上签字留底。"
    p=receipt_signature.intent(w.dm_view(),words)
    assert p is not None
    for source,step in p["steps"]:
        assert w.apply({**step,"_rule_text":step.get("_clause_source",source)},source)["outcome"]=="success"
    signed=w.state["items"]["signed_paper"]
    assert signed["author"]=="village_head" and signed["basis"]=="reported"
    assert "小栀" in signed["written"] and "据来人口述" in signed["written"]


def test_third_party_gossip_cannot_become_a_report_received_from_the_player():
    w=dispatched()
    w.state["location"]="office"
    fact="receipt:land/mail/mail"
    w.learn(fact,"yu","听岸边邻人转告")
    words="请小余在便笺上签字记录邮袋交运。"
    before=w.to_dict()
    assert w.apply(receipt_signature.intent(w.dm_view(),words),words)["outcome"]=="blocked"
    assert w.state["items"]==before["items"] and not w.knows("yu","arrival:land/mail")


def test_no_paper_means_no_signature_even_after_a_real_report():
    w=dispatched()
    w.state["location"]="office"
    act(w,"share",target="yu",fact="receipt:land/mail/mail")
    w._give("blank","used")
    words="请小余在便笺上签字记录邮袋交运。"
    result=w.apply(receipt_signature.intent(w.dm_view(),words),words)
    assert result["outcome"]=="blocked" and "空纸" in "".join(result["beats"])
    assert "signed_blank" not in w.state["items"]
