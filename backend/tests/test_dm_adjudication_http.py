"""Exercise unsupported but meaningful actions through the real turn endpoints."""
import json
from pathlib import Path
import shutil

import pytest

from llm_client import AdventureError


MASTER_QUESTION = "3号失踪客人林牧，就是3号车厢里的客人吗？"
DEBUG_HEADERS = {"X-Debug-Token": "adjudication-http-test"}


class RefereeStub:
    def __init__(self):
        self.proposal = "{}"
        self.prose = "你贴近包厢门。雨点还在窗上响。"
        self.calls = []

    def call(self, messages, model, *, response_format=None, **options):
        self.calls.append((response_format, messages))
        if response_format:
            if isinstance(self.proposal, AdventureError):
                raise self.proposal
            return self.proposal
        return next(self.prose) if not isinstance(self.prose, str) else self.prose

    @property
    def adjudications(self):
        return [json.loads(messages[-1]["content"]) for form, messages in self.calls if not form]


@pytest.fixture
def adventure_web(tmp_path, monkeypatch):
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-adjudication-archive-cookie")
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", DEBUG_HEADERS["X-Debug-Token"])
    monkeypatch.setenv("AIDND_TRACE_DETAILS", "1")
    import main

    bundled = Path(__file__).resolve().parents[1] / "data" / "stories"
    for story_id in ("blood_key", "ember_road"):
        target = tmp_path / story_id
        target.mkdir()
        for source in (bundled / story_id).glob("*.json"):
            shutil.copy(source, target)
    monkeypatch.setattr(main, "STORY_LIBRARY", tmp_path)
    monkeypatch.setattr(main, "STORY_DIR", tmp_path / "blood_key")
    monkeypatch.setattr(main, "_engines", {})
    return main


def open_adventure(main, story_id="blood_key"):
    client = main.app.test_client()
    response = client.post("/api/session/start", json={"story_id": story_id})
    assert response.status_code == 200, response.json
    engine = main._engine(main._story_catalog()[1][story_id], response.json["session_id"])
    model = RefereeStub()
    engine.registry.client = model
    return client, engine, model


def checkpoint(engine, **fields):
    world = engine.world_state
    world.state.update(fields)
    engine._store(world, engine.get_transcript_entries(), engine.turn_counter)


def world_fields(engine):
    return {key: value for key, value in engine.world_state.state.items() if key != "turn_log"}


def stream_events(response):
    assert response.status_code == 200
    assert response.mimetype == "text/event-stream"
    return [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines() if line.startswith("data: ")]


def debug_trace(client):
    response = client.get("/api/session/traces", headers=DEBUG_HEADERS)
    assert response.status_code == 200, response.json
    return response.json["traces"][-1]


@pytest.mark.parametrize(("words", "kind"), [
    (MASTER_QUESTION, "clarify"),
    ("把耳朵贴在门板上听外面动静", "observe"),
    ("我试着用手机拨110报警", "impossible"),
    ("大喊救命", "perform"),
    ("问老陈怎么回事", "absent_target"),
    ("我觉得凶手是赵明远，但还没证据", "reflect"),
])
def test_free_inputs_are_narrated_without_inventing_world_facts(adventure_web, words, kind):
    client, engine, _ = open_adventure(adventure_web)
    before = world_fields(engine)
    assert not engine.get_world_view()["npcs"]

    response = client.post("/api/turn", json={"player_text": words})

    assert response.status_code == 200, response.json
    assert response.json["turn_counter"] == 1
    assert response.json["turn_entries"][0]["text"] == words
    assert response.json["narration"]
    assert not response.json["npc_lines"]
    assert all(fragment not in response.json["narration"]
               for fragment in ("主持人未能理解", "这件事还没办成", "赵明远就是凶手"))
    trace = debug_trace(client)
    assert trace["dm"]["intent_source"] == "dm_adjudicate"
    assert trace["dm"]["adjudication_kind"] == kind
    assert not trace["world_diff"]["committed_facts"]
    after = world_fields(engine)
    elapsed = after["clock"] - before["clock"]
    assert elapsed in ((0, 1) if kind in {"observe", "impossible"} else (0,))
    assert after == {**before, "clock": before["clock"] + elapsed}


def test_master_question_is_grounded_clock_free_and_retryable(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    checkpoint(engine, clock=129)
    request = {"player_text": MASTER_QUESTION, "expected_turn": 0, "request_id": "think"}

    initial = stream_events(client.post("/api/turn/stream", json=request))
    assert initial[0]["type"] == "status"
    assert initial[-1]["type"] == "complete"
    assert not any(event["type"] == "error" for event in initial)
    complete = initial[-1]
    assert complete["world_view"]["minute"] == 129
    assert not complete["world_view"].get("deadline_choice")
    assert "三号包厢的客人不见了" in complete["narration"]
    assert not model.calls
    assert debug_trace(client)["world_diff"]["time_delta_min"] == 0

    archive_before = engine.snapshot_path.read_bytes()
    model_calls = len(model.calls)
    duplicate = stream_events(client.post("/api/turn/stream", json=request))
    assert duplicate[-1] == complete
    assert len(model.calls) == model_calls
    assert engine.snapshot_path.read_bytes() == archive_before
    reopened = client.post("/api/session/start", json={"dialogue_id": engine.session_id}).json
    assert reopened["entries"][-1]["text"] == complete["narration"]


def test_visible_context_and_sse_exclude_hidden_facts_and_invented_state(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    hidden_fact = engine.seed["facts"]["f_shen_film"]["text"]
    model.prose = f"{hidden_fact}你已经踹开3号包厢的门。"
    before = world_fields(engine)

    events = stream_events(client.post("/api/turn/stream", json={"player_text": "趴地上闻闻地毯"}))

    assert events[-1]["type"] == "complete"
    assert events[-1]["narration"]
    narration = json.dumps(events, ensure_ascii=False)
    assert all(leak not in narration for leak in (hidden_fact, "踹开"))
    assert model.adjudications
    context = json.dumps(model.adjudications[-1], ensure_ascii=False)
    assert "2号包厢" in context and "匿名信" in context
    assert all(secret not in context for secret in ("f_shen_film", "隧道尽头的证人", "沈微是林牧的妹妹"))
    assert {**world_fields(engine), "clock": before["clock"]} == before


def test_master_question_does_not_confirm_the_unproven_identity(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    model.prose = "林牧就是3号包厢的客人。你已经知道这点。"
    before = world_fields(engine)

    response = client.post("/api/turn", json={"player_text": MASTER_QUESTION})

    assert response.status_code == 200, response.json
    assert response.json["narration"]
    assert "林牧就是3号包厢的客人" not in response.json["narration"]
    assert world_fields(engine) == before


def test_master_question_can_confirm_identity_after_the_patrol_record(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    world = engine.world_state
    world.learn("f_patrol_0130", "player", "亲耳听过巡厢记录")
    engine._store(world, engine.get_transcript_entries(), engine.turn_counter)

    response = client.post("/api/turn", json={"player_text": MASTER_QUESTION})

    assert response.status_code == 200, response.json
    assert "林牧就是住在三号包厢的客人" in response.json["narration"]
    assert not model.calls
    assert debug_trace(client)["world_diff"]["time_delta_min"] == 0


def test_master_question_connects_the_letter_to_the_photo_without_confirming_identity(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    world = engine.world_state
    world.learn("f_letter_linmu", "player", "读过匿名信")
    engine._store(world, engine.get_transcript_entries(), engine.turn_counter)

    response = client.post("/api/turn", json={"player_text": MASTER_QUESTION})

    assert response.status_code == 200, response.json
    assert "合影背后只有一个「林」字" in response.json["narration"]
    assert "还对不上一个全名" in response.json["narration"]
    assert not model.calls
    assert debug_trace(client)["world_diff"]["time_delta_min"] == 0


def test_no_effect_improvise_proposal_still_gets_a_scene_response(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    model.proposal = '{"action":"improvise"}'
    before = world_fields(engine)

    response = client.post("/api/turn", json={"player_text": "我用指尖捏捏铺位的木沿"})

    assert response.status_code == 200, response.json
    assert response.json["narration"]
    assert debug_trace(client)["dm"]["intent_source"] == "dm_adjudicate"
    assert {**world_fields(engine), "clock": before["clock"]} == before


@pytest.mark.parametrize(("story_id", "fields", "words", "signed_target"), [
    ("blood_key", {"clock": 130}, "我把灯打灭趁乱跑", "comply"),
    ("ember_road", {"location": "bridge"}, "捡起石头砸过去", "ash_wolf"),
])
def test_off_menu_moves_preserve_the_frozen_stage_and_signed_rules(
    adventure_web, story_id, fields, words, signed_target,
):
    client, engine, model = open_adventure(adventure_web, story_id)
    checkpoint(engine, **fields)
    if story_id == "ember_road":
        assert client.post("/api/turn", json={"player_text": "攻击灰脊狼"}).status_code == 200
        assert engine.get_world_view()["combat"]["encounter"]["id"] == "ash_wolf"
    else:
        assert engine.get_world_view()["deadline_choice"]
    before = world_fields(engine)

    response = client.post("/api/turn", json={"player_text": words})

    assert response.status_code == 200, response.json
    assert response.json["narration"]
    assert debug_trace(client)["dm"]["intent_source"] == "dm_adjudicate"
    assert world_fields(engine) == before
    current = response.json["world_view"]
    option = next(item for item in current["action_options"] if item["target_id"] == signed_target)
    model_calls = len(model.calls)
    signed = client.post("/api/turn", json={
        "action_id": option["id"], "session_id": engine.session_id,
        "expected_turn": response.json["turn_counter"], "request_id": "signed",
    })
    assert signed.status_code == 200, signed.json
    assert len(model.calls) == model_calls
    if story_id == "blood_key":
        assert signed.json["world_view"]["finished"]
        assert signed.json["world_view"]["minute"] == 130
    else:
        assert signed.json["world_view"]["combat"]["encounter"] is None
        assert signed.json["world_view"]["minute"] == before["clock"] + 1


@pytest.mark.parametrize("junk", ["////", "asdfghjkl", "asdfjkl", "；；；；lkjh / asdfjkl", "123456789", "  "])
def test_obvious_keyboard_noise_responds_without_a_model_or_clock_cost(adventure_web, junk):
    client, engine, model = open_adventure(adventure_web)
    before = world_fields(engine)

    response = client.post("/api/turn", json={"player_text": junk})

    assert response.status_code == 200, response.json
    assert world_fields(engine) == before
    assert not model.calls
    assert not response.json["narration"]
    nudge = response.json["turn_entries"][-1]
    assert nudge["kind"] == "system"
    assert "换个说法" in nudge["text"]
    assert debug_trace(client)["dm"]["intent_source"] == "gibberish"


@pytest.mark.parametrize("word", ["嗯", "看", "听", "走", "黛薇", "怕", "喊", "listen"])
def test_short_meaningful_input_is_not_keyboard_noise(adventure_web, word):
    client, _, _ = open_adventure(adventure_web)

    response = client.post("/api/turn", json={"player_text": word})

    assert response.status_code == 200, response.json
    assert response.json["narration"]
    assert debug_trace(client)["dm"]["intent_source"] == "dm_adjudicate"


def test_real_provider_failure_preserves_existing_retry_semantics(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    model.proposal = AdventureError("模型服务正在限流，请稍后重试。")
    before = engine.snapshot_path.read_bytes()

    response = client.post("/api/turn", json={"player_text": "我要向窗外探身确认隧道还有多远。"})

    assert response.status_code == 503
    assert response.json["error"] == "模型服务正在限流，请稍后重试。"
    assert engine.snapshot_path.read_bytes() == before


def test_invalid_provider_output_is_a_scene_turn_not_a_service_error(adventure_web):
    from llm_client import ModelOutputError

    client, _, model = open_adventure(adventure_web)
    model.proposal = ModelOutputError("模型没有返回可用内容。")

    response = client.post("/api/turn", json={"player_text": "大喊救命"})

    assert response.status_code == 200, response.json
    assert response.json["narration"]
    assert debug_trace(client)["dm"]["intent_source"] == "dm_adjudicate"


def test_model_retry_accepts_valid_prose_and_keeps_rejected_prose_out_of_sse(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    model.prose = iter((
        "车厢在行驶，你伸手去抓窗框。真相渐渐浮出水面。",
        "雨点砸在车窗上。你探出手去攀，湿滑的窗沿托不住你的指尖。指尖缩回去时，指节还发凉。",
    ))
    before = world_fields(engine)
    events = stream_events(client.post("/api/turn/stream", json={"player_text": "从窗户爬到车顶上去"}))
    assert events[-1]["type"] == "complete"
    assert events[-1]["narration"].startswith("雨点砸在车窗上。")
    assert "在行驶" not in json.dumps(events, ensure_ascii=False)
    trace = debug_trace(client)["dm"]
    assert trace["adjudication_source"] == "model" and trace["adjudication_attempts"] == 2
    assert len(trace["adjudication_rejections"]) == 1
    assert model.adjudications[1]["上次未采用的原因"]
    assert world_fields(engine) == before


@pytest.mark.parametrize(("words", "expected"), [
    ("吞钥匙", "吞钥匙"),
    ("我要见律师", "律师"),
    ("举起双手慢慢跪下", "屈膝"),
])
def test_deadline_fallback_reacts_to_each_unsettled_gesture(adventure_web, words, expected):
    client, engine, model = open_adventure(adventure_web)
    checkpoint(engine, clock=130)
    model.prose = "不完整"
    before = world_fields(engine)
    response = client.post("/api/turn", json={"player_text": words})
    assert response.status_code == 200, response.json
    assert expected in response.json["narration"] and "警长" in response.json["narration"]
    assert debug_trace(client)["dm"]["adjudication_source"] == "fallback"
    assert world_fields(engine) == before


def test_observation_with_a_question_uses_the_physical_action(adventure_web):
    client, _, model = open_adventure(adventure_web)
    model.prose = iter((
        "你用舌尖碰了碰钥匙，尝到铁锈味。齿槽里的血已然凝固。",
        "你的舌尖刚触到钥匙，就尝到了铁锈味。窗上的雨还在响。",
    ))
    response = client.post("/api/turn", json={"player_text": "用舌头尝一下钥匙上的血是不是新鲜的？"})
    assert response.status_code == 200, response.json
    assert "舌尖" in response.json["narration"]
    assert debug_trace(client)["dm"]["adjudication_kind"] == "observe"
    assert debug_trace(client)["dm"]["adjudication_attempts"] == 2
    assert "凝固" not in response.json["narration"]


def test_cannot_narrate_a_swallowed_key_that_the_world_still_marks_held(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    checkpoint(engine, location="corridor")
    before = world_fields(engine)
    model.prose = iter((
        "你把钥匙塞向嘴边，钥匙卡在了咽喉处。老陈冲你喊了一声。",
        "你把钥匙举到嘴边，老陈一抬手拦住你。那把钥匙还硌在你的掌心。",
    ))
    response = client.post("/api/turn", json={"player_text": "我把带血的钥匙一口吞了下去"})
    assert response.status_code == 200, response.json
    assert "咽喉" not in response.json["narration"]
    assert "还硌在你的掌心" in response.json["narration"]
    assert debug_trace(client)["dm"]["adjudication_attempts"] == 2
    assert world_fields(engine) == before


def test_carpet_texture_does_not_add_a_link_to_the_footprints(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    checkpoint(engine, location="corridor")
    before = world_fields(engine)
    model.prose = iter((
        "你掀起地毯的边角。地板的磨痕与地毯上的鞋印方向一致。",
        "你掀起地毯一角，粗糙的纤维擦过指尖。暗红应急灯的光透下来，下面辨不出新痕迹。",
    ))
    response = client.post("/api/turn", json={"player_text": "掀开地毯看看下面"})
    assert response.status_code == 200
    assert "方向一致" not in response.json["narration"]
    assert debug_trace(client)["dm"]["adjudication_attempts"] == 2
    assert world_fields(engine) == before


def test_game_interface_question_uses_system_entry(adventure_web):
    client, engine, model = open_adventure(adventure_web)
    before = world_fields(engine)
    events = stream_events(client.post("/api/turn/stream", json={"player_text": "存档在哪？"}))
    assert events[-1]["type"] == "complete"
    entry = events[-1]["turn_entries"][-1]
    assert entry["kind"] == "system" and "自动保存" in entry["text"]
    assert not any(event["type"] == "narration" for event in events)
    assert not model.calls and world_fields(engine) == before


def test_missing_item_cannot_be_used_even_after_the_model_says_it_is_missing(adventure_web):
    client, engine, model = open_adventure(adventure_web, "ember_road")
    checkpoint(engine, location="bridge")
    model.prose = "你没有干粮。你掰下这块干粮，朝灰脊狼扔出去。"
    before = world_fields(engine)
    response = client.post("/api/turn", json={"player_text": "掰一块干粮扔给桥上的狼"})
    assert response.status_code == 200, response.json
    assert "掰一块干粮" in response.json["narration"]
    assert "身上没有干粮" in response.json["narration"]
    assert "溪水" in response.json["narration"]
    assert debug_trace(client)["dm"]["adjudication_source"] == "fallback"
    assert world_fields(engine) == before
