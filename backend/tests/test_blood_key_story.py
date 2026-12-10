from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine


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
