import json
import shutil
from pathlib import Path

from agents import DMAgent
from game_engine import GameEngine
from narrator import Narrator
from test_actor_boundaries import SceneModel
from test_scenario_framework import new_world


def tidepost_at(place):
    world = new_world("tidepost")
    world.apply({"action": "move", "destination": place}, "我去" + world.seed["locations"][place]["name"] + "。")
    return world


def test_spoken_question_to_tong_recovers_from_room_inspection_proposal():
    world = tidepost_at("shed")
    model = SceneModel(reply='{"action":"inspect","destination":"pier"}')
    words = "阿佟你车怎么坏的？你觉得今天这船该拉药还是拉邮袋？"

    proposal = DMAgent(model, "gemma").propose(world.dm_view(), [], words)

    assert proposal == {"action": "talk", "target": "tong", "utterance": words}
    assert world.apply(proposal, words)["speakers"] == ["tong"]
    assert world.location == "shed"


def test_tentative_alternative_uses_only_visible_speaker_and_does_not_move():
    world = tidepost_at("shed")
    model = SceneModel(reply='{"action":"ask","target":"qiao","destination":"pier","fact":"packet"}')
    words = "我能不能想办法两样都带走，或者找别人借条小船？"
    holders = {item_id: item["holder"] for item_id, item in world.state["items"].items()}

    proposal = DMAgent(model, "gemma").propose(world.dm_view(), [], words)

    assert proposal == {"action": "talk", "target": "tong", "utterance": words}
    assert world.apply(proposal, words)["speakers"] == ["tong"]
    assert world.location == "shed"
    assert holders == {item_id: item["holder"] for item_id, item in world.state["items"].items()}


def test_opinion_is_not_eyewitness_testimony_and_mixed_action_is_not_consumed():
    world = tidepost_at("pier")
    model = SceneModel(reply='{"action":"ask","target":"qiao","fact":"clinic"}')
    dm = DMAgent(model, "gemma")
    opinion = "乔姐，那药筐和邮袋到底哪边更急？你要是都不给我透个底，我一个刚替班的怎么拍板啊？"
    proposal = dm.propose(world.dm_view(), [], opinion)

    assert proposal == {"action": "talk", "target": "qiao", "utterance": opinion}
    assert world.apply(proposal, opinion)["speakers"] == ["qiao"]
    assert not world.knows("player", "clinic")

    mixed = "乔姐，你看货多吗？我去潮尺邮所。"
    proposal = dm.ground_step(world.dm_view(), mixed, {"action": "move", "destination": "office"})
    assert proposal["action"] == "move" and proposal["destination"] == "office"


def test_real_move_then_question_uses_the_named_recipient_id(tmp_path):
    story = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for source in story.glob("*.json"):
        shutil.copy(source, tmp_path)
    model = SceneModel(reply='{"action":"move","destination":"shed"}', voices=[("船上装不下两件大货。",)])
    engine = GameEngine(tmp_path, llm=model)
    engine.process_turn("我去帆布棚。")
    model.reply = ('{"action":"ask","target":"乔姐","destination":"pier",'
                   '"utterance":"问她真的一点通融余地都没有吗？"}')
    words = "我去东栈桥找乔姐聊聊，问她真的一点通融余地都没有吗？"

    result = engine.process_turn(words)

    assert result["world_view"]["location"]["id"] == "pier"
    assert "见不到要找的人" not in result["narration"]
    assert any(line.get("npc_id") == "qiao" for line in result["npc_lines"])
    assert result["trace"]["world_diff"]["rejected_actions"] == []


def test_director_prompt_loads_story_specific_vocabulary_only_from_its_catalog():
    model = SceneModel(reply='{"action":"reflect"}')
    dm = DMAgent(model, "gemma")
    for story in ("tidepost", "emberlight_demo_v1"):
        dm.propose(new_world(story).dm_view(), [], "我在心里盘算了一下。")

    tidepost, emberlight = [request[0]["content"] for request in model.requests]
    common = [prompt.split("参考字典：", 1)[0] for prompt in (tidepost, emberlight)]
    assert common[0] == common[1]
    assert all(word not in common[0] for word in ("法师之手", "失窃", "日耀钢", "学院"))
    tide_catalog, ember_catalog = [json.loads(prompt.split("参考字典：", 1)[1]) for prompt in (tidepost, emberlight)]
    assert "hand" in ember_catalog["可用技巧"] and "可用技巧" not in tide_catalog


def test_narrator_suppresses_partial_echo_without_changing_template():
    facts = ["阿佟把推车翻了过来。右轮还卡在车轴上。"]
    model = SceneModel(reply="右轮还卡在车轴上！")
    narrator = Narrator(model)
    view = tidepost_at("shed").player_view()

    assert narrator.render(view, facts, "template")["output_text"] == facts[0]
    assert narrator.render(view, facts, "llm")["output_text"] == ""
    model.reply = "棚里能听见风吹帆布的声音。"
    assert narrator.render(view, facts, "llm")["output_text"] == model.reply
