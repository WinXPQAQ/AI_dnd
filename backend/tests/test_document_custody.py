import json

import pytest

import document_custody
from agents.dm_agent import DMAgent
from test_engine_turns import adventure
from test_scenario_framework import act, new_world


@pytest.mark.parametrize(("story","copy_name","recipient","recipient_name","source","place"),[
    ("emberlight_demo_v1","货签抄条","village_head","村长","steel_marks","village_square"),
    ("tidepost","药签抄条","yu","小余","clinic_tag","office"),
])
def test_depositing_a_copy_and_reclaiming_it_requires_the_actual_keeper(story,copy_name,recipient,recipient_name,source,place):
    w = new_world(story)
    w.state["items"]["my_copy"] = {
        "name":copy_name,"holder":"player","portable":True,"written":"此处有字，下面留白。",
        "copied_from":source,"copied_at":w.clock,"author":"player"}
    text = "把"+copy_name+"递给"+recipient_name+"，请他收好。"
    deposit = DMAgent.explicit_intent(w.dm_view(),text)
    assert deposit == {"action":"deposit_note","item":"my_copy","target":recipient}
    assert w.apply(deposit,text)["outcome"] == "success" and w._holder("my_copy")==recipient
    assert not w.knows(recipient,"copy:my_copy")
    assert w.state["items"]["my_copy"]["deposit"]["place"]==place
    repeated = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert repeated.apply(deposit,text)["outcome"]=="already"
    assert len(repeated.state["items"]["my_copy"]["transfers"])==1
    restore = "我向"+recipient_name+"取回"+copy_name+"。"
    get_it = DMAgent.explicit_intent(w.dm_view(),restore)
    absent = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    act(absent,"move",destination="chapel" if story.startswith("emberlight") else "shed")
    assert absent.apply(get_it,restore)["outcome"]=="blocked" and absent._holder("my_copy")==recipient
    assert w.apply(get_it,restore)["outcome"]=="success" and w._holder("my_copy")=="player"
    assert "deposit" not in w.state["items"]["my_copy"]


def test_named_copy_can_be_left_with_a_request_without_notifying_an_absent_merchant():
    w = new_world("emberlight_demo_v1")
    w.state.update(location="forge",clock=1227)
    w.state["items"]["copy_paper"] = {"name":"货签抄条","holder":"player","portable":True,
        "written":"罗谢货栈。货名栏空白。","copied_from":"steel_marks","author":"player"}
    text = "到广场把货签抄条交给村长保管，请他找哈兰当面核对这笔货，不要先报他的罪名。"
    p = DMAgent.explicit_intent(w.dm_view(),text)
    assert p["destination"]=="village_square" and p["requested_peer"]=="merchant_harlan"
    memory = list(w.state["memories"]["merchant_harlan"])
    assert "不在跟前" in "".join(w.apply(p,text)["beats"])
    assert w._holder("copy_paper")=="village_head" and w.location=="village_square"
    assert w.state["items"]["copy_paper"]["deposit"]["requested_peer"]=="merchant_harlan"
    assert w.state["memories"]["merchant_harlan"]==memory
    assert not w.knows("village_head","caught") and not w.knows("village_head","copy:copy_paper")


def test_legacy_key_copy_can_be_left_with_the_person_then_questioned(adventure):
    engine, model = adventure
    save = json.loads(engine.snapshot_path.read_text())
    save["world"].update(location="tavern",clock=1097)
    save["world"]["items"]["key_note"] = {"name":"领钥簿抄条","holder":"player"}
    engine.snapshot_path.write_text(json.dumps(save))
    model.proposal = {"action":"ask","target":"merchant_harlan"}
    words = "我把抄条当面交给托马斯老卫兵保管，问他巡更时是否在铁匠铺外见过运货的人。"
    result = engine.process_turn(words)
    state = engine.world_state
    sheet = state.state["items"]["key_note"]
    guard = "old_guard_tomas"
    assert sheet["holder"]==guard and sheet["deposit"]["keeper"]==guard and sheet["written"]
    assert len(sheet["transfers"])==1 and "原账" not in result["narration"]
    assert [(row["intent"]["action"],row["intent"]["target"]) for row in state.state["turn_log"]]==[
        ("deposit_note",guard),("ask",guard)]
    assert not state.knows(guard,"copy:key_note") and not state.knows("merchant_harlan","copy:key_note")
    engine.process_turn("我向托马斯取回这张抄条。")
    assert engine.world_state._holder("key_note")=="player"


def test_unnamed_copy_is_resolved_only_if_unique_and_relevant():
    w = new_world("tidepost")
    w.state["items"]["first"] = {"name":"药签抄条","holder":"player","written":"甲","copied_from":"label_a"}
    w.state["items"]["second"] = {"name":"货签抄条","holder":"pier","written":"乙","copied_from":"label_b"}
    words = "我把抄条当面递给小余保管。"
    assert document_custody.resolve(w.dm_view(),words)["item"]=="first"
    assert not document_custody.resolve(w.dm_view(),words.replace("把抄条","把粮仓抄条"))
    w._give("second","player")
    assert not document_custody.resolve(w.dm_view(),words)
