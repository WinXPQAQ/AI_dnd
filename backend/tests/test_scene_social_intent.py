import json

import pytest

from agents import DMAgent
from agents.dm_agent import _local_scene_question
from llm_client import AdventureError
from test_actor_boundaries import SceneModel
from test_director_prompt import tidepost_at
from test_http_m1 import web_library
from test_landing import split_delivery
from test_scenario_framework import act


@pytest.mark.parametrize(("words", "spoken"), [
    ("谢谢你乔姐，今天多亏你帮忙把两件急件都送到对岸了！",
     "谢谢你乔姐，今天多亏你帮忙把两件急件都送到对岸了"),
    ("乔姐，今天真是太谢谢你了！", "乔姐，今天真是太谢谢你了"),
    ("我跟乔姐说：“谢谢你乔姐，今天多亏你帮忙把两件急件都送到对岸了！”",
     "谢谢你乔姐，今天多亏你帮忙把两件急件都送到对岸了"),
])
def test_landed_player_can_thank_qiao_over_http(words, spoken, web_library, monkeypatch):
    import agent_conf

    main, client = web_library
    requests = []

    class ChatOnly:
        def __init__(self, **options):
            pass

        def call(self, *args, **options):
            return "这句话说得真客气。"

        def call_stream(self, messages, *args, **options):
            requests.append(json.loads(messages[-1]["content"]))
            yield "客气什么，东西交到了就好。"

        def close(self):
            pass

    monkeypatch.setattr(agent_conf, "LLMClient", ChatOnly)
    start = client.post("/api/session/start", json={"story_id": "tidepost"}).json
    world = split_delivery()
    act(world, "wait", until_minute=1020)
    receipt = "核对桌上的交班簿。"
    world.apply(DMAgent.explicit_intent(world.dm_view(), receipt), receipt)
    _, stories = main._story_catalog()
    main._engine(stories["tidepost"], start["session_id"])._store(world, [], 0)

    response = client.post("/api/turn", json={"player_text": words})

    assert response.status_code == 200
    assert response.json["world_view"]["location"]["id"] == "opposite"
    assert [line["npc_id"] for line in response.json["npc_lines"]] == ["qiao"]
    assert [request["听见的原话"] for request in requests] == [spoken]


def test_followup_uses_recent_speaker_when_two_people_are_in_the_scene():
    world = tidepost_at("pier")
    world.state["relocations"] = {"tong": "pier"}
    recent = [{"kind": "npc", "npc_id": "qiao", "speaker": "乔姐", "text": "这得看是什么货了。"}]
    words = "一件是药筐，一件是装回执的邮袋，还有什么别的法子能带上船？"
    dm = DMAgent(SceneModel(reply=""), "gemma")
    proposal = dm.propose(world.dm_view(), recent, words)
    assert proposal == {"action": "talk", "target": "qiao", "utterance": words}
    assert world.apply(proposal, words)["speakers"] == ["qiao"]
    assert dm.model_calls == 0
    with pytest.raises(AdventureError):
        dm.propose(world.dm_view(), recent + [{"kind": "player", "speaker": "林舟", "text": "我在一旁等。"}], words)


def test_followup_targets_only_speaker_when_no_specific_prior_actor_is_available():
    world = tidepost_at("pier")
    words = "一件是药筐，一件是装回执的邮袋，还有什么别的法子能带上船？"
    dm = DMAgent(SceneModel(reply=""), "gemma")
    assert dm.propose(world.dm_view(), [], words)["target"] == "qiao"
    old = [{"kind": "npc", "npc_id": "yu", "speaker": "小余", "text": "你有两件货。"}]
    with pytest.raises(AdventureError):
        dm.propose(world.dm_view(), old, words)


def test_named_exclamation_is_spoken_to_the_present_character():
    world = tidepost_at("pier")
    world.state["relocations"] = {"tong": "pier"}
    words = "乔姐太好了，终于到对岸了！"
    dm = DMAgent(SceneModel(reply=""), "gemma")
    assert dm.propose(world.dm_view(), [], words) == {"action": "talk", "target": "qiao", "utterance": words}


def test_local_question_shortcut_does_not_combine_two_different_addressees():
    world = tidepost_at("pier")
    world.state["relocations"] = {"tong": "pier"}
    question = "乔姐，旧石堤上有什么？阿佟，你那边的情况呢？"

    assert _local_scene_question(world.dm_view(), question) is None


@pytest.mark.parametrize("words", [
    "谢谢你小余！",
    "谢谢你乔姐！接着我拿药筐。",
    "乔姐，谢谢你，前往潮尺邮所。",
    "谢谢乔姐！现在我先把药筐塞回船。",
    "我心想，乔姐这趟真是辛苦了。",
])
def test_social_shortcut_leaves_offstage_recipients_thoughts_and_mixed_actions_alone(words):
    world = tidepost_at("pier")
    dm = DMAgent(SceneModel(reply=""), "gemma")
    with pytest.raises(AdventureError):
        dm.propose(world.dm_view(), [], words)
