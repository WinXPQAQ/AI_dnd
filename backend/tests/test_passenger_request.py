from copy import deepcopy
import json
import shutil

import pytest

from agents.dm_agent import DMAgent
from game_engine import GameEngine
from intent import passenger_and_testimony, passenger_intent
from test_engine_turns import ScriptedModel
from test_scenario_framework import STORIES, new_world
from test_witness_dialogue import open_story


ASK = "乔姐，我能跟船护送药筐吗？要是你不方便载人，我就在岸上替你解缆，看你带药出发。"
BOARD = "回东栈桥赶上末船收缆，帮乔姐收踏板，跟船到对岸亲自把药筐交给诊所。"


@pytest.mark.parametrize("has_other_agreement",[False,True])
def test_crew_gives_passenger_terms_without_choosing_either_alternative(tmp_path,has_other_agreement):
    game,model = open_story(tmp_path,"tidepost")
    w = game.world_state
    w.state.update(location="pier",clock=1013)
    w._give("meds","boat")
    if has_other_agreement:
        w.state["agreements"] = {"call_load":{"status":"accepted","at":1000}}
    prior_deals = deepcopy(w.state.get("agreements",{}))
    game._store(w,game.get_transcript_entries(),0)
    result = game.process_turn(ASK)
    w = game.world_state
    assert model.plans==0 and "药筐在舱里" in result["narration"] and "踏板上来" in result["narration"]
    assert w.location=="pier" and w.clock==1014 and not w.state.get("site") and not w.flags.get("rode_boat")
    assert w._holder("meds")=="boat" and w.state.get("agreements",{})==prior_deals
    assert "药筐在舱里" in w.state["memories"]["qiao"][-1]["text"]
    game.process_turn("我上船。")
    assert game.world_state.state["site"]=="deck" and game.world_state.location=="pier"
    result = game.process_turn("乔姐，我可以随船吗？")
    assert "已经站稳" in result["narration"]


def test_an_instruction_to_go_with_the_boat_boards_without_departing_early(tmp_path):
    game,model = open_story(tmp_path,"tidepost")
    w = game.world_state
    w.state.update(location="office",clock=1010)
    w._give("meds","boat")
    game._store(w,game.get_transcript_entries(),0)
    result = game.process_turn(BOARD)
    w = game.world_state
    assert model.plans==0 and w.location=="pier" and w.state.get("site")=="deck"
    assert "踏板先留着" in result["narration"] and "谈妥" not in result["narration"]
    assert w.clock<1020 and not w.state.get("departed_at") and w._holder("meds")=="boat"


def test_crews_answer_only_in_reach_and_a_departed_boat_cannot_take_a_passenger():
    w = new_world("tidepost")
    w.state.update(location="pier",clock=1013)
    w.state["relocations"] = {"qiao":"opposite"}
    plan = passenger_intent(w.dm_view(),ASK)
    ruling = w.apply(plan,ASK)
    assert ruling["outcome"]=="blocked" and not w.state["memories"]["qiao"] and not w.state.get("site")
    w.state.update(location="opposite",clock=1028,departed_at=1020,follow_through={"until":1040,"checked":{}})
    plan = passenger_intent(w.dm_view(),ASK)
    ruling = w.apply(plan,ASK)
    assert ruling["outcome"]=="blocked" and "已经离岸" in "".join(ruling["beats"])
    assert w.location=="opposite" and not w.state["memories"]["qiao"] and not w.state.get("site")


def test_permission_works_with_a_renamed_operator_and_keeps_large_cargo_on_shore():
    w = new_world("tidepost")
    w.seed["npcs"]["qiao"]["name"]="余舟"
    w.state.update(location="pier")
    w._give("mail","player")
    words = "余舟，能捎我过岸吗？如果不行，我就留岸。"
    plan = passenger_intent(w.dm_view(),words)
    assert plan=={"action":"story_rule","rule":"ask_deck"}
    assert w.apply(plan,words)["outcome"]=="success"
    assert w.apply(passenger_intent(w.dm_view(),"我上船。"),"我上船。")["outcome"]=="blocked"
    assert w._holder("mail")=="player" and not w.state.get("site")
    assert passenger_intent(w.dm_view(),words.replace("余舟","小余")) is None
    assert passenger_intent(w.dm_view(),"如果小余说行，我就上船。") is None
    assert passenger_intent(w.dm_view(),"我上船，如果甲板有空的话。") is None


def test_a_service_can_quote_terms_without_treating_the_question_as_an_accepted_deal():
    w = new_world("tidepost")
    w.state.update(location="pier")
    # A second service policy gives its reserved deck space only to a passenger with an agreement.
    w.seed["agreements"]["deck_place"] = {"speaker":"qiao","terms":"先说定甲板位置。","rule":"board_deck"}
    w.seed["rules"]["ask_deck"]["views"] = [
        {"if":{"agreed":"deck_place"},"text":"船尾给你留了位置。"}]
    w.seed["rules"]["ask_deck"]["text"] = "甲板要先约好位置。"
    w.seed["rules"]["board_deck"]["requires"].append({"if":{"agreed":"deck_place"},"otherwise":"船尾没有留位。"})
    query = passenger_intent(w.dm_view(),ASK)
    assert w.apply(query,ASK)["beats"]==["甲板要先约好位置。"]
    board = passenger_intent(w.dm_view(),"我上船。")
    assert w.apply(board,"我上船。")["outcome"]=="blocked"
    w.state.setdefault("agreements",{})["deck_place"] = {"status":"accepted","at":w.clock}
    assert w.apply(query,ASK)["beats"]==["船尾给你留了位置。"] and not w.state.get("site")
    assert w.apply(board,"我上船。")["outcome"]=="success" and w.state.get("site")=="deck"


TWO_QUESTIONS = "我问乔姐刚才两声短哨是什么意思，和她商量能不能搭船去诊所亲自签收药筐。"


def test_one_visit_can_answer_both_a_known_topic_and_a_passage_request(tmp_path):
    game,model = open_story(tmp_path,"tidepost")
    w = game.world_state
    w.state.update(location="pier",clock=1001)
    w._give("meds","boat")
    game._store(w,game.get_transcript_entries(),0)
    result = game.process_turn(TWO_QUESTIONS)
    w = game.world_state
    assert model.plans==0 and "两声是让人收绳" in result["narration"] and "药筐在舱里" in result["narration"]
    assert [(r["intent"]["action"],r["outcome"]) for r in w.state["turn_log"]]==[("ask","success"),("story_rule","success")]
    assert w.clock==1004 and w.location=="pier" and not w.state.get("site") and w._holder("meds")=="boat"
    assert w.state["facts"]["signal_code"]["sources"]["player"]["source"]=="乔姐当面答复"
    assert not w.knows("player","arrival:boat/meds")
    game.process_turn("我上船。")
    assert game.world_state.state.get("site")=="deck"


def test_second_question_uses_the_operators_knowledge_and_actual_presence(tmp_path):
    # An independent topic, operator label and consultation phrasing, in the other order.
    for source in (STORIES/"tidepost").glob("*.json"):
        shutil.copy(source,tmp_path)
    seed_path=tmp_path/"story_seed.json"
    seed=json.loads(seed_path.read_text())
    seed["npcs"]["qiao"]["name"]="魏师傅"
    seed["questions"]["signal_code"].update(mentions=["船尾白旗"],testimony={"qiao":"白旗是提醒靠岸。"})
    seed_path.write_text(json.dumps(seed,ensure_ascii=False))
    model=ScriptedModel()
    game=GameEngine(str(tmp_path),llm=model)
    w=game.world_state
    w.state.update(location="pier",clock=1001)
    del w.state["facts"]["signal_code"]["sources"]["qiao"]
    game._store(w,game.get_transcript_entries(),0)
    words="我问魏师傅我可以跟你搭这趟船吗？再问她船尾白旗是什么意思。"
    assert DMAgent.explicit_intent(w.dm_view(),words)["action"]=="sequence"
    assert passenger_and_testimony(w.dm_view(),words.replace("再问她","再问阿佟")) is None
    ruling=game.process_turn(words)
    assert model.plans==0 and "甲板能站一个人" in ruling["narration"] and "这事我没见过" in ruling["narration"]
    assert "白旗是提醒靠岸" not in ruling["narration"] and not game.world_state.knows("player","signal_code")
    w=game.world_state
    w.state["relocations"]={"qiao":"office"}
    game._store(w,game.get_transcript_entries(),1)
    missing=game.process_turn(TWO_QUESTIONS.replace("乔姐","魏师傅").replace("两声短哨","船尾白旗"))
    assert "甲板能站一个人" not in missing["narration"] and "白旗是提醒靠岸" not in missing["narration"]


def test_a_first_answer_can_use_up_the_last_boarding_minute(tmp_path):
    game,model = open_story(tmp_path,"tidepost")
    w=game.world_state
    w.state.update(location="pier",clock=1018)
    game._store(w,game.get_transcript_entries(),0)
    result=game.process_turn(TWO_QUESTIONS)
    assert "两声是让人收绳" in result["narration"] and "甲板能站一个人" not in result["narration"]
    assert model.plans==0 and game.world_state.state["ending"] and not game.world_state.flags.get("rode_boat")
