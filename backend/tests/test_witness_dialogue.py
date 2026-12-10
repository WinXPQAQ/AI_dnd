import json
import shutil
from pathlib import Path

import pytest

from dialogue_platform import asks_for_recollection
from game_engine import GameEngine
from test_engine_turns import ScriptedModel
from test_scenario_framework import act


def open_story(tmp_path, story):
    for path in (Path(__file__).resolve().parents[1] / "data/stories" / story).glob("*.json"):
        shutil.copy(path,tmp_path)
    model = ScriptedModel()
    return GameEngine(str(tmp_path),llm=model), model


def test_depositing_the_old_copy_then_questioning_does_not_create_an_eyewitness(tmp_path):
    game,model = open_story(tmp_path,"emberlight_demo_v1")
    saved = json.loads(game.snapshot_path.read_text())
    saved["world"].update(location="tavern",clock=1097)
    saved["world"]["items"]["key_note"] = {"name":"领钥簿抄条","holder":"player"}
    game.snapshot_path.write_text(json.dumps(saved))
    guard = "old_guard_tomas"
    words = "我把抄条当面交给托马斯老卫兵保管，问他巡更时是否在铁匠铺外见过运货的人。"
    game.process_turn(words)
    entries = game.get_transcript_entries()
    reply = next(e for e in entries if e["kind"]=="npc")
    assert reply["npc_id"]==guard and "不能给你作证" in reply["text"] and not model.voices
    state = game.world_state
    assert state._holder("key_note")==guard and not state.knows(guard,"guard_report")
    assert not state.knows("player","guard_report")
    assert state.state["memories"][guard][-1]["text"]==reply["text"]


def test_speaker_can_socialize_but_cannot_invent_a_past_scene_in_another_story(tmp_path):
    game,model = open_story(tmp_path,"tidepost")
    target = "yu"
    facts = game.world_state.to_dict()["facts"]
    model.proposal = {"action":"talk","target":target}
    game.process_turn("我问小余，你昨晚亲眼看见了谁从屋后出来？")
    reply = game.get_transcript_entries()[-1]
    assert reply["npc_id"]==target and "不能给你作证" in reply["text"]
    assert not model.voices and game.world_state.to_dict()["facts"]==facts
    game.process_turn("我问小余，你平时更喜欢什么颜色？")
    assert len(model.voices)==1 and game.get_transcript_entries()[-1]["text"]=="一声轻响。"


@pytest.mark.parametrize(("bystander", "private", "disclosed"), [
    (False, False, True),
    (True, False, False),
    (True, True, True),
])
def test_authored_eyewitness_question_respects_the_actual_audience(tmp_path, bystander, private, disclosed):
    game, model = open_story(tmp_path, "tidepost")
    question = "你亲眼看见谁进过东栈桥吗"
    answer = "我看见一个戴灰帽的人从栈桥回来了。"
    fact = "grey_hat_sighting"
    game.seed["questions"][fact] = {
        "disclosure_mentions": [question], "testimony": {"yu": answer},
    }
    world = game.world_state
    world.testimony_fact(fact, answer, "yu", "本人亲眼目击")
    if bystander:
        world.state["relocations"] = {"tong": "office"}
    game._store(world, game.get_transcript_entries(), 0)

    address = "我私下问小余，" if private else "小余，"
    result = game.process_turn(f"{address}{question}？", include_details=True)
    line, = result["npc_lines"]

    assert line["npc_id"] == "yu"
    assert not model.voices
    saved = game.world_state
    assert not saved.knows("tong", fact)
    assert all(answer not in row["text"] for row in saved.npc_view("tong")["memory"])
    if disclosed:
        assert line["text"] == answer
        assert saved.state["facts"][fact]["sources"]["player"]["source"] == "小余当面答复"
        assert result["trace"]["npcs"][0]["source"] == "authored_testimony"
    else:
        assert line["text"] == "我说不准，不能给你作证。"
        assert not saved.knows("player", fact)


def test_dispatched_guard_can_later_produce_his_actual_report(tmp_path):
    game,model = open_story(tmp_path,"emberlight_demo_v1")
    state = game.world_state
    act(state,"watch")
    assert act(state,"dispatch")["outcome"]=="success"
    due = state.flags["guard_due"]
    state._advance(due-14)
    assert state.knows("old_guard_tomas","guard_report") and not state.knows("player","guard_report")
    state.state["location"] = "tavern"
    state._advance(due)
    assert not state.knows("player","guard_report")
    state.state["location"] = state.positions()["old_guard_tomas"]
    game._store(state,game.get_transcript_entries(),0)
    model.proposal = {"action":"ask","target":"old_guard_tomas"}
    words = "我问托马斯，你刚才亲眼看到了什么？"
    game.process_turn(words)
    state = game.world_state
    assert "空着" in game.get_transcript_entries()[-1]["text"] and not model.voices
    assert state.state["facts"]["guard_report"]["sources"]["player"]["source"]=="托马斯当面转告"


@pytest.mark.parametrize("words",["你愿意陪我看明晚的戏吗","我昨天看见车轮了，你觉得呢","你听说有人昨晚见过他们吗"])
def test_observing_in_the_future_and_reporting_hearsay_are_not_eyewitness_requests(words):
    assert not asks_for_recollection(words)
