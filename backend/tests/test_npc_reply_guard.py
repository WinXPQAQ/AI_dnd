import json
from pathlib import Path
from shutil import copy

import pytest

from dialogue_platform import DialoguePlatform, _scene_reply
from game_engine import GameEngine
from test_actor_boundaries import SceneModel, answer, ruling_for
from test_scenario_framework import new_world


def test_padded_player_echo_is_not_an_answer():
    heard = "到底药和信哪边更急、是谁寄的、为什么船上只能上一件啊？"
    echo = "嗯，我听到了，你问的是药和信哪个更急，是谁寄的，以及为什么船上只能上一件。"
    with pytest.raises(ValueError, match="重复了玩家"):
        _scene_reply([echo], set(), heard, "", "")

    reply = "船上只能上一件。先问诊所什么时候要货。"
    assert _scene_reply([reply], set(), heard, "", "") == ([reply], None)


@pytest.mark.parametrize("line", ["只只能带一件货。", "两边都都照顾到。", "两边都都都照顾到。"])
def test_stutter_is_rejected_without_blocking_natural_reduplication(line):
    with pytest.raises(ValueError, match="卡顿"):
        _scene_reply([line], set(), "这趟怎么走", "", "")

    reply = "慢慢走，先看看水面。这里的船只只能靠左。"
    assert _scene_reply([reply], set(), "这趟怎么走", "", "") == ([reply], None)


def test_prior_npc_line_is_retried_before_publishing():
    world = new_world("tidepost")
    world.record_dialogue("yu", "今天风向一直在变，我得先看清栈桥边的绳结。", ["yu"])
    model = SceneModel(voices=[["那今天风向一直在变，我得先看清栈桥边的绳结。"], ["外头风大，先把袖口扎紧。"]])
    before_facts = dict(world.state["facts"])
    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，你觉得今天冷不冷？")

    assert lines == ["外头风大，先把袖口扎紧。"]
    assert windows[0]["guardrail"] == {"status": "retried", "reason": "台词重复了角色的上一句。"}
    assert len(model.requests) == 2
    assert world.state["facts"] == before_facts


@pytest.fixture
def landed_tidepost():
    world = new_world("tidepost")
    world.state.update(location="opposite", clock=1018)
    world.apply({"action": "wait", "until_minute": 1020}, "等到十七点。")
    assert world.clock == 1028
    return world


@pytest.mark.parametrize("stale", [
    "潮门要合了，十七点之后就没船了。你问这儿？就是别耽搁，快走。",
    "十七点潮门就合了，再耽搁可就过不来了。",
    "潮水退了，这会儿就别想着过河了。码头那边阿佟正忙着收推车，帆布棚也快要关了。你要是还有东西要送，得等明早涨潮。",
])
def test_after_landing_time_or_tide_hallucination_is_retried_then_replaced(landed_tidepost, stale):
    cutoff = landed_tidepost.state["facts"]["cutoff"]["text"]
    model = SceneModel(voices=[[stale], [stale]])

    lines, _, windows = answer(landed_tidepost, model, {"action": "talk", "target": "qiao"}, "眼下有什么需要留意的？")

    assert lines == ["船已经靠岸了。今晚这趟算是走完了。"]
    assert windows[0]["guardrail"]["status"] == "fallback"
    assert len(model.requests) == 2
    view = json.loads(model.requests[0][-1]["content"])["角色视角"]
    fact = next(row for row in view["allowed_facts"] if row["id"] == "cutoff")
    assert "十七点已经过了" in fact["text"] and fact["text"] != cutoff
    assert landed_tidepost.state["facts"]["cutoff"]["text"] == cutoff


def test_a_historical_cutoff_stays_publishable_after_landing(landed_tidepost):
    history = "刚才十七点潮门就合了。船已经靠岸，别着急。"
    model = SceneModel(voices=[[history]])

    lines, _, windows = answer(landed_tidepost, model, {"action": "talk", "target": "qiao"}, "眼下有什么需要留意的？")

    assert lines == [history] and windows[0]["guardrail"]["status"] == "passed"


def test_past_fact_rewording_respects_the_current_audience(landed_tidepost):
    landed_tidepost.state["relocations"]["tong"] = "opposite"
    model = SceneModel(voices=[["都到岸了，好好歇一歇。"]])

    answer(landed_tidepost, model, {"action": "talk", "target": "qiao"}, "眼下有什么需要留意的？")

    view = json.loads(model.requests[0][-1]["content"])["角色视角"]
    assert all(row["id"] != "cutoff" for row in view["allowed_facts"])


def test_stream_publishes_only_clean_fallback_after_two_bad_replies(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for file in source.glob("*.json"):
        copy(file, tmp_path)
    model = SceneModel(reply='{"action":"talk","target":"yu"}',
                       voices=[["我只", "只能说不知道。"], ["这事我都", "都都没听见过。"]])
    engine = GameEngine(tmp_path, llm=model)
    facts = engine.world_state.to_dict()["facts"]

    streamed = list(engine.stream_turn("小余，你早上喝什么？", include_details=True))
    chunks = [event["text"] for event in streamed if event["type"] == "npc_chunk"]

    assert chunks == ["这件事我说不准。你想具体问哪一桩？"]
    assert streamed[-1]["trace"]["npcs"][0]["guardrail"]["status"] == "fallback"
    assert len(model.requests) == 3
    assert engine.world_state.to_dict()["facts"] == facts


def test_requested_authored_testimony_does_not_initialize_the_npc_model():
    class UnavailableModel:
        def get_agent_runtime(self, name):
            pytest.fail(f"Authored testimony must not initialize {name}")

    world = new_world("tidepost")
    items = world.state["items"].copy()

    lines, _, windows = answer(world, UnavailableModel(), {"action": "talk", "target": "yu"}, "小余，邮袋又是谁的？")

    assert "青岬招考处" in lines[0]
    assert world.knows("player", "mail_address")
    assert world.state["items"] == items
    assert windows[0]["source"] == "authored_testimony" and windows[0]["model"] is None


def test_authored_testimony_checks_the_audience_again_before_committing(monkeypatch):
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    world.learn("mail_address", "tong", "验看邮袋")
    permitted = world.speech_disclosures

    def changing_audience(npc, listeners, candidates, words, **options):
        cards = permitted(npc, listeners, candidates, words, **options)
        world.state["facts"]["mail_address"]["sources"].pop("tong", None)
        return cards

    monkeypatch.setattr(world, "speech_disclosures", changing_audience)
    model = SceneModel()
    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，邮袋又是谁的？")

    assert "青岬招考处" not in lines[0]
    assert not world.knows("player", "mail_address") and not world.knows("tong", "mail_address")
    assert model.requests == []
    assert windows[0]["guardrail"]["status"] == "fallback"


def test_confirmed_authored_question_keeps_later_clauses_after_a_scene_beat():
    world = new_world("tidepost")
    model = SceneModel()
    ruling = {**ruling_for("yu"), "authored_question": True, "beats": ["门外传来汽笛声。"]}
    proposal = {"action": "ask", "target": "yu", "fact": "mail_address", "inquiry": "directions",
                "utterance": "今早是不是刚换班"}
    replies = list(DialoguePlatform(model).answers(
        world, proposal, ruling, "小余，今早是不是刚换班？邮袋又是谁的？（我在怀疑他）",
    ))

    assert "青岬招考处" in "".join(replies[0][2])
    assert world.knows("player", "mail_address")
    visible_text = world.npc_view("yu")["memory"][-1]["text"]
    assert "邮袋又是谁的" in visible_text and "我在怀疑他" not in visible_text
    assert model.requests == []
