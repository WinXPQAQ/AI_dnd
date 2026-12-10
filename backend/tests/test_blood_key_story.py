import json
from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine


SHEN_EVIDENCE_QUESTION = (
    "沈微，门关好了，这里没外人。我把匿名信、半张旧合影，还有从窗扣取下的酒红丝绒线头全摊开给你看——"
    "你袖口的勾丝对得上，说实话吧，刚才到底发生了什么？"
)


@pytest.fixture
def train(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "blood_key"
    for path in source.glob("*.json"):
        copy2(path, tmp_path)
    return GameEngine(str(tmp_path), llm=TrainModel(), action_secret="blood-key-test")


class TrainModel:
    def call(self, *args, **kwargs):
        pytest.fail("These scripted routes use signed actions or authored timing")

    def call_stream(self, *args, **kwargs):
        yield "我现在无话可说。"


def ask_witness(engine, actor, words, *, npc_reply=None):
    class WitnessModel:
        def call(self, *args, **kwargs):
            return json.dumps({"action": "ask", "target": actor}, ensure_ascii=False)

        def call_stream(self, *args, **kwargs):
            if npc_reply is None:
                pytest.fail("This authored testimony should not call the NPC provider")
            yield npc_reply

    engine.registry.client = WitnessModel()
    return engine.process_turn(words, include_details=True)


def choose(engine, kind, target):
    option = next(row for row in engine.get_world_view()["action_options"]
                  if row["kind"] == kind and row["target_id"] == target)
    turn = engine.turn_counter
    result = engine.process_turn(action_id=option["id"], expected_turn=turn,
                                 request_id=f"blood-key-{turn}", include_details=True)
    assert not result["trace"]["world_diff"]["rejected_actions"]
    return result


def inspect(engine, rule):
    return choose(engine, "inspect", rule)


def move(engine, destination):
    return choose(engine, "move", destination)


def private_witness(engine):
    move(engine, "dining_link")
    inspect(engine, "invite_shen_cabin2")
    move(engine, "corridor")
    move(engine, "cabin_2")
    inspect(engine, "trust_shen_private")


def read_scene(engine):
    choose(engine, "talk", "chen")
    assert engine.world_state.knows("player", "f_patrol_0130")
    inspect(engine, "ask_chen_open_cabin3")
    move(engine, "cabin_3")
    inspect(engine, "inspect_cabin3_window")
    inspect(engine, "inspect_cabin3_medcase")
    move(engine, "corridor")


@pytest.mark.parametrize(
    ("route", "ending"),
    [
        ("testimony", "隧道尽头的证人"),
        ("partner", "暗夜搭档"),
        ("deal", "血钥匙的价码"),
        ("clear", "侥幸过关"),
        ("retained", "铁窗末班车"),
        ("confiscated", "铁窗末班车"),
    ],
)
def test_blood_key_signed_routes_reach_their_ending_at_0210(train, route, ending):
    assert train.get_world_view()["minute"] == 100
    if route not in {"retained", "confiscated"}:
        inspect(train, "hide_bloody_key")
    if route in {"testimony", "partner"}:
        inspect(train, "inspect_letter")
        move(train, "corridor")
        if route == "testimony":
            read_scene(train)
        private_witness(train)
        if route == "testimony":
            inspect(train, "bring_shen_testify")
            move(train, "corridor")
            inspect(train, "shen_testify_to_chen")
            inspect(train, "accuse_zhao_to_chen")
        else:
            inspect(train, "seal_shen_partner")
            move(train, "corridor")
    else:
        move(train, "corridor")
        if route == "deal":
            read_scene(train)
            move(train, "dining_link")
            inspect(train, "confront_zhao_evidence")
            inspect(train, "seal_zhao_deal")
            move(train, "corridor")
        elif route == "confiscated":
            inspect(train, "show_key_to_chen_premature")

    if route == "retained":
        result = train.process_turn("我在软卧走廊等到02:10。")
    else:
        result = choose(train, "appointment", "corridor")
    final = result["world_view"]
    assert final["finished"] and final["minute"] == 130
    assert final["ending"]["title"] == ending
    assert final["ending"]["afterword"]["label"] == "天亮之后"


def test_witness_discloses_to_player_privately_without_teaching_bystander(train):
    inspect(train, "inspect_letter")
    move(train, "corridor")
    move(train, "dining_link")
    answer = choose(train, "talk", "shen")
    assert not {"f_shen_witness_plant", "f_shen_film"} & {
        clue["id"] for clue in answer["world_view"]["clues"]
    }
    inspect(train, "invite_shen_cabin2")
    move(train, "corridor")
    move(train, "cabin_2")
    inspect(train, "trust_shen_private")

    for fact in ("f_shen_witness_plant", "f_shen_film"):
        assert train.world_state.knows("player", fact)
        assert not train.world_state.knows("zhao", fact)


@pytest.mark.parametrize("number", ["3", "三"])
def test_asking_for_the_named_keys_whereabouts_uses_authored_testimony(train, number):
    move(train, "corridor")
    answer = ask_witness(train, "chen", f"问老陈{number}号钥匙的下落")

    assert "备用钥匙锁在我值班室里" in answer["npc_lines"][0]["text"]
    assert train.world_state.knows("player", "f_key_missing")


@pytest.mark.parametrize(("proof", "public"), [(True, False), (False, False), (True, True)])
def test_shen_cuff_comparison_respects_proof_and_listeners(train, proof, public):
    if proof:
        inspect(train, "inspect_letter")
    move(train, "corridor")
    move(train, "dining_link")
    if not public:
        inspect(train, "invite_shen_cabin2")
        move(train, "corridor")
        move(train, "cabin_2")
    answer = ask_witness(train, "shen", SHEN_EVIDENCE_QUESTION,
                         npc_reply="这儿人多，改天说吧。" if public else None)

    assert not train.world_state.knows("zhao", "f_shen_film")
    assert train.world_state.knows("player", "f_shen_film") == (proof and not public)
    assert train.world_state.knows("player", "testimony:shen_guards_film") == (not proof and not public)
    assert ("劣药底片已经在我身上" in answer["npc_lines"][0]["text"]) == (proof and not public)


@pytest.mark.parametrize("question", [
    "老陈，你刚才巡厢记了什么？断电前到底谁去过三号包厢？",
    "老陈，刚才你巡厢的时候看到什么没有？3号包厢的门是谁锁的，断电前走廊里还有谁走动过？",
    "断电前到底谁去过三号包厢？",
])
def test_past_room_questions_stay_with_the_witness(train, question):
    move(train, "corridor")
    result = train.process_turn(question, include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert [line["npc_id"] for line in result["npc_lines"]] == ["chen"]
    assert train.world_state.knows("player", "f_patrol_0130")


def test_explicit_trip_and_past_room_question_are_separate(train):
    words = "我去软卧走廊，问老陈：断电前到底谁去过三号包厢？"
    result = train.process_turn(words, include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["move", "talk"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert train.world_state.knows("player", "f_patrol_0130")


def test_named_single_question_about_a_room_does_not_move(train):
    move(train, "corridor")
    result = train.process_turn("老陈，三号包厢里有什么？", include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert [line["npc_id"] for line in result["npc_lines"]] == ["chen"]


@pytest.mark.parametrize("invitation", [
    "低声约沈微回2号包厢私聊",
    "请沈微去二号包厢单独谈谈。",
])
def test_spoken_rendezvous_moves_only_the_invitee(train, invitation):
    move(train, "corridor")
    move(train, "dining_link")
    result = train.process_turn(invitation, include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["story_rule"]
    assert not result["trace"]["world_diff"]["rejected_actions"]
    assert result["world_view"]["location"]["id"] == "dining_link"
    assert train.world_state.positions()["shen"] == "cabin_2"
    assert not train.world_state.knows("zhao", "f_shen_witness_plant")


def test_spoken_rendezvous_cannot_reach_a_remote_invitee(train):
    move(train, "corridor")
    result = train.process_turn("低声约沈微回2号包厢私聊", include_details=True)

    assert result["trace"]["world_diff"]["rejected_actions"] == ["story_rule (blocked)"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert train.world_state.positions()["shen"] == "dining_link"
    assert not result["npc_lines"]
