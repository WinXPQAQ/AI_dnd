"""Exercise server invariants with model decisions supplied by the tests."""
import json
from pathlib import Path
from shutil import copytree

import pytest

from game_engine import GameEngine, TurnConflict
from open_focus import answer_excerpts
from open_intent import PlayerIntent, direct_plan
from open_world import OpenWorld, RulingError


STORIES = Path(__file__).resolve().parents[1] / "data" / "stories"


SEED = json.loads((STORIES / "blood_key_open" / "story_seed.json").read_text())


def tool(name, /, **args):
    return {"tool": name, "args": args}


def new_world():
    return OpenWorld.new(SEED, {"name": "周沉"})


def test_player_focus_binds_only_visible_targets_and_preserves_the_requested_effect():
    world = new_world()
    world.apply("player", tool("move", to="sleeper"))
    show = PlayerIntent.parse("把钥匙给老陈看")
    assert show.clause_for(world, tool("transfer", item="blood_key", to="chen")) is None
    assert show.clause_for(world, tool("show", item="blood_key", to="chen")) == 0
    smoke = PlayerIntent.parse("递给老陈一根烟")
    assert smoke.clause_for(world, tool("show", item="cigarettes", to="chen")) == 0
    assert smoke.clause_for(world, tool("transfer", item="cigarettes", to="chen")) == 0
    rest = PlayerIntent.parse("走到角落丢下钥匙")
    assert rest.clause_for(world, tool("move", to="vestibule")) is None
    local = tool("drop", item="blood_key", where="餐车过道")
    assert rest.clause_for(world, local) == 0 and local["args"]["where"] == "角落"

    brief = PlayerIntent.parse("把它丢下")
    props = {"items": ["blood_key", "ticket", "film_can"]}
    assert brief.clause_for(world, tool("drop", item="blood_key"), focus=props) is None
    assert set(brief.clarification_candidates) == {"带血的黄铜钥匙", "704 次车票"}
    assert brief.clause_for(world, tool("drop"), focus={"items": ["film_can"]}) is None
    assert not brief.clarification_candidates
    selected = tool("drop")
    assert brief.clause_for(world, selected, focus={"items": ["blood_key"]}) == 0
    assert selected["args"] == {"item": "blood_key"}
    assert brief.clause_for(world, tool("drop", item="ticket"), focus={"items": ["blood_key"]}) is None

    world.apply("player", tool("unlock", passage="cabin_3", key="blood_key"))
    world.apply("player", tool("open", passage="cabin_3"))
    world.apply("player", tool("move", to="cabin_3"))
    world.apply("player", tool("inspect", search="床底"))
    query = PlayerIntent.parse("样品药箱内是什么？")
    assert query.clause_for(world, tool("inspect", search="整个房间")) is None
    assert query.clause_for(world, tool("inspect", item="medicine_case")) == 0
    assert query.clause_for(world, tool("inspect", within="medicine_case")) == 0
    assert world.state["items"]["note_pieces"]["hidden"]
    contents = PlayerIntent.parse("打开看看")
    focus = {"items": ["medicine_case"]}
    assert contents.clause_for(world, tool("open", passage="sleeper_cabin_3"), focus=focus) is None
    read_case = tool("inspect")
    assert contents.clause_for(world, read_case, focus=focus) == 0
    assert read_case["args"] == {"item": "medicine_case"}

    # Self-hidden item can be retrieved directly by locative phrase; third-party hidden items remain blocked.
    world.apply("player", tool("hide", item="blood_key", where="左边窗帘后面"))
    retrieve = PlayerIntent.parse("从左边窗帘后面把钥匙拿回来")
    take_key = tool("take")
    assert retrieve.clause_for(world, take_key, focus={"items": []}) == 0 and take_key["args"]["item"] == "blood_key"
    world.apply("player", take_key)
    assert world.state["items"]["blood_key"]["holder"] == "player"
    with pytest.raises(RulingError, match="藏处"):
        world.apply("player", tool("take", item="note_pieces"))
    from open_intent import wait_until
    assert wait_until(world, "不开门也不理会，继续一直睡到02:10铁警上车") == 130


def test_player_travels_only_to_the_near_side_of_a_locked_passage(engine):
    world = new_world()
    world.state["passages"]["sleeper_cabin_2"]["minutes"] = 2
    plan, = direct_plan(world, "去3号看看")
    before = world.clock
    outcome = world.apply("player", plan)
    assert world.clock == before + 2 and world.location == "sleeper"
    assert "你走到7 号软卧走廊" in outcome.text
    assert "3 号包厢门锁着" in outcome.text
    assert any("你停在门外" in note["text"] for note in world.knows("player"))
    at_door = world.to_dict()
    with pytest.raises(RulingError, match="锁着"):
        world.apply("player", plan)
    assert world.to_dict() == at_door

    model = engine.registry.client
    model.tools = [tool("move", to="cabin_3"), tool("drop", item="blood_key"),
                   tool("speak", to="chen", text="老陈，你过来。")]
    turn = engine.process_turn("先去3号包厢，再把钥匙丢在地上。我喊老陈：你过来。", include_details=True)
    calls = turn["trace"]["dm"]["tool_calls"]
    assert [(call["tool"], call["ok"]) for call in calls] == [("move", True), ("drop", False), ("speak", True)]
    assert engine.world_state.location == "sleeper"
    assert engine.world_state.state["items"]["blood_key"]["holder"] == "player"

    # Reporting a knock during a conversation must not create a witnessed knock.
    model.tools = [tool("knock", passage="cabin_3")]
    engine.process_turn("这么说一点半你看见他敲3号包厢的门？")
    notes = engine.world_state.state["observations"]
    assert notes[-1]["kind"] == "speech" and notes[-1]["addressed_to"] == "chen"
    assert not any(row["kind"] == "knock" for row in notes)


def test_lock_uses_live_custody():
    world = new_world()
    world.apply("player", tool("move", to="sleeper"))
    with pytest.raises(RulingError, match="3 号包厢门"):
        world.apply("player", tool("move", to="cabin_3"))
    world.apply("player", tool("transfer", item="blood_key", to="chen", method="plant"))
    assert "blood_key" not in world.visible_items("chen")
    assert not any(item["id"] == "blood_key" for item in world.player_view()["inventory"])
    concealed = world.to_dict()
    for method in ("search_person", "stealth"):
        with pytest.raises(RulingError):
            world.apply("player", tool("take", item="blood_key", method=method))
    assert world.to_dict() == concealed
    with pytest.raises(RulingError, match="没有能"):
        world.apply("player", tool("unlock", passage="sleeper_cabin_3", key="blood_key"))

    world.apply("chen", tool("inspect", search="衣袋", target="chen"))
    found = world.to_dict()
    with pytest.raises(RulingError):
        world.apply("player", tool("take", item="blood_key", method="search_person"))
    assert world.to_dict() == found
    world.apply("chen", tool("unlock", passage="sleeper_cabin_3", key="blood_key"))
    with pytest.raises(RulingError, match="3 号包厢门"):
        world.apply("player", tool("move", to="cabin_3"))
    world.apply("chen", tool("open", passage="sleeper_cabin_3"))
    world.apply("player", tool("move", to="cabin_3"))
    assert world.state["items"]["blood_key"]["holder"] == "chen"
    assert world.player_view()["location"]["id"] == "cabin_3"


def test_off_book_role_does_not_know_private_evidence():
    world = new_world()
    world.apply("player", tool("move", to="sleeper"))
    world.apply("player", tool("knock", passage="cabin_8"))
    before = world.to_dict()
    with pytest.raises(RulingError):
        world.apply("player", tool("create_npc", npc="remote_lead", name="路云", role="列车长",
                                   goal="找工作人员。", place="cabin_8"))
    assert world.to_dict() == before
    world.apply("player", tool("create_location", place="staff_desk", name="乘务值班台",
                               scene="长椅边堆着报纸。", kind="乘务区"))
    world.apply("player", tool("move", to="staff_desk"))
    world.apply("player", tool("create_npc", npc="shift_lead", name="秦云", role="列车长", goal="先安抚旅客。"))
    world.apply("player", tool("create_npc", npc="guest", name="林明", role="晚归旅客", goal="想找一件外套。"))
    with pytest.raises(RulingError, match="已经有了"):
        world.apply("player", tool("create_npc", npc="another_lead", name="乐敏", role="列车长", goal="找值班人。"))
    assert not world.knows("guest")
    assert "planted" not in {row["fact"] for row in world.knows("shift_lead")}
    with pytest.raises(RulingError, match="没有亲历"):
        world.apply("guest", tool("speak", text="钥匙是赵塞的。", facts=["planted"]))
    world.apply("shift_lead", tool("follow", target="player"))
    world.apply("player", tool("move", to="sleeper"))
    assert world.position("shift_lead") == "sleeper"
    assert world.position("guest") == "staff_desk"
    public = world.player_view()
    assert next(npc for npc in public["npcs"] if npc["id"] == "shift_lead")["status"] == "同行中"
    assert "staff_desk" in {place["id"] for place in public["discovered_locations"]}
    assert "persona" not in json.dumps(public)

    for item, name in (("other_letter", "匿名信"), ("blood_key", "小铜片")):
        before = world.to_dict()
        with pytest.raises(RulingError):
            world.apply("player", tool("create_item", item=item, name=name, state="写着：我承认是我害了林牧。"))
        assert world.to_dict() == before
    forged = "我承认是我害了林牧"
    world.apply("player", tool("create_item", item="scrap", name="一张纸", state=forged))
    world.apply("player", tool("take", item="scrap"))
    result = world.apply("player", tool("inspect", item="scrap"))
    assert "来历未核实" in result.text
    note = world.state["observations"][-1]
    assert note["unverified"] and note["fact"] is None
    world = OpenWorld.from_dict(world.to_dict(), SEED, {"name": "周沉"})
    projected = world.player_view()
    recalled = answer_excerpts(world, "是什么新线索", "clues", [note["id"]], projected["inventory"])
    assert forged not in json.dumps((projected, recalled, world.actor_context("player")), ensure_ascii=False)


def test_item_condition_survives_custody_changes_and_controls_registration():
    world = new_world()
    world.apply("player", tool("alter_item", item="ticket", state="撕成碎片，字迹已无法辨认"))
    world.apply("player", tool("drop", item="ticket", where="角落"))
    assert world.state["items"]["ticket"]["placement"] == "角落"
    world = OpenWorld.from_dict(world.to_dict(), SEED, {"name": "周沉"})
    world.apply("player", tool("take", item="ticket"))
    world.apply("player", tool("hide", item="ticket", where="枕头底下"))
    world.apply("player", tool("inspect", search="枕头底下"))
    world.apply("player", tool("take", item="ticket"))
    world.advance(130 - world.clock)
    world.apply("player", tool("transfer", item="ticket", to="cop"))
    world.apply("cop", tool("transfer", item="ticket", to="player"))
    shown = world.apply("player", tool("show", item="ticket", to="cop"))
    assert "无法核验" in shown.text
    assert "无法辨认" in world.apply("player", tool("inspect", item="ticket")).text
    with pytest.raises(RulingError, match="核验"):
        world.apply("cop", tool("register", target="player"))
    assert "player" not in world.state["boarding"].get("registered", [])

    intact = new_world()
    intact.advance(130 - intact.clock)
    intact.apply("player", tool("show", item="ticket", to="cop"))
    assert "player" in intact.state["boarding"]["registered"]


def test_ending_keeps_witnessed_custody_and_departure_without_unseen_updates():
    world = new_world()
    world.apply("player", tool("move", to="sleeper"))
    world.apply("player", tool("transfer", item="blood_key", to="chen"))
    world.apply("chen", tool("move", to="vestibule"))
    world.advance(5)
    world.apply("chen", tool("transfer", item="blood_key", to="shen"))
    assert world.state["items"]["blood_key"]["holder"] == "shen"

    snapshot = world.to_dict()
    for note in snapshot["observations"]:
        note.pop("holdings", None)
    legacy = OpenWorld.from_dict(snapshot, SEED, {"name": "周沉"})
    ending = world.finish()
    assert legacy.finish() == ending
    assert "你最后确认时，带血的黄铜钥匙在老陈手中。" in ending["text"]
    assert "你见到老陈离开" in ending["text"]
    assert all(secret not in ending["text"] for secret in ("沈微", "餐车过道", "胶卷"))
    reloaded = OpenWorld.from_dict(world.to_dict(), SEED, {"name": "周沉"})
    assert reloaded.finish() == ending


class Model:
    def __init__(self):
        self.tools = []
        self.npc_tools = {}

    def call(self, messages, model=None, **options):
        payload = json.loads(messages[-1]["content"])
        if payload["phase"] == "plan":
            return json.dumps({"focus": [], "tools": self.tools}, ensure_ascii=False)
        if payload["phase"] == "npc":
            return json.dumps({"tools": self.npc_tools.get(payload["actor"], [])}, ensure_ascii=False)
        return json.dumps({"text": "眼前的应急灯照在铺位上。"}, ensure_ascii=False)


@pytest.fixture
def engine(tmp_path):
    copytree(STORIES / "blood_key_open", tmp_path / "play")
    return GameEngine(str(tmp_path / "play"), llm=Model(), action_secret="test")


def test_retry_refresh_and_dry_run_do_not_duplicate_entities(engine):
    model = engine.registry.client
    model.tools = [
        tool("create_location", place="alcove", name="过道凹处", scene="栏杆有些凉。"),
        tool("move", to="alcove"),
        tool("create_npc", npc="guest", name="杨胜", role="普通旅客", goal="给家人找水。"),
    ]
    model.npc_tools["guest"] = [tool("follow", target="player")]
    text = "我走到过道附近，找一位旅客。"
    result = engine.process_turn(text, request_id="r-1", expected_turn=0)
    assert result["world_view"]["minute"] == 101
    assert result["trace"]["npc_actions"][0]["decision"] == "act"
    snapshot = engine.snapshot_path.read_bytes()
    restarted = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=Model())
    assert restarted.get_world_view() == result["world_view"]
    assert restarted.process_turn(text, request_id="r-1", expected_turn=0)["world_view"] == result["world_view"]
    assert engine.replay_turn(1)["dry_run"]
    assert engine.snapshot_path.read_bytes() == snapshot
    with pytest.raises(TurnConflict):
        restarted.process_turn("再看看。", expected_turn=0)

    # A stale confirmation must not irreversibly close a live save.
    restarted.process_turn("结束吧")
    restarted.process_turn("我身上有什么？")
    assert not restarted.process_turn("确认")["world_view"]["finished"]
    restarted.process_turn("结束吧")
    resumed = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=Model())
    final = resumed.process_turn("确认", request_id="finish", expected_turn=5)
    assert final["turn_entries"][-1]["kind"] == "dm"
    assert final["narration"] == final["world_view"]["ending"]["text"]
    assert resumed.process_turn("确认", request_id="finish", expected_turn=5)["narration"] == final["narration"]


def test_offstage_npc_action_and_time_event_keep_private_state(engine):
    model = engine.registry.client
    model.tools = [tool("close", passage="cabin_2"), tool("lock", passage="cabin_2")]
    engine.process_turn("关门，从里面扣上门闩。")
    model.tools = [tool("wait", minutes=30)]
    model.npc_tools["shen"] = [tool("hide", item="film_can", where="凳下")]
    result = engine.process_turn("在包厢里等半小时。", include_details=True)
    assert result["world_view"]["minute"] == 130 and not result["world_view"]["finished"]
    assert engine.world_state.state["items"]["film_can"]["holder"] == "vestibule"
    assert "胶卷" not in json.dumps(result, ensure_ascii=False)
    assert engine.world_state.state["fired_events"] == ["cop"]
    assert engine.world_state.state["boarding"]["contact"] == "cabin_2"
    assert engine.world_state.position("cop") == "sleeper"
    assert engine.world_state.state["passages"]["sleeper_cabin_2"]["locked"]
    assert any("铁警登车" in entry["text"] for entry in result["turn_entries"])
    model.tools = [tool("wait", minutes=10)]
    engine.process_turn("再等十分钟。")
    assert engine.world_state.state["fired_events"] == ["cop"]

    persistent = GameEngine(str(engine.story_dir), conversation_id="keep-sleeping", llm=Model())
    persistent.process_turn("关门，从里面扣上门闩。")
    first = persistent.process_turn("睡到铁警上车。")
    assert first["world_view"]["minute"] == 110
    resumed = GameEngine(str(persistent.story_dir), conversation_id=persistent.session_id, llm=Model())
    final = resumed.process_turn("不开门也不理会，继续一直睡到02:10。", include_details=True)
    assert final["world_view"]["minute"] == 130
    assert any("敲" in entry["text"] for entry in final["turn_entries"] if entry["kind"] == "dm")
    assert any("铁警登车" in entry["text"] for entry in final["turn_entries"])
    assert resumed.world_state.state["passages"]["sleeper_cabin_2"]["locked"]


def test_misfiled_search_location_settles_with_narration_at_an_agenda_tick(engine):
    engine.process_turn("等两分钟。")
    model = engine.registry.client
    model.tools = [tool("inspect", search="搜查", target="床底")]
    result = engine.process_turn("翻床底。", include_details=True)
    assert result["world_view"]["minute"] == 105
    call, = result["trace"]["dm"]["tool_calls"]
    assert call["tool"] == "inspect" and call["ok"]
    assert not result["trace"]["npc_actions"]
    budget = result["trace"]["budget"]
    assert budget["used"] == budget["limit"] == 3 and not budget["degraded"]
    assert [attempt["phase"] for attempt in budget["attempts"]] == ["plan", "npc", "narrate"]
    assert "shen" not in json.dumps(budget)


def test_complete_and_reload_share_public_ledger_and_debug_uses_auth(tmp_path, monkeypatch):
    import main

    for name in ("blood_key", "blood_key_open"):
        copytree(STORIES / name, tmp_path / name, ignore=lambda _, names: [
            name for name in names if not name.endswith(".json") or name.startswith(".")
        ])
    monkeypatch.setattr(main, "STORY_LIBRARY", tmp_path)
    monkeypatch.setattr(main, "STORY_DIR", tmp_path / "blood_key")
    monkeypatch.setattr(main, "_engines", {})
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", "director-test")
    client = main.app.test_client()
    assert {item["id"]: item["engine"] for item in client.get("/api/stories").json["stories"]} == {
        "blood_key": "scenario_world", "blood_key_open": "open_trpg",
    }
    old = client.post("/api/session/start", json={"story_id": "blood_key"}).json
    archive = main._engine(main.Story.load(tmp_path / "blood_key"), old["session_id"]).snapshot_path
    old_bytes = archive.read_bytes()
    session = client.post("/api/session/start", json={"story_id": "blood_key_open"}).json
    assert session["world_view"]["mode"] == "open_trpg" and "action_options" not in session["world_view"]
    game = main._engine(main.Story.load(tmp_path / "blood_key_open"), session["session_id"])
    game.registry.client = Model()
    response = client.post("/api/turn/stream", json={"player_text": "我想起了什么？", "expected_turn": 0})
    events = [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines() if line.startswith("data: ")]
    assert [event["type"] for event in events] == ["status", "narration", "complete"]
    complete = events[-1]
    assert complete["world_view"]["minute"] == 100
    assert "trace" not in complete and not any(row["kind"] == "time" for row in complete["changes"])
    assert client.get("/api/session").json["world_view"] == complete["world_view"]
    endpoint = f"/api/dev/sessions/{session['session_id']}/turns/1/trace"
    assert client.get(endpoint).status_code == 401
    debug = client.get(endpoint, headers={"X-Debug-Token": "director-test"}).json
    assert debug["dm"]["tool_calls"] == []
    assert debug["clock_delta"]["minutes"] == 0 and not debug["npc_actions"]
    assert client.post("/api/session/start", json={"dialogue_id": old["session_id"]}).json["world_view"] == old["world_view"]
    assert archive.read_bytes() == old_bytes


def test_free_physical_attempt_narrates_blocked_feedback_without_changing_world(engine):
    import open_trpg

    assert "JSON" in open_trpg.RECALL and "JSON" in open_trpg.QUOTE
    model = engine.registry.client
    captured = []

    def fake_call(messages, model=None, **options):
        payload = json.loads(messages[-1]["content"])
        captured.append(payload)
        if payload["phase"] == "plan":
            return json.dumps({"focus": [], "tools": [tool("inspect")]}, ensure_ascii=False)
        if payload["phase"] == "narrate":
            if payload.get("verified_effects"):
                return json.dumps({"text": "你走进了3号包厢，玻璃裂开了。"}, ensure_ascii=False)
            if "打碎" in payload["player_text"]:
                return json.dumps({"text": "车窗玻璃应声碎裂，你跳出车外。"}, ensure_ascii=False)
            return json.dumps({"text": "你抬肘撞向车窗，封闭固定的厚玻璃纹丝不动，反倒震得手臂发麻。"}, ensure_ascii=False)
        return json.dumps({"tools": []}, ensure_ascii=False)

    model.call = fake_call
    before = engine.get_world_view()
    first = engine.process_turn("我先试试用手肘猛烈的敲击窗户", include_details=True)
    dm_line = next(e["text"] for e in first["turn_entries"] if e["kind"] == "dm")
    assert "你想具体怎么做" not in dm_line
    assert "厚玻璃纹丝不动" in dm_line
    assert any(p.get("phase") == "narrate" and p.get("action_effect") == "no_state_change" for p in captured)
    assert first["world_view"]["location"] == before["location"]
    assert first["world_view"]["minute"] == before["minute"]

    second = engine.process_turn("我要打碎窗户", include_details=True)
    dm_line_2 = next(e["text"] for e in second["turn_entries"] if e["kind"] == "dm")
    assert "碎裂" not in dm_line_2 and "跳出车外" not in dm_line_2 and "你想具体怎么做" not in dm_line_2

    # A committed partial move cannot authorize a claimed entry or breach.
    partial = engine.process_turn("去3号看看")
    assert partial["world_view"]["location"]["id"] == "sleeper"
    assert "门锁着" in partial["narration"] and "裂开" not in partial["narration"]
