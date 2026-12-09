import pytest

from intent import declared_destination, enforce_scope
from test_witness_dialogue import open_story


EMBER = "emberlight_demo_v1"
WITNESS = "问托马斯老卫兵，有没有看到人携带沉重的包袱去黑松林？"
POST = "我私下问阿佟，有没有看到小余把包裹带去末班栈桥？"


def scene(path,story,place):
    game,model = open_story(path,story)
    world = game.world_state
    world.state["location"] = place
    if story==EMBER:
        world.state["clock"] = 1104
    game._store(world,game.get_transcript_entries(),0)
    model.proposal = {"action":"move","destination":"forest_edge" if story==EMBER else "pier"}
    return game,model


@pytest.mark.parametrize(("story","at","text","target"),[
    (EMBER,"tavern",WITNESS,"old_guard_tomas"),
    ("tidepost","shed",POST,"tong"),
    ("tidepost","shed","阿佟，你看到小余带着包裹去潮尺邮所了吗？","tong"),
])
def test_recounting_anothers_motion_only_questions_the_addressee(tmp_path,story,at,text,target):
    game,model=scene(tmp_path,story,at)
    before=game.world_state
    stray={"action":"move","target":"yu","destination":"pier","fact":"confession"}
    assert declared_destination(text,before.dm_view()["locations"]) is None
    plan=enforce_scope(stray,before.dm_view(),text)
    assert plan["action"]=="ask" and plan["target"]==target and "destination" not in plan and "fact" not in plan
    result=game.process_turn(text)
    world=game.world_state
    assert world.location==at and not model.plans and not model.voices
    assert [(e["npc_id"],e["text"]) for e in result["npc_lines"]]==[(target,"我说不准，不能给你作证。")]
    assert {k:v["sources"] for k,v in before.state["facts"].items()}=={k:v["sources"] for k,v in world.state["facts"].items()}
    assert world.state["items"]==before.state["items"] and world.clock-before.clock<=5
    asked=[m for m in world.state["memories"][target] if m.get("听到方式")=="当面被问到"]
    assert asked[-1]["text"]==plan["utterance"]


def test_named_witness_absent_means_question_is_unheard(tmp_path):
    game,model=scene(tmp_path,EMBER,"village_square")
    result=game.process_turn(WITNESS)
    w=game.world_state
    assert not model.plans and not model.voices and w.location=="village_square"
    assert "话没有传到" in result["narration"] and not result["npc_lines"]
    assert not any(m.get("听到方式")=="当面被问到" for m in w.state["memories"]["old_guard_tomas"])


@pytest.mark.parametrize("words",[
    "我先去余烬酒馆，再问托马斯老卫兵，有没有看到人携带沉重的包袱去黑松林？",
    "我先去余烬酒馆问托马斯老卫兵，有没有看到人携带沉重的包袱去黑松林？",
])
def test_only_the_players_explicit_approach_moves_them(tmp_path,words):
    game,model=scene(tmp_path,EMBER,"village_square")
    result=game.process_turn(words)
    w=game.world_state
    assert not model.plans and w.location=="tavern" and result["npc_lines"][0]["npc_id"]=="old_guard_tomas"
    assert w.clock-1104==7 and not w.state["visits"].get("forest_edge")


def test_player_can_choose_to_go_after_the_witness_answers(tmp_path):
    game,model=scene(tmp_path,EMBER,"tavern")
    answer=game.process_turn(WITNESS+"听完，我自己去黑松林。")
    w=game.world_state
    assert not model.plans and w.location=="forest_edge" and answer["npc_lines"][0]["npc_id"]=="old_guard_tomas"
    assert [r["intent"]["action"] for r in w.state["turn_log"]]==["ask","move"]


def test_a_known_route_answer_uses_its_witness_and_current_conditions(tmp_path):
    game,model=scene(tmp_path,"tidepost","shed")
    result=game.process_turn("我问阿佟，步行去旧石堤要走多久？")
    w=game.world_state
    assert not model.plans and not model.voices and w.location=="shed"
    assert w.knows("player","foot_time") and "六分钟" in result["narration"] and "没掐过表" in result["narration"]


def test_a_cart_driver_can_answer_which_road_his_cart_can_take(tmp_path):
    game,_=scene(tmp_path,"tidepost","shed")
    game.process_turn("帮阿佟修推车，扶稳车架，和他一起把轮销打回去。")
    result=game.process_turn("问阿佟，哪条路能让手推车过堤？")
    assert game.world_state.knows("player","path") and game.world_state.location=="shed"
    assert "石脊" in result["narration"]


def test_unknown_route_has_no_invented_directions(tmp_path):
    game,model=scene(tmp_path,EMBER,"tavern")
    result=game.process_turn("我问托马斯老卫兵，去黑松林怎么走？")
    assert game.world_state.location=="tavern" and not model.voices and not model.plans
    assert "不敢给你乱指" in result["npc_lines"][0]["text"]


def test_prior_real_patrol_can_answer_with_evidence(tmp_path):
    game,model=scene(tmp_path,EMBER,"tavern")
    w=game.world_state
    w.state["facts"]["guard_report"]["sources"]["old_guard_tomas"]={"source":"自己去林口查验", "at":w.clock-1}
    game._store(w,game.get_transcript_entries(),0)
    result=game.process_turn(WITNESS)
    w=game.world_state
    assert not model.plans and w.location=="tavern" and not model.voices
    assert "抄的罗谢货签" in result["narration"] and w.knows("player","guard_report")
    assert not w.knows("player","confession")
