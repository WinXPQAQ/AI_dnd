from pathlib import Path
from shutil import copy2

import pytest

from agents.dm_agent import DMAgent
from game_engine import GameEngine


class NoStoryModel:
    def call(self, *args, **kwargs):
        pytest.fail("Authored Ember Road route should resolve without a model")

    call_stream = call


@pytest.fixture
def ember_road(tmp_path):
    authored = Path(__file__).resolve().parents[1] / "data" / "stories" / "ember_road"
    for path in authored.glob("*.json"):
        copy2(path, tmp_path)
    return GameEngine(str(tmp_path), llm=NoStoryModel(), action_secret="ember-road-test")


def choose(engine, kind, target):
    option = next(row for row in engine.get_world_view()["action_options"]
                  if row["kind"] == kind and row["target_id"] == target)
    turn = engine.turn_counter
    turn_result = engine.process_turn(action_id=option["id"], expected_turn=turn,
                                     request_id=f"ember-road-{turn}", include_details=True)
    assert turn_result["trace"]["world_diff"]["rejected_actions"] == []
    return turn_result


def actions(engine, *choices):
    for kind, target in choices:
        choose(engine, kind, target)


def save_checkpoint(engine, world):
    engine._store(world, engine.get_transcript_entries(), engine.turn_counter)


def test_ember_road_free_dialogue_does_not_require_a_passenger_service(ember_road):
    class BrinModel:
        def call(self, messages, model, **kwargs):
            return '{"action":"talk","target":"brin","utterance":"你还好吗"}'

        def call_stream(self, messages, model, **kwargs):
            yield "还行。你先暖暖手。"

    engine = GameEngine(str(ember_road.story_dir), conversation_id=ember_road.session_id,
                        llm=BrinModel(), action_secret="ember-road-test")
    turn = engine.process_turn("布林，你还好吗？")

    assert [(line["npc_id"], line["text"]) for line in turn["npc_lines"]] == [("brin", "还行。你先暖暖手。")]


def test_dual_questions_can_stay_with_the_named_npc_without_dm_json(ember_road):
    class BrinReply(NoStoryModel):
        def call_stream(self, messages, model, **kwargs):
            yield "我看到芮娜从桥底过去了。名单我得看看才知道。"

    engine = GameEngine(str(ember_road.story_dir), conversation_id=ember_road.session_id,
                        llm=BrinReply(), action_secret="ember-road-test")
    turn = engine.process_turn("布林，你刚说芮娜嘱咐留意断桥那头——桥上到底出什么事了？还有，名单上那个走得慢的是谁？",
                               include_details=True)

    assert turn["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert turn["world_view"]["location"]["id"] == "post"
    assert [line["npc_id"] for line in turn["npc_lines"]] == ["brin"]


@pytest.mark.parametrize("question", ["黛薇是谁？", "布林，你听过黛薇这个名字吗？", "黛薇跟芮娜一起上山了吗？"])
def test_brin_cannot_identify_the_keeper_from_a_name(ember_road, question):
    class BrinModel(NoStoryModel):
        def call(self, messages, model, **kwargs):
            return '{"action":"ask","target":"brin","fact":"rescuer"}'

    engine = GameEngine(str(ember_road.story_dir), conversation_id=ember_road.session_id,
                        llm=BrinModel(), action_secret="ember-road-test")
    choose(engine, "inspect", "take_lamp")
    turn = engine.process_turn(question)

    assert "这个名字，我说不准" in turn["narration"]
    assert "那盏灯是守钟人留下的" in turn["narration"]
    assert not engine.world_state.knows("player", "rescuer")
    assert not engine.world_state.knows("brin", "rescuer")


@pytest.mark.parametrize("question", ["九个人里有小孩吗？", "布林，孩子还在这儿吗？"])
def test_brin_uses_the_roster_to_answer_about_children(ember_road, question):
    choose(ember_road, "inspect", "take_lamp")
    turn = ember_road.process_turn(question, include_details=True)

    assert "老人和孩子都留在火边" in turn["narration"]
    assert "巡山人" not in turn["narration"]
    assert turn["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert turn["trace"]["world_diff"]["clues_added"] == []


def test_asking_taren_about_the_binding_does_not_confirm_its_origin(ember_road):
    world = ember_road.world_state
    world.state["location"] = "archive"
    save_checkpoint(ember_road, world)
    choose(ember_road, "inspect", "read_note")
    turn = ember_road.process_turn("塔任，白钟为什么要绑住人的魂？", include_details=True)

    assert "为什么，我说不上来。账上也没写。" in turn["narration"]
    assert turn["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert turn["trace"]["world_diff"]["clues_added"] == []


@pytest.mark.parametrize("words", [
    "行，那我把你手边这盏灰玻璃灯领走，准备上山。",
    "领走灰玻璃灯",
    "布林，把灰玻璃灯给我吧。",
])
def test_ember_road_lamp_requests_use_the_authored_pickup(ember_road, words):
    turn = ember_road.process_turn(words)
    assert turn["world_view"]["location"]["id"] == "post"
    assert ember_road.world_state.state["items"]["grey_lamp"]["holder"] == "player"


@pytest.mark.parametrize("words", ["能不能领走灰玻璃灯？", "把灰灯给我看看。", "我不领走灰玻璃灯。"])
def test_ember_road_lamp_discussion_does_not_authorize_pickup(ember_road, words):
    assert DMAgent.explicit_intent(ember_road.world_state.dm_view(), words) is None


@pytest.mark.parametrize(("location", "words", "fact"), [
    ("bridge", "我先弯腰看看桥钉上缠着的红绳。", "rope_mark"),
    ("forest", "我蹲下身辨认树根间那半截砍断的向导杖。", "staff_mark"),
])
def test_ember_road_scene_objects_respond_to_free_text(ember_road, location, words, fact):
    choose(ember_road, "inspect", "take_lamp")
    world = ember_road.world_state
    world.state["location"] = location
    save_checkpoint(ember_road, world)
    turn = ember_road.process_turn(words)
    assert turn["world_view"]["location"]["id"] == location
    assert ember_road.world_state.knows("player", fact)


@pytest.mark.parametrize("words", [
    "旧炉工坊那边是不是有个什么旧誓？",
    "多谢这半块饼，塔任老师傅！我从灰炬驿站一路提着灰玻璃灯上来的——山下九个人还困在雾里，"
    "得在六点前敲响白钟。听墙边这架势，旧炉工坊那边是不是有个什么旧誓？白钟到底怎么才敲得响？",
])
def test_ember_road_asks_taren_about_the_workshop_oath_in_place(ember_road, words):
    world = ember_road.world_state
    world.state["location"] = "archive"
    save_checkpoint(ember_road, world)
    turn = ember_road.process_turn(words)
    assert turn["world_view"]["location"]["id"] == "archive"
    assert ember_road.world_state.knows("player", "oath")
    assert not ember_road.world_state.knows("brin", "oath")


def test_ember_road_separates_the_name_hint_from_the_scene(ember_road):
    choose(ember_road, "inspect", "take_lamp")
    world = ember_road.world_state
    world.state["location"] = "tower"
    world.flags["winch_free"] = True
    save_checkpoint(ember_road, world)

    choose(ember_road, "inspect", "hear_echo")
    assert "calm_echo" not in {row["target_id"] for row in ember_road.get_world_view()["action_options"]}
    turn = ember_road.process_turn("黛薇！我看见旧账页了，我已经卸掉了下面的反扣，我来还你名字！")

    assert turn["world_view"]["location"]["id"] == "tower"
    assert "裂口里的声音沉了回去" in turn["narration"]
    hint = turn["hint"]
    assert all(clue in hint for clue in ("旧账页", "芮娜的证词", "灰灯底座的刻字"))
    assert hint not in turn["narration"]
    assert all(hint not in entry["text"] for entry in turn["turn_entries"])
    assert not ember_road.world_state.flags.get("echo_released")
    assert not ember_road.world_state.knows("player", "keeper_lamp_mark")


@pytest.mark.parametrize("signed", [False, True])
@pytest.mark.parametrize(("source", "place", "kind", "target"), [
    ("keeper_record", "archive", "inspect", "read_note"),
    ("rescuer", "camp", "talk", "nira"),
    ("keeper_lamp_mark", "tower", "inspect", "inspect_lamp_mark"),
])
def test_ember_road_one_name_source_is_enough_after_hearing_the_echo(ember_road, signed, source, place, kind, target):
    choose(ember_road, "inspect", "take_lamp")
    world = ember_road.world_state
    world.state["location"] = place
    world.flags["winch_free"] = True
    save_checkpoint(ember_road, world)

    choose(ember_road, kind, target)
    facts = {"keeper_record", "rescuer", "keeper_lamp_mark"}
    assert {key for key in facts if ember_road.world_state.knows("player", key)} == {source}
    world = ember_road.world_state
    world.state["location"] = "tower"
    save_checkpoint(ember_road, world)

    assert "calm_echo" not in {row["target_id"] for row in ember_road.get_world_view()["action_options"]}
    before = ember_road.process_turn("黛薇。")
    assert "它又把那句话从头说起" in before["narration"]
    assert before["world_view"]["combat"]["xp"] == 0
    choose(ember_road, "inspect", "hear_echo")
    assert "calm_echo" in {row["target_id"] for row in ember_road.get_world_view()["action_options"]}
    words = "我把灯举到裂口前，轻声叫她：“黛薇。”" if source == "keeper_record" else "黛薇。"
    turn = choose(ember_road, "inspect", "calm_echo") if signed else ember_road.process_turn(words)
    assert turn["narration"].startswith("你说：“黛薇。”")
    assert turn["world_view"]["combat"]["xp"] == 8
    assert ember_road.world_state.flags["echo_released"]

    choose(ember_road, "move", "peak")
    signal = choose(ember_road, "inspect", "mark_trail")
    assert "以后的车队，还认得路" in signal["narration"]
    assert "放开，我就回家了" in signal["narration"]


def reach_the_peak_without_combat(engine):
    opening = engine.get_world_view()
    assert opening["location"]["id"] == "post"
    assert not opening["location"]["connections"]
    assert not engine.world_state.knows("player", "rescuer")
    assert not engine.world_state.knows("brin", "rescuer")
    actions(engine, ("inspect", "take_lamp"), ("talk", "brin"), ("move", "bridge"),
            ("inspect", "inspect_bridge"), ("inspect", "bypass_bridge"), ("move", "forest"),
            ("inspect", "inspect_staff"), ("inspect", "clear_forest"), ("move", "camp"))
    choose(engine, "talk", "nira")
    assert engine.world_state.knows("player", "rescuer")
    assert not engine.world_state.knows("brin", "rescuer")
    assert not engine.world_state.knows("taren", "rescuer")
    actions(engine, ("inspect", "tend_scout"), ("move", "forest"), ("move", "mirror"),
            ("inspect", "inspect_sluice"), ("inspect", "open_sluice"), ("move", "archive"),
            ("talk", "taren"), ("inspect", "read_note"), ("inspect", "take_gate_key"),
            ("move", "workshop"), ("inspect", "inspect_guard"), ("inspect", "pass_guard"),
            ("inspect", "open_shutter"), ("move", "under_tower"), ("inspect", "inspect_winch"),
            ("inspect", "release_winch"), ("move", "tower"), ("inspect", "hear_echo"),
            ("inspect", "calm_echo"), ("move", "peak"), ("inspect", "mark_trail"))


def test_ember_road_lets_the_bell_keeper_go_without_leaving_peak(ember_road):
    reach_the_peak_without_combat(ember_road)
    start = ember_road.world_state.clock
    turn = ember_road.process_turn("我抓起白钟的绳，对着裂口轻声唤出守钟人黛薇的名字，放她走。")
    assert turn["world_view"]["location"]["id"] == "peak"
    assert ember_road.world_state.clock == start + 3
    assert ember_road.world_state.flags["bell_freed"]
    assert choose(ember_road, "appointment", "peak")["world_view"]["ending"]["title"] == "最后一次白钟"


@pytest.mark.parametrize(("decision", "other", "title"), [
    ("release_bell", "bind_bell", "最后一次白钟"),
    ("bind_bell", "release_bell", "钟声还会响"),
])
def test_ember_road_authored_journey_survives_reload_and_has_distinct_endings(ember_road, decision, other, title):
    reach_the_peak_without_combat(ember_road)
    assert ember_road.turn_counter >= 25
    reloaded = GameEngine(str(ember_road.story_dir), conversation_id=ember_road.session_id,
                          llm=NoStoryModel(), action_secret="ember-road-test")
    assert reloaded.get_world_view() == ember_road.get_world_view()
    choose(reloaded, "inspect", decision)
    assert other not in {row["target_id"] for row in reloaded.get_world_view()["action_options"]}
    final = choose(reloaded, "appointment", "peak")["world_view"]
    assert final["finished"] and final["ending"]["title"] == title
    assert final["ending"]["afterword"]["label"] == "后来"


def fight(engine, target, rounds):
    for _ in range(rounds):
        turn = choose(engine, "combat_attack", target)
    current = turn["world_view"]["combat"]
    assert turn["narration"].endswith("你松了松僵住的手指，再握拢时，掌根已经不抖了。")
    assert current["encounter"] is None
    assert target not in {encounter["id"] for encounter in current["available_encounters"]}
    return current


def test_ember_road_three_encounters_level_and_finish_a_second_route(ember_road):
    actions(ember_road, ("inspect", "take_lamp"), ("move", "bridge"))
    first = fight(ember_road, "ash_wolf", 2)
    assert (first["hp"], first["xp"], first["level"], first["unspent_points"]) == (14, 6, 2, 1)
    actions(ember_road, ("combat_upgrade", "attack"), ("move", "forest"),
            ("inspect", "inspect_staff"), ("inspect", "clear_forest"),
            ("move", "mirror"), ("inspect", "inspect_sluice"), ("inspect", "open_sluice"),
            ("move", "archive"), ("inspect", "read_note"), ("inspect", "take_gate_key"),
            ("move", "workshop"))
    second = fight(ember_road, "oath_guard", 3)
    assert (second["hp"], second["xp"], second["level"], second["unspent_points"]) == (8, 14, 3, 1)
    actions(ember_road, ("combat_upgrade", "attack"), ("inspect", "open_shutter"),
            ("move", "under_tower"), ("inspect", "inspect_winch"), ("inspect", "release_winch"),
            ("move", "tower"), ("inspect", "hear_echo"))
    last = fight(ember_road, "bell_echo", 3)
    assert (last["hp"], last["xp"], last["level"], last["unspent_points"]) == (2, 26, 4, 1)
    actions(ember_road, ("combat_upgrade", "hp"), ("move", "peak"), ("inspect", "mark_trail"))
    assert "release_bell" not in {row["target_id"] for row in ember_road.get_world_view()["action_options"]}
    choose(ember_road, "inspect", "bind_bell")
    final = choose(ember_road, "appointment", "peak")["world_view"]
    assert final["finished"] and final["ending"]["title"] == "钟声还会响"
    assert (final["combat"]["hp"], final["combat"]["max_hp"]) == (6, 20)


def test_spoken_rituals_require_evidence_echo_the_input_and_award_xp_once(ember_road):
    world = ember_road.world_state
    world.state["location"] = "workshop"
    world.learn("oath", "player", "听塔任说过")
    save_checkpoint(ember_road, world)
    oath = "我把手按在它胸口的刻印上，低声说：术火已歇，给归家人让路。"
    assert "停工刻印" in ember_road.process_turn(oath)["narration"]
    assert ember_road.get_world_view()["combat"]["xp"] == 0

    choose(ember_road, "inspect", "inspect_guard")
    rejection = ("我不念出旧誓。", "账页上写着：“术火已歇，给归家人让路。”",
                 "如果我低声说：术火已歇，给归家人让路？", "我念出旧誓：“别给归家人让路。”",
                 "我按住刻印，在心里默念：术火已歇。", "我按住刻印，没有说：术火已歇。")
    assert all(ember_road.world_state.spoken_proposal(words) is None for words in rejection)
    oath_turn = ember_road.process_turn(oath, request_id="spoken-oath")
    assert oath_turn["narration"].startswith("你说：“术火已歇，给归家人让路。”")
    assert "我把手按在" not in oath_turn["narration"]
    assert "再琢磨琢磨" not in oath_turn["narration"]
    assert oath_turn["world_view"]["combat"]["xp"] == 6
    assert ember_road.process_turn(oath, request_id="spoken-oath")["world_view"]["combat"]["xp"] == 6
    assert ember_road.process_turn(oath)["world_view"]["combat"]["xp"] == 6

    world = ember_road.world_state
    world.state["location"] = "tower"
    world.flags["winch_free"] = True
    world.learn("keeper_record", "player", "读过旧账页")
    world.learn("rescuer", "player", "听芮娜说过")
    save_checkpoint(ember_road, world)
    for words in ("我打算叫出黛薇。", "黛薇是谁？", "她说过：黛薇。"):
        assert ember_road.world_state.spoken_proposal(words) is None
    assert "它又把那句话从头说起" in ember_road.process_turn("黛薇。")["narration"]
    assert ember_road.get_world_view()["combat"]["xp"] == 6
    choose(ember_road, "inspect", "hear_echo")

    call = "黛薇，我听见了。我来替你松绳。"
    call_turn = ember_road.process_turn(call)
    assert call_turn["narration"].startswith(f"你说：“{call}”")
    assert call_turn["narration"].count(call) == 1
    assert call_turn["narration"].endswith("轻轻推开了。")
    combat = call_turn["world_view"]["combat"]
    assert (combat["xp"], combat["level"], combat["unspent_points"]) == (14, 3, 2)
    assert ember_road.process_turn("黛薇。")["world_view"]["combat"]["xp"] == 14


@pytest.mark.parametrize(("words", "lead"), [
    ("我按住石甲的刻印，低声念道：「术火已歇。给归家人让路。」随后退半步。", "你说：“术火已歇。给归家人让路。”"),
    ("我念出旧誓。", "你念出那句誓词。"),
    (None, "你说：“术火已歇，给归家人让路。”"),
])
def test_ember_road_renders_only_an_utterance_or_the_ritual_action(ember_road, words, lead):
    world = ember_road.world_state
    world.state["location"] = "workshop"
    world.learn("oath", "player", "听塔任说过")
    world.learn("guard_stamp", "player", "看过刻印")
    save_checkpoint(ember_road, world)

    result = ember_road.process_turn(words) if words else choose(ember_road, "inspect", "pass_guard")

    assert result["narration"] == f"{lead}\n\n石甲的手沿胸口往下一放，退回炉旁给你让开了半步。"
    assert result["world_view"]["combat"]["xp"] == 6


@pytest.mark.parametrize(("words", "rule", "place"), [
    ("术火已歇。", "pass_guard", "workshop"),
    ("归家人。", "pass_guard", "workshop"),
    ("让路。", "pass_guard", "workshop"),
    ("我向石甲低声说：“术火已歇。给归家人让路。”", "pass_guard", "workshop"),
    ("我对石甲说，术火已歇，请给归家人让路。", "pass_guard", "workshop"),
    ("黛薇。", "calm_echo", "tower"),
    ("我把灯举到裂口前，轻声叫她：“黛薇。”", "calm_echo", "tower"),
    ("我把灯举到裂口前，喊她：“黛薇。”", "calm_echo", "tower"),
    ("我把灯举到裂口前，低声唤她：“黛薇。”", "calm_echo", "tower"),
])
def test_short_spoken_rituals_resolve_only_in_their_scene(ember_road, words, rule, place):
    world = ember_road.world_state
    assert world.spoken_proposal(words) is None
    world.state["location"] = place
    assert world.spoken_proposal(words) == {"action": "story_rule", "rule": rule}
