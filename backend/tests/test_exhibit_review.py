import json

import pytest

import exhibit_review
from test_scenario_framework import new_world
from test_witness_dialogue import open_story


def place_steel(game, location, minute):
    world = game.world_state
    world.state.update(location=location,clock=minute)
    world._give("sunsteel_ingot","player")
    game._store(world,game.get_transcript_entries(),0)


def test_walk_through_the_square_then_pass_the_steel_for_review(tmp_path):
    game,model = open_story(tmp_path,"emberlight_demo_v1")
    place_steel(game,"cellar",1138)
    words = "从地窖上楼穿过广场去米拉铁匠铺，把钢锭给米拉，看三道短纹是不是她的。"
    result = game.process_turn(words)
    world = game.world_state
    assert model.plans==0
    assert [r["intent"].get("destination") for r in world.state["turn_log"][:2]]==["village_square","forge"]
    assert "我打的" in result["narration"] and "递回你手里" in result["narration"]
    assert world.state["attestations"]["steel_marks"]["mira_blacksmith"]["place"]=="forge"
    assert world._holder("sunsteel_ingot")=="player" and world.flags["wick"]=="none"
    assert not world.knows("merchant_harlan","confirmed:steel_marks/mira_blacksmith")


def test_interrupted_trip_does_not_inspect_the_item_remotely(tmp_path):
    game,model = open_story(tmp_path,"emberlight_demo_v1")
    place_steel(game,"village_square",1138)
    words = "去米拉铁匠铺，把钢锭给米拉，看三道短纹是不是她的。"
    result=game.process_turn(words)
    world = game.world_state
    assert len(world.state["turn_log"])==1 and world.state["turn_log"][0]["interrupted"]
    assert "还没开始" in result["narration"] and world.location=="village_square"
    assert not world.knows("player","confirmed:steel_marks/mira_blacksmith")


@pytest.mark.parametrize(("words","mode"),[
    ("米拉，请你验一下这块钢。我把银亮金属交到米拉手里。","pass"),
    ("请米拉验一下这块钢。","show"),
    ("把银亮金属递给米拉，请她验完就留下。","leave"),
    ("把钢锭递给米拉，请她验一下，验完还我。","pass"),
])
def test_a_witness_can_inspect_without_turning_a_loan_into_a_gift(tmp_path,words,mode):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    place_steel(game,"forge",1159)
    before=len(game.world_state.state["items"]["sunsteel_ingot"]["transfers"])
    game.process_turn(words)
    world=game.world_state
    assert model.plans==0 and world.state["turn_log"][0]["intent"]["inspection"]==mode
    assert world.knows("player","confirmed:steel_marks/mira_blacksmith") and world.flags["wick"]=="none"
    moves=world.state["items"]["sunsteel_ingot"]["transfers"][before:]
    assert [m["to"] for m in moves]=={"show":[],"pass":["mira_blacksmith","player"],"leave":["mira_blacksmith"]}[mode]
    assert world.state["attestations"]["steel_marks"]["mira_blacksmith"]["at"]==1159
    assert json.loads(game.snapshot_path.read_text())["world"]["items"]==world.state["items"]


def test_private_inspection_does_not_involve_the_expert(tmp_path):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    place_steel(game,"forge",1159)
    result=game.process_turn("我把手里的银亮金属转过一个角度，自己检查三道錾纹，暂不交给米拉。")
    assert model.plans==0 and "第二道" in result["narration"] and "锁眼" not in result["narration"]
    assert game.world_state._holder("sunsteel_ingot")=="player" and not game.world_state.state.get("attestations")


def test_a_parcel_can_be_examined_but_not_dispatched_by_inspection():
    world=new_world("tidepost")
    world._give("meds","player")
    words="我把药筐递给小余，请她验一下诊所的章。"
    plan=exhibit_review.request(world.dm_view(),words)
    result=world.apply(plan,words)
    assert result["outcome"]=="success" and "只认收件人" in "".join(result["beats"])
    assert world._holder("meds")=="player" and not world.state.get("pending_arrivals")
    assert world.knows("yu","seen:clinic_tag") and not world.knows("tong","seen:clinic_tag")
    world.state["location"]="shed"
    assert world.apply(plan,words)["outcome"]=="blocked"
    world.state["location"]="office"
    world._give("meds","shed")
    assert world.apply(plan,words)["outcome"]=="blocked" and world._holder("meds")=="shed"


def test_refusal_negation_and_wrong_reviewer_have_no_material_effects():
    world=new_world("tidepost")
    world._give("meds","player")
    world.state["location"]="pier"
    words="把药筐递给乔姐，请她验一下诊所的章。"
    plan=exhibit_review.request(world.dm_view(),words)
    assert world.apply(plan,words)["outcome"]=="blocked"
    assert world._holder("meds")=="player" and not world.state.get("attestations")
    assert not exhibit_review.request(world.dm_view(),"如果"+words)
    assert not exhibit_review.request(world.dm_view(),"我没有把药筐交给小余，请乔姐验一下。")
    assert not exhibit_review.request(world.dm_view(),"我没有把药筐交给小余，请她验一下。")
    assert not exhibit_review.request(world.dm_view(),"我把药筐递给乔姐，请小余验一下。")
    assert world.apply({**plan,"target":"yu"},words)["outcome"]=="blocked"


def test_review_uses_the_scenario_names_and_experts():
    world=new_world("tidepost")
    expert=world.seed["npcs"]["yu"]
    expert.update(name="闻笙",aliases=[])
    world.state["items"]["meds"].update(name="陶俑",aliases=[])
    world._give("meds","player")
    world.seed["exhibits"]={"glaze":{
        "item":"meds","mentions":["陶俑","釉色"],"label":"陶俑底足的青釉",
        "visible":[{"holder":["meds","player"]}],"finding":"底足有一圈青釉。",
        "witnesses":{"yu":{"yes":"闻笙用拇指抹过底足。“这圈釉是青的。”"}}}}
    words="我把陶俑递给闻笙，请她验一下釉色。"
    plan=exhibit_review.request(world.dm_view(),words)
    assert plan=={"action":"witness","target":"yu","exhibit":"glaze","inspection":"pass"}
    assert "青的" in "".join(world.apply(plan,words)["beats"])
    assert world._holder("meds")=="player" and world.knows("yu","seen:glaze")
