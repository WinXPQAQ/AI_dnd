from copy import deepcopy

import pytest

from test_scenario_framework import new_world
from test_witness_dialogue import open_story


HAIL = "举起双手迎着车灯，请车上的人停一下。我想听听这车货是谁托他们运的。"
SOURCE = "问赶车人，这块带錾纹的金属是谁交给你的？我想给你留一张我取走它的收条。"


def at_cart(world):
    world.state.update(clock=1165,location="forest_edge")
    world._give("sunsteel_ingot","cart")
    world.learn("cart_mark","player","看过铁轮留下的车辙")


def test_real_stop_then_ask_the_driver_never_takes_cargo(tmp_path):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    world=game.world_state
    at_cart(world)
    game._store(world,game.get_transcript_entries(),0)
    model.proposal={"action":"intercept","technique":"illusion","destination":"forest_edge"}
    result=game.process_turn(HAIL)
    world=game.world_state
    assert "罗谢货栈雇我" in result["narration"] and "取出" not in result["narration"]
    assert model.plans==0 and world._holder("sunsteel_ingot")=="cart"
    assert world.state["facts"]["carter_claim"]["truth"]=="自述，待核实"
    assert world.knows("player","carter_claim") and not world.knows("player","cart_cargo")
    assert world.state.get("site")=="ferry" and "ferry_carter" in world.present
    assert not world.knows("player","caught") and not world.flags.get("harlan_caught")
    result=game.process_turn(SOURCE)
    assert "谁放进箱里的，我没见过" in result["narration"] and "留条" in result["narration"]
    assert game.world_state._holder("sunsteel_ingot")=="cart" and game.world_state._holder("paper")=="player"


@pytest.mark.parametrize("proposed",[
    {"action":"intercept","technique":"illusion"},
    {"action":"story_rule","rule":"recover_examined_steel"},
    {"action":"improvise","effect":{"op":"take","item":"sunsteel_ingot"}},
])
def test_referee_proposal_cannot_turn_a_stop_or_a_look_into_seizure(proposed):
    world=new_world("emberlight_demo_v1")
    at_cart(world)
    before=deepcopy(world.state["items"]["sunsteel_ingot"])
    for words in (HAIL,"我拦住货车，绝不把车上的钢锭取走。","我拦住货车，掀开货布检查箱里的货。"):
        world.apply(proposed,words)
        assert world.state["items"]["sunsteel_ingot"]==before and not world.flags.get("harlan_caught")
        assert not world.knows("player","caught")
    assert world.knows("player","cart_cargo")
    take="我以幻术拦停货车，趁它停稳把箱中的日耀钢取回。"
    world.apply({"action":"intercept","technique":"illusion"},take)
    assert world._holder("sunsteel_ingot")=="player"
    result=world.apply({"action":"intercept","technique":"illusion"},SOURCE)
    assert "没见过" in "".join(result["beats"]) and "ferry_carter" in world.present


def test_driver_must_have_arrived_and_hypotheses_do_not_summon_one():
    world=new_world("emberlight_demo_v1")
    world.state.update(clock=1155,location="forest_edge")
    wrong={"action":"intercept","technique":"stealth","destination":"forge"}
    result=world.apply(wrong,HAIL)
    assert result["outcome"]=="missed" and world.location=="forest_edge"
    assert not world.state.get("site") and not world.knows("player","carter_claim")
    at_cart(world)
    result=world.apply(wrong,"假如我拦住货车把日耀钢取走，会怎么样？")
    assert result["outcome"]=="quiet" and not world.state.get("site") and world._holder("sunsteel_ingot")=="cart"


def test_looking_at_the_outside_does_not_uncover_the_cart():
    world=new_world("emberlight_demo_v1")
    at_cart(world)
    words="举起双手迎着车灯，请车上的人停一下。我只看看车上装的什么，不取任何东西。"
    plan={"action":"intercept","technique":"stealth"}
    view=world.apply(plan,words)
    assert "隔着布看不清" in "".join(view["beats"])
    assert world._holder("sunsteel_ingot")=="cart" and not world.knows("player","cart_cargo")
    world.apply(plan,"我拦住货车，掀开篷布看看货箱。")
    result=world.apply(plan,words)
    assert "盐袋" in "".join(result["beats"]) and world.knows("player","cart_cargo")


def test_asking_for_a_ride_is_addressed_to_the_operator_and_leaves_the_load_alone():
    import vehicle_encounter
    w=new_world("emberlight_demo_v1")
    at_cart(w)
    words="我踏上渡船，问赶车人能不能搭个顺风船，我愿意帮他固定篷布和卸货。"
    proposal=vehicle_encounter.intent(w.dm_view(),words)
    assert proposal["mode"]=="ride"
    assert "渡钱" in "".join(w.apply(proposal,words)["beats"])
    assert w._holder("sunsteel_ingot")=="cart" and not w.knows("player","carter_claim")
    assert vehicle_encounter.intent(w.dm_view(),"请奈娅和我沿车辙追到车停下的位置，我想找到日耀钢。") is None
    post=new_world("tidepost")
    post.state["location"]="shed"
    # At the named vehicle, a question can also address its operator directly.
    words="阿佟，我扶着车把，可以搭个顺风车吗？"
    proposal=vehicle_encounter.intent(post.dm_view(),words)
    assert "坐板" in "".join(post.apply(proposal,words)["beats"]) and post._holder("meds")=="shed"


def test_stopping_uncovering_and_taking_are_three_ordered_steps(tmp_path):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    world=game.world_state
    at_cart(world)
    game._store(world,game.get_transcript_entries(),0)
    words="举起双手迎着车灯，我拦住运货的车，掀开篷布，取走箱子里有三道錾纹的钢，抱在怀里。"
    result=game.process_turn(words)
    world=game.world_state
    assert model.plans==0 and world._holder("sunsteel_ingot")=="player"
    assert [r["intent"].get("rule",r["intent"]["action"]) for r in world.state["turn_log"]]==[
        "vehicle_stop","examine_cart_crate","recover_examined_steel"]
    assert world.knows("player","cart_cargo") and "把钢锭提到怀里" in result["narration"]
    assert not world.knows("player","confirmed:steel_marks/mira_blacksmith")


def test_stopping_a_different_vehicle_cannot_commit_the_cargo_to_the_courier():
    world=new_world("tidepost")
    world.state.update(clock=980,location="shed")
    original=deepcopy(world.state["items"]["mail"])
    plan={"action":"story_rule","rule":"land","item":"mail"}
    result=world.apply(plan,"我叫停阿佟的推车，只看一眼邮袋。")
    assert "握住车把" in "".join(result["beats"])
    assert world.state["items"]["mail"]==original and world.positions()["tong"]=="shed"
    assert not world.state.get("pending_arrivals") and not world.flags.get("cart")
