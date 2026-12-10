import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from game_engine import GameEngine, TurnConflict
from turn_trace import player_changes, world_diff


class GreetingModel:
    def __init__(self):
        self.heard = []

    def call(self, messages, model, **options):
        raise AssertionError("A bound action must not consult the DM model")

    def call_stream(self, messages, model, **options):
        self.heard.append(json.loads(messages[-1]["content"]))
        yield "你好。"


@pytest.fixture
def tidepost(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for path in source.glob("*.json"):
        shutil.copy(path, tmp_path)
    model = GreetingModel()
    return GameEngine(str(tmp_path), llm=model, action_secret="fixture"), model


def option_id(engine, kind, target_id=None):
    return next(option["id"] for option in engine.get_world_view()["action_options"]
                if option["kind"] == kind and (target_id is None or option["target_id"] == target_id))


def test_bound_talk_targets_onstage_npc_with_a_scene_question_and_authored_reply(tidepost):
    engine, model = tidepost
    identifier = option_id(engine, "talk", "yu")
    available = engine.get_world_view()["action_options"]
    assert {option["target_id"] for option in available if option["kind"] == "talk"} == {"yu"}
    assert engine.session_payload()["world_view"]["action_options"] == available

    result = engine.process_turn(action_id=identifier, expected_turn=0, request_id="talk")

    assert result["turn_counter"] == 1
    assert result["trace"]["dm"]["intent_source"] == "rule"
    window, = result["trace"]["npcs"]
    assert window["npc_id"] == "yu" and window["source"] == "authored_testimony"
    assert result["turn_entries"][0]["text"] == '我问小余：“这趟该先送哪件？”'
    assert result["npc_lines"][0]["npc_id"] == "yu"
    assert "六封回执" in result["npc_lines"][0]["text"]
    assert any(row["text"] == "这趟该先送哪件" for row in engine.world_state.npc_view("yu")["memory"])
    assert model.heard == []
    assert option_id(engine, "talk", "yu") != identifier


def test_bound_scene_inspections_use_authored_rules_without_taking_or_repairing(tidepost):
    engine, model = tidepost
    opening = engine.get_world_view()["action_options"]
    assert all(option["kind"] not in ("inspect", "show") for option in opening)

    arrived = engine.process_turn(action_id=option_id(engine, "move", "shed"), expected_turn=0, request_id="arrive")
    assert "棚柱上。眼前放着" in arrived["narration"]
    inspections = {(option["target_id"], option["label"]) for option in arrived["world_view"]["action_options"]
                   if option["kind"] == "inspect"}
    assert inspections == {("labels", "看两张货签"), ("repair_inspect", "查看推车哪里卡住了")}

    cart = engine.process_turn(action_id=option_id(engine, "inspect", "repair_inspect"), expected_turn=1, request_id="cart")
    assert "轮销露出半截" in cart["narration"]
    assert engine.world_state.flags.get("cart", False) is False
    assert not engine.world_state.state["relationships"]["tong"]["helped"]

    labels = engine.process_turn(action_id=option_id(engine, "inspect", "labels"), expected_turn=2, request_id="labels")
    assert labels["trace"]["dm"]["proposed_steps"] == ["story_rule"]
    assert labels["trace"]["world_diff"]["time_delta_min"] == 4
    assert {row["id"] for row in labels["world_view"]["clues"]} >= {"cutoff", "clinic", "exam", "postmark"}
    assert engine.world_state._holder("mail") == engine.world_state._holder("meds") == "shed"
    assert all(row["target_id"] != "labels" for row in labels["world_view"]["action_options"])
    assert model.heard == []
    archived = engine.snapshot_path.read_bytes()
    replay = engine.replay_turn(3)
    assert replay["trace"]["world_diff"]["clues_added"] == labels["trace"]["world_diff"]["clues_added"]
    assert engine.snapshot_path.read_bytes() == archived


def test_repaired_cart_replaces_repair_shortcuts_with_delivery_question(tidepost):
    engine, _ = tidepost
    engine.process_turn(action_id=option_id(engine, "move", "shed"), expected_turn=0, request_id="arrive")
    old_inspection = option_id(engine, "inspect", "repair_inspect")
    old_question = option_id(engine, "talk", "tong")
    world = engine.world_state
    repair = world.apply({"action": "story_rule", "rule": "repair"}, "我帮阿佟修好推车。")
    assert repair["outcome"] == "success"
    engine._store(world, engine.get_transcript_entries(), 1)
    options = engine.get_world_view()["action_options"]
    assert all(option["target_id"] != "repair_inspect" for option in options)
    talk = next(option for option in options if option["kind"] == "talk")
    assert talk["target_id"] == "tong"
    assert talk["label"] == "问阿佟修好的车怎么运货"
    assert talk["id"] != old_question
    for stale in (old_question, old_inspection):
        with pytest.raises(TurnConflict, match="不可用"):
            engine.process_turn(action_id=stale, expected_turn=1, request_id="stale")

    result = engine.process_turn(action_id=talk["id"], expected_turn=1, request_id="talk")
    assert result["turn_entries"][0]["text"] == '我问阿佟：“车修好了，两件货有没有办法都送到？”'
    inspected = world.apply({"action": "story_rule", "rule": "repair_inspect"}, "我看看推车。")
    assert "轮销已经打稳了" in inspected["beats"][0]


def test_landing_close_shortcut_is_bound_and_only_available_after_arrival(tidepost):
    engine, model = tidepost
    world = engine.world_state
    world.state.update(location="opposite", clock=1018)
    engine._store(world, [], 0)
    assert all(option["kind"] != "appointment" for option in engine.get_world_view()["action_options"])

    world.apply({"action": "wait", "until_minute": 1020}, "等到十七点。")
    engine._store(world, [], 0)
    option, = [item for item in engine.get_world_view()["action_options"] if item["kind"] == "appointment"]
    assert option["label"] == "合上交班簿收工" and option["target_id"] == "opposite"
    result = engine.process_turn(action_id=option["id"], expected_turn=0, request_id="close")
    assert result["trace"]["dm"]["intent_source"] == "rule"
    assert result["world_view"]["finished"] and not result["world_view"]["action_options"]
    assert result["world_view"]["ending"]["title"] == "空舱过潮门"
    assert "合上交班簿" in result["narration"] and model.heard == []


@pytest.mark.parametrize(("reviewed", "answer"), [
    (False, "已经到岸了。要对收件时辰，就翻翻值班员桌上的交班簿。"),
    (True, "交班簿查过了，合上就能收工。这趟辛苦你了。"),
])
def test_signed_landing_talk_uses_current_receipt_progress_without_a_model(tidepost, reviewed, answer):
    engine, model = tidepost
    world = engine.world_state
    world.state.update(location="opposite", clock=1018)
    world.apply({"action": "wait", "until_minute": 1020}, "等到十七点。")
    if reviewed:
        world.apply({"action": "inspect_receipts"}, "核对桌上的交班簿。")
    engine._store(world, [], 0)
    previous_clues = engine.get_world_view()["clues"]

    result = engine.process_turn(action_id=option_id(engine, "talk", "qiao"), expected_turn=0, request_id="landing-talk")

    line, = result["npc_lines"]
    assert line["npc_id"] == "qiao" and line["text"] == answer
    assert result["world_view"]["clues"] == previous_clues
    assert result["trace"]["dm"]["intent_source"] == "rule" and not result["trace"]["stalled"]
    assert result["trace"]["npcs"] == [] and model.heard == []


@pytest.mark.parametrize(("place", "target", "clock", "carrying_meds", "refusal"), [
    ("wall", "opposite", 995, False, "第二级台阶已经进水"),
    ("opposite", "wall", 995, False, "第二级台阶已经进水"),
    ("wall", "opposite", 994, True, "这筐药得用车"),
])
def test_blocked_passage_is_removed_from_connections_and_rejects_old_option(
    tidepost, place, target, clock, carrying_meds, refusal,
):
    engine, _ = tidepost
    world = engine.world_state
    world.state.update(location=place, clock=994)
    engine._store(world, engine.get_transcript_entries(), 0)
    old_crossing = option_id(engine, "move", target)

    world.state["clock"] = clock
    if carrying_meds:
        world._give("meds", "player")
    engine._store(world, engine.get_transcript_entries(), 0)
    blocked = engine.get_world_view()
    before = engine.snapshot_path.read_bytes()
    assert all(row["id"] != target for row in blocked["location"]["connections"])
    assert all(row["target_id"] != target for row in blocked["action_options"])
    with pytest.raises(TurnConflict, match="不可用"):
        engine.process_turn(action_id=old_crossing, expected_turn=0, request_id="blocked")
    assert engine.snapshot_path.read_bytes() == before

    ruling = world.apply({"action": "move", "destination": target}, "我走过旧石堤。")
    assert ruling["outcome"] == "blocked"
    assert refusal in ruling["beats"][0]
    assert (world.location, world.clock) == (place, clock)


def test_forged_cross_archive_and_stale_options_leave_no_dirty_write(tidepost):
    engine, model = tidepost
    move = option_id(engine, "move", "shed")
    before = engine.snapshot_path.read_bytes()
    foreign = GameEngine(str(engine.story_dir), llm=model, action_secret="fixture")
    foreign_move = option_id(foreign, "move", "shed")
    assert move != foreign_move
    for token in (foreign_move, "f" * len(move)):
        with pytest.raises(TurnConflict, match="不可用"):
            engine.process_turn(action_id=token, expected_turn=0, request_id="bad")
    with pytest.raises(ValueError, match="格式"):
        engine.process_turn("我去帆布棚。", action_id=move, expected_turn=0, request_id="bad")
    assert engine.snapshot_path.read_bytes() == before

    result = engine.process_turn(action_id=move, expected_turn=0, request_id="good")
    after = engine.snapshot_path.read_bytes()
    assert result["world_view"]["location"]["id"] == "shed"
    assert {"kind": "location", "op": "update", "id": "shed", "label": "移步至帆布棚"} in result["changes"]
    assert any(change["kind"] == "time" for change in result["changes"])
    assert all(change["kind"] != "npc" for change in result["changes"])
    assert result["trace"]["world_diff"]["npcs_entered"] == result["trace"]["world_diff"]["npcs_left"] == []
    for turn in (0, 1):
        with pytest.raises(TurnConflict):
            engine.process_turn(action_id=move, expected_turn=turn, request_id="stale")
    assert engine.snapshot_path.read_bytes() == after
    replay = engine.replay_turn(1)
    assert replay["trace"]["dm"]["intent_source"] == "rule"
    assert replay["trace"]["world_diff"]["location_to"] == "帆布棚"
    assert engine.snapshot_path.read_bytes() == after


def test_concurrent_action_retry_returns_one_response_and_identical_changes(tidepost):
    engine, model = tidepost
    other = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=model, action_secret="fixture")
    token = option_id(engine, "move", "shed")
    assert other.get_world_view() == engine.get_world_view()

    def submit(game):
        return game.process_turn(action_id=token, expected_turn=0, request_id="shared")

    with ThreadPoolExecutor(max_workers=2) as workers:
        a, b = workers.map(submit, (engine, other))

    assert a == b and a["changes"]
    assert engine.turn_counter == other.turn_counter == 1
    with pytest.raises(TurnConflict, match="其他行动"):
        engine.process_turn("我前往帆布棚。", expected_turn=0, request_id="shared")


def test_show_does_not_transfer_item_or_teach_its_hidden_identity(tidepost):
    engine, _ = tidepost
    world = engine.world_state
    world._give("mail", "player")
    before = world.player_view()
    engine._store(world, engine.get_transcript_entries(), 0)
    token = option_id(engine, "show", "mail")

    result = engine.process_turn(action_id=token, expected_turn=0, request_id="show")

    assert engine.world_state._holder("mail") == "player"
    assert result["world_view"]["inventory"] == before["inventory"]
    assert result["world_view"]["clues"] == before["clues"]
    assert "东西仍在你手里" in result["narration"]
    assert engine.world_state.state["memories"]["yu"][-1]["text"] == "来访者出示了防潮邮袋。"


def test_changes_keep_public_object_ids_and_stable_labels():
    before = {"time": "早潮", "location": {"id": "pier", "name": "栈桥"},
              "inventory": [{"id": "letter", "name": "纸信"}],
              "clues": [{"id": "whistle", "text": "听见短哨"}],
              "agreements": [{"id": "delivery", "text": "送信", "status": "已说定"}]}
    after = {**before, "inventory": [{"id": "receipt", "name": "回单"}],
             "clues": [{"id": "whistle", "text": "短哨来自东岸"}],
             "agreements": [{"id": "delivery", "text": "送信", "status": "已兑现"}]}
    assert player_changes(before, after, 0) == [
        {"kind": "inventory", "op": "add", "id": "receipt", "label": "回单"},
        {"kind": "inventory", "op": "remove", "id": "letter", "label": "纸信"},
        {"kind": "clue", "op": "update", "id": "whistle", "label": "短哨来自东岸"},
        {"kind": "agreement", "op": "update", "id": "delivery", "label": "约定：已兑现"},
    ]


def test_same_scene_npc_arrival_and_departure_are_reported():
    before = {"time": "早潮", "location": {"id": "pier", "name": "栈桥"},
              "inventory": [], "clues": [], "npcs": [{"id": "qiao", "name": "乔姐"}]}
    after = {**before, "npcs": [{"id": "tong", "name": "阿佟"}]}
    assert player_changes(before, after, 0) == [
        {"kind": "npc", "op": "add", "id": "tong", "label": "阿佟到场"},
        {"kind": "npc", "op": "remove", "id": "qiao", "label": "乔姐离开"},
    ]
    diff = world_diff(before, after, 0, [], [])
    assert diff["npcs_entered"] == ["阿佟"]
    assert diff["npcs_left"] == ["乔姐"]
