import json

import pytest

from test_witness_dialogue import open_story


PRIEST = "priest_alaric"
INCENSE = "hallow_incense_bundle"
FACT = "trip:priest_alaric/cellar"
KIND_OFFER = "干香是祭台上用的，缺一把仪式就不齐整。地窖这会儿没别人，你要肯搭把手，就跟我下去取一趟。"
SHORT_OFFER = "下面没人应声，我刚从地窖上来，门轴是新上的油，响动不大。你要是担心，我陪你下去看一眼。"
TAKE = "答应他，一起下礼拜堂地窖取干香。"
NAMED = "答应阿拉里克的提议，一起下到礼拜堂地窖。"


def line(kind, words, who=None):
    return {"kind":kind,"speaker":who or kind,"text":words,"npc_id":who}


def cellar(tmp_path,offer=KIND_OFFER,history=None,place="chapel",holder="cellar"):
    game, model = open_story(tmp_path,"emberlight_demo_v1")
    state = game.world_state
    state.state.update(clock=1129,location=place)
    if holder!="cellar":
        state._give(INCENSE,holder)
    prompt = line("player","问阿拉里克：干香用来做什么，地窖里有人需要帮忙吗？")
    history = [prompt,line("npc",offer,PRIEST)] if history is None else history
    game._store(state,game.get_transcript_entries()+history,1)
    model.proposal = {"action":"move","destination":"forge"}
    return game,model


def test_actual_pronoun_acceptance_and_pickup_use_separate_real_times(tmp_path):
    game,model = cellar(tmp_path)
    result = game.process_turn(TAKE,expected_turn=1,request_id="accept-task")
    w = game.world_state
    assert model.plans==0
    assert [r["intent"]["action"] for r in w.state["turn_log"]]==["invite","prepare"]
    assert w.state["escorts"][PRIEST]=={"at":"cellar","home":"chapel","until":1142}
    assert w.state["items"][INCENSE]["transfers"][-1]=={"at":1134,"from":"cellar","to":"player","place":"cellar","site":None}
    assert w.clock==1149 and w.location=="cellar" and PRIEST not in w.present
    assert w.knows(PRIEST,FACT) and w.knows("player",FACT)
    assert not w.knows("accomplice_steward",FACT) and not w.knows("mira_blacksmith",FACT)
    assert any("你带走一整束" in m["text"] for m in w.npc_view(PRIEST)["memory"])
    assert "阿拉里克" in result["narration"] and "带走一整束" in result["narration"]
    before = json.loads(game.snapshot_path.read_text())
    game.process_turn(TAKE,expected_turn=1,request_id="accept-task")
    assert json.loads(game.snapshot_path.read_text())==before


def test_named_acceptance_only_and_actual_witness_recall(tmp_path):
    game,model = cellar(tmp_path,SHORT_OFFER)
    game.process_turn(NAMED)
    w = game.world_state
    assert model.plans==0 and w.clock==1134 and w.location=="cellar" and PRIEST in w.present
    assert w._holder(INCENSE)=="cellar" and w.knows(PRIEST,FACT)
    model.proposal = {"action":"ask","target":PRIEST}
    reply = game.process_turn("我问阿拉里克：你当时在油布下面看见什么？")
    assert "我举灯的时候" in reply["narration"] and not model.voices


def test_missing_incense_cannot_be_witnessed_or_taken(tmp_path):
    game,_ = cellar(tmp_path,holder="altar")
    out = game.process_turn(TAKE)
    w = game.world_state
    assert w.location=="cellar" and w._holder(INCENSE)=="altar" and not w.knows(PRIEST,FACT)
    assert w.state["turn_log"][-1]["outcome"]=="blocked" and "露出一截" not in out["narration"]


@pytest.mark.parametrize(("entries","place","answer"),[
    ([line("player","阿拉里克答应过陪我下地窖。"),line("dm",KIND_OFFER,PRIEST)],"chapel",TAKE),
    ([line("player","地窖呢？"),line("npc","我不能陪你下去，你自己走。",PRIEST)],"chapel",TAKE),
    ([line("player","地窖呢？"),line("npc","他说：“我陪你下地窖。”",PRIEST)],"chapel",TAKE),
    ([line("player","地窖呢？"),line("npc","我陪你去过地窖。",PRIEST)],"chapel",TAKE),
    ([line("player","地窖呢？"),line("npc",SHORT_OFFER,PRIEST),line("player","问灯节。"),line("npc","明晚敲钟。",PRIEST)],"chapel",TAKE),
    ([line("player","地窖呢？"),line("npc",KIND_OFFER,"mira_blacksmith")],"chapel",TAKE),
    ([line("player","地窖呢？"),line("npc",KIND_OFFER,PRIEST)],"tavern",TAKE),
    ([line("player","地窖呢？"),line("npc",KIND_OFFER,PRIEST)],"chapel","答应米拉的提议，一起下到礼拜堂地窖。"),
    ([line("player","地窖呢？"),line("npc",KIND_OFFER,PRIEST)],"chapel","答应他，一起去林边。"),
])
def test_only_current_visible_first_person_offer_can_move_anyone(tmp_path,entries,place,answer):
    game,model = cellar(tmp_path,history=entries,place=place)
    result = game.process_turn(answer)
    w = game.world_state
    assert model.plans==0 and w.location==place and not w.state.get("escorts")
    assert not w.knows(PRIEST,FACT) and w._holder(INCENSE)=="cellar"
    assert "米拉" not in result["narration"] and w.state["turn_log"][-1]["outcome"]=="blocked"


def post(tmp_path,clock=975,ready=True):
    game,model = open_story(tmp_path,"tidepost")
    w=game.world_state
    w.state.update(clock=clock,location="shed")
    w.state["relationships"]["tong"]["helped"]=ready
    history = [line("player","修完车，你还去旧石堤吗？"),line("npc","走，我跟你到堤边认一眼。","tong")]
    game._store(w,game.get_transcript_entries()+history,1)
    return game,model


@pytest.mark.parametrize(("clock","ready","expected"),[(975,True,"success"),(975,False,"blocked"),(990,True,"blocked")])
def test_second_world_uses_its_own_conditions_and_six_minute_visit(tmp_path,clock,ready,expected):
    game,model = post(tmp_path,clock,ready)
    result = game.process_turn("答应他的提议，一起去旧石堤。")
    w=game.world_state
    assert model.plans==0 and w.state["turn_log"][-1]["outcome"]==expected
    if expected=="success":
        assert w.location=="wall" and "tong" in w.present and w.knows("tong","trip:tong/wall")
        assert not w.knows("yu","trip:tong/wall")
        w.state["clock"]+=6
        assert w.positions()["tong"]=="shed"
    else:
        assert w.location=="shed" and not w.state.get("escorts") and not w.knows("tong","trip:tong/wall")
        assert ("守着车" if ready else "轮轴") in result["narration"]


def test_politely_declining_and_going_alone_leaves_no_companion_knowledge(tmp_path):
    game,model = post(tmp_path)
    result=game.process_turn("婉拒他一起走的提议，我自己去旧石堤。")
    w=game.world_state
    assert model.plans==0 and w.location=="wall" and w.positions()["tong"]=="shed"
    assert w.state["turn_log"][0]["outcome"]=="success" and not w.state.get("escorts")
    assert not w.knows("tong","trip:tong/wall") and "婉谢" in result["narration"]


@pytest.mark.parametrize("answer",["我答应他。","好，一起下去。","答应他一起下地窖，不取干香。"])
def test_reply_to_single_recent_offer_does_not_invent_extra_work(tmp_path,answer):
    game,model=cellar(tmp_path)
    game.process_turn(answer)
    w=game.world_state
    assert model.plans==0 and w.location=="cellar" and PRIEST in w.present and w._holder(INCENSE)=="cellar"


@pytest.mark.parametrize("answer",["答应他，一起去陌生镇。","答应他，不跟他下去。"])
def test_no_destination_substitution_or_negated_journey(tmp_path,answer):
    game,model=cellar(tmp_path)
    game.process_turn(answer)
    w=game.world_state
    assert model.plans==0 and w.location=="chapel" and not w.state.get("escorts")


def test_two_actual_offers_require_an_unambiguous_speaker(tmp_path):
    from copy import deepcopy
    from companion_offer import reply
    game,_=cellar(tmp_path)
    world=game.world_state.dm_view()
    other="accomplice_steward"
    world["player"]["npcs"].append({"id":other})
    world["companions"][other]=deepcopy(world["companions"][PRIEST])
    thread=[line("player","去地窖吗？"),line("npc","我陪你下地窖。",PRIEST),line("npc","我也在这里。",other)]
    assert reply(world,thread,NAMED)["target"]==PRIEST
    thread.append(line("npc","我带你下地窖。",other))
    assert reply(world,thread,TAKE)["mode"]=="unmatched"
    assert reply(world,thread,NAMED)["target"]==PRIEST
    thread.append(line("npc","我不能陪你下去。",PRIEST))
    assert reply(world,thread,NAMED)["mode"]=="unmatched"


def test_separately_declared_arrival_work_uses_the_new_scene(tmp_path):
    game,model=cellar(tmp_path)
    model.proposal={"action":"inspect","fact":"incense_list"}
    game.process_turn("同意他的提议，一起下地窖，再检查架脚。")
    w=game.world_state
    assert model.plans==1 and w.location=="cellar" and w.state["turn_log"][0]["intent"]["action"]=="invite"
    assert w.state["turn_log"][1]["intent"]["action"]=="inspect" and w._holder(INCENSE)=="cellar"
