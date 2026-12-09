import pytest

import note_relay
from test_scenario_framework import act, new_world
from test_witness_dialogue import open_story


POST = "我把便条交给乔姐，拜托她下回见到小余时捎给他。"
FESTIVAL = "我把便条交给托马斯，托他转交给村长。"
CONTENT = "收到回执的那个人叫白榆，这是我自己听来的。"


def write(world):
    assert world.write_personal_note(CONTENT)[1]=="success"
    return next(key for key,item in world.state["items"].items() if item.get("written")==CONTENT)


def test_postal_visitor_can_leave_the_actual_note_for_a_later_meeting(tmp_path):
    game,model=open_story(tmp_path,"tidepost")
    w=game.world_state
    w.state.update(clock=1034,location="opposite",relocations={"qiao":"opposite"},
                   follow_through={"until":1040,"checked":{}},departed_at=1020)
    note=write(w)
    game._store(w,game.get_transcript_entries(),0)
    result=game.process_turn(POST)
    w=game.world_state
    route=w.state["note_routes"][note]
    assert route["carrier"]=="qiao" and route["recipient"]=="yu" and route["at"]==1034 and route["place"]=="opposite"
    assert "碰到小余" in result["narration"] and model.plans==0
    assert w._holder(note)=="qiao" and w.state["items"][note]["written"]==CONTENT
    assert all(CONTENT not in m["text"] for who in ("qiao","yu","tong") for m in w.state["memories"][who])
    again=game.process_turn(POST)
    assert "收过这一张" in again["narration"] and len(game.world_state.state["items"][note]["transfers"])==1
    game.process_turn(game.world_state.player_view()["appointment"]["action"])
    w=game.world_state
    assert "还在我这儿" in w.state["ending"]["text"] and w._holder(note)=="qiao"
    assert w.state["items"][note]["written"]==CONTENT and "delivered_at" not in w.state["note_routes"][note]


def test_guard_actually_meets_the_recipient_even_when_the_player_waits_elsewhere():
    w=new_world("emberlight_demo_v1")
    w.state.update(clock=1135,location="tavern")
    item=write(w)
    p=note_relay.request(w.dm_view(),FESTIVAL)
    assert w.apply(p,FESTIVAL)["outcome"]=="success" and w._holder(item)=="old_guard_tomas"
    assert not w.knows("player",w.state["note_routes"][item]["delivery_fact"])
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    beats,_=w._advance(1191,allow_interrupt=False)
    route=w.state["note_routes"][item]
    assert route["delivered_at"]==1140 and route["delivered_where"]=="village_square" and w._holder(item)=="village_head"
    assert w.knows("village_head",route["delivery_fact"]) and w.knows("old_guard_tomas",route["delivery_fact"])
    assert not w.knows("player",route["delivery_fact"])
    assert not any(f["text"]==CONTENT for f in w.state["facts"].values())
    assert "便条" not in "".join(beats) and w.state["receipts"][item]["at"]==1135
    assert "还没听到" in "".join(note_relay.closing(w))
    received=[m for m in w.state["memories"]["village_head"] if m.get("note")==item]
    assert len(received)==1 and received[0]["text"]==CONTENT and "托马斯" in received[0]["speaker"]
    assert not any(CONTENT in m["text"] for m in w.state["memories"]["old_guard_tomas"])
    assert len(w.state["items"][item]["transfers"])==2
    assert w.state["items"][item]["transfers"][-1]["place"]=="village_square"
    act(w,"move",destination="village_square")
    recalled=w.apply({"action":"recall_note","target":"village_head"},"先前托人捎的字条上写了什么？")
    assert CONTENT in "".join(recalled["beats"]) and len(w.state["items"][item]["transfers"])==2


def test_local_delivery_is_observable_and_does_not_publish_the_contents():
    w=new_world("tidepost")
    w.state.update(location="pier",relocations={"yu":"pier"})
    item=write(w)
    p=note_relay.request(w.dm_view(),POST)
    result=w.apply(p,POST)
    route=w.state["note_routes"][item]
    assert "递给小余" in "".join(result["beats"]) and w._holder(item)=="yu"
    assert route["delivered_at"]==route["at"] and w.knows("player",route["delivery_fact"])
    assert CONTENT not in "".join(result["beats"]) and "亲眼见小余" in "".join(note_relay.closing(w))
    assert not any(CONTENT in m["text"] for m in w.state["memories"]["qiao"])
    assert [t["to"] for t in w.state["items"][item]["transfers"]]==["qiao","yu"]
    restored=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    note_relay.encounter(restored,[])
    assert w.to_dict()==restored.to_dict()


def test_shared_region_without_a_shared_scene_is_not_a_meeting():
    w=new_world("tidepost")
    # A walled-off room at the same pier is a distinct scene.
    w.seed["landmarks"]["booth"]={"name":"封闭值班室","region":"pier","separate":True}
    w.seed["npcs"]["yu"]["station"]="booth"
    w.state.update(location="pier",relocations={"yu":"pier"})
    item=write(w)
    p=note_relay.request(w.dm_view(),POST)
    assert w.apply(p,POST)["outcome"]=="success" and w._holder(item)=="qiao"
    w.state.setdefault("site_visits",{})["qiao"]={"region":"pier","site":"booth","until":w.clock+1}
    beats=[]
    w._advance(6,beats)
    route=w.state["note_routes"][item]
    assert route["delivered_at"]<w.clock and w._holder(item)=="yu"
    assert route["delivered_site"]=="booth" and w.state["items"][item]["transfers"][-1]["site"]=="booth"
    assert "递给小余" not in "".join(beats) and not w.knows("player",route["delivery_fact"])


def test_old_mandate_does_not_follow_a_sheet_back_into_the_carriers_pocket():
    w=new_world("tidepost")
    w.state.update(location="pier")
    item=write(w)
    assert w.apply(note_relay.request(w.dm_view(),POST),POST)["outcome"]=="success"
    w._give(item,"player")
    assert "又在你手里" in "".join(note_relay.closing(w))
    w._give(item,"qiao")
    w.state["relocations"]={"yu":"pier"}
    note_relay.encounter(w,[])
    assert w._holder(item)=="qiao" and not w.state["memories"]["yu"]


@pytest.mark.parametrize("variant",["absent","declines","ambiguous","wrong-recipient","old-save"])
def test_unsatisfied_request_leaves_the_original_sheet_in_place(variant):
    w=new_world("tidepost")
    w.state["location"]="pier"
    item=write(w)
    if variant=="old-save":
        saved=w.to_dict()
        saved["items"][item]["holder"]="qiao"
        restored=type(w).from_dict(saved,w.seed,w.pc)
        note_relay.encounter(restored,[])
        assert restored._holder(item)=="qiao" and "note_routes" not in restored.state
        return
    if variant=="absent":
        w.state["relocations"]={"qiao":"opposite"}
    elif variant=="declines":
        w.seed["npcs"]["qiao"].pop("carries_notes_to")
    elif variant=="ambiguous":
        w.state["items"]["second"]={**w.state["items"][item],"written":"另一句话。"}
    text=POST.replace("小余","一个没具名的人") if variant=="wrong-recipient" else POST
    plan=note_relay.request(w.dm_view(),text)
    assert w.apply(plan,text)["outcome"]=="blocked"
    assert w._holder(item)=="player" and not w.state.get("note_routes") and not w.state["memories"]["yu"]
