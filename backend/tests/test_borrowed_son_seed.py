"""Schema, progression, and 6-ending verification for Story 3: 《借来的儿子》 (borrowed_son)."""
import json
from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine, TurnConflict
from llm_client import AdventureError
from scenario_world import ScenarioWorld


STORY_DIR = Path(__file__).resolve().parents[1] / "data" / "stories" / "borrowed_son"


class NoStoryModel:
    def call(self, *args, **kwargs):
        pytest.fail("Scripted borrowed_son route should resolve without an LLM call")

    call_stream = call


class ProbeModel:
    def __init__(self, passed, *, responded=True):
        self.passed = passed
        self.responded = responded
        self.prompts = []

    def call(self, messages, model, *, response_format, **options):
        assert response_format == {"type": "json_object"}
        payload = json.loads(messages[-1]["content"])
        self.prompts.append(payload)
        checks = {key: key in self.passed for key in payload["判定项"]}
        return json.dumps({"responded": self.responded, "checks": checks})


PROBE_PASS = ("consistent", "grounded")


def answer(engine, words, passed=PROBE_PASS, **turn_options):
    assert engine.get_world_view()["probe"]
    assert engine.get_world_view()["action_options"] == []
    previous = engine.registry.client
    engine.registry.client = ProbeModel(passed)
    try:
        return engine.process_turn(words, include_details=True, **turn_options)
    finally:
        engine.registry.client = previous


@pytest.fixture
def island(tmp_path):
    for path in STORY_DIR.glob("*.json"):
        copy2(path, tmp_path)
    return GameEngine(str(tmp_path), llm=NoStoryModel(), action_secret="borrowed-son-test")


def choose(engine, kind, target):
    option = next(
        row for row in engine.get_world_view()["action_options"]
        if row["kind"] == kind and row["target_id"] == target
    )
    turn = engine.turn_counter
    result = engine.process_turn(
        action_id=option["id"],
        expected_turn=turn,
        request_id=f"borrowed-son-{turn}",
        include_details=True,
    )
    assert result["trace"]["world_diff"]["rejected_actions"] == []
    return result


def test_borrowed_son_seed_schema_and_referential_integrity():
    seed = json.loads((STORY_DIR / "story_seed.json").read_text(encoding="utf-8"))
    pc = json.loads((STORY_DIR / "pc_xu_wang.json").read_text(encoding="utf-8"))

    assert seed["world_meta"]["campaign_id"] == "borrowed_son"
    assert seed["world_meta"]["title"] == "借来的儿子"
    assert seed["world_meta"]["reader"]["theme"] == "typhoon_noon"
    assert seed["world_meta"]["reader"]["notebook_title"] == "档案"

    # 7 fixed-ID dossier entries for M1 sidebar card
    assert [row["id"] for row in seed["dossier"]] == ["d1", "d2", "d3", "d4", "d5", "d6", "d7"]
    assert all(row["text"].strip() for row in seed["dossier"])

    # Typhoon signal schedule aligns with frontend contract (omitted before 14:50 / 890)
    assert seed["scenario"]["start"] == 880
    assert seed["scenario"]["deadline"] == 1080
    assert seed["scenario"]["typhoon_signals"] == [
        {"at": 890, "signal": 1},
        {"at": 940, "signal": 3},
        {"at": 1065, "signal": 8},
    ]

    # Suspicion metadata: omitted/false for mother & wang, true for the 4 islanders
    assert seed["npcs"]["mother"]["suspicion_track"] is False
    assert seed["npcs"]["wang"]["suspicion_track"] is False
    for npc_id in ("lang", "azhen", "caibo", "zhong"):
        assert seed["npcs"][npc_id]["suspicion_track"] is True

    # Location graph & passages integrity
    locations = set(seed["locations"])
    assert locations == {"ferry", "pier", "arcade", "shop", "hall", "upstairs", "temple", "breakwater", "shrine"}
    for loc_id, loc in seed["locations"].items():
        for dst in loc["connections"]:
            assert dst in locations, f"{loc_id} connects to unknown {dst}"
    for passage in seed["passages"]:
        a, b = passage["ends"]
        assert a in locations and b in locations

    # All 5 typhoon events have signals for every location + en_route
    events = seed["scenario"]["events"]
    assert [(ev["id"], ev["at"]) for ev in events] == [
        ("signal_1", 890),
        ("signal_3", 940),
        ("fleet_home", 1000),
        ("signal_8_warn", 1040),
        ("clan_bell", 1065),
    ]
    for ev in events:
        assert locations.issubset(ev["signals"].keys()), f"{ev['id']} missing location signal"
        assert "en_route" in ev["signals"]

    # Scene actions & facts references
    for loc_id, actions in seed["scene_actions"].items():
        assert loc_id in locations
        for act in actions.get("inspect", []):
            assert act["rule"] in seed["rules"]
        for npc_id in actions.get("talk", {}):
            assert npc_id in seed["npcs"]
    for fact_id, fact in seed["facts"].items():
        for knower in fact["knowers"]:
            assert knower == "player" or knower in seed["npcs"], f"Unknown knower {knower} in {fact_id}"

    # Loads cleanly into ScenarioWorld
    world = ScenarioWorld.new(seed, pc)
    view = world.player_view()
    assert view["location"]["id"] == "ferry"
    assert view["minute"] == 880
    assert view["time"] == "正午 · 14:40"


def test_ferry_to_pier_triggers_signal_1_whispers_and_concise_revisit(island):
    opening = island.play_opening_scene()
    assert "下午两点四十" in opening
    assert "借个火" in opening
    assert island.world_state.clock == 880
    assert island.world_state.location == "ferry"

    arrived = choose(island, "move", "pier")
    assert arrived["world_view"]["location"]["id"] == "pier"
    assert arrived["world_view"]["minute"] == 890
    assert arrived["world_view"]["typhoon_signal"] == 1
    assert "signal_1" in island.world_state.state["events"]
    assert [(line["npc_id"], line["text"], line["whisper"]) for line in arrived["npc_lines"]] == [
        ("mother", "你不是我儿子。", True),
        ("mother", "今晚别走。", True),
        ("lang", "哥。别乱讲话。签了字就走。", True),
    ]
    assert "你不是我儿子" not in arrived["narration"]
    assert "今晚别走" not in arrived["narration"]
    assert "别乱讲话" not in arrived["narration"]
    assert "停了一拍。" in arrived["narration"]
    assert island.world_state.knows("player", "f_mother_knows")
    assert island.world_state.knows("player", "f_lang_whisper")
    memories = island.world_state.state["memories"]
    assert [row["text"] for row in memories["mother"] if row.get("private")] == [
        "你不是我儿子。", "今晚别走。",
    ]
    assert [row["text"] for row in memories["lang"] if row.get("private")] == [
        "哥。别乱讲话。签了字就走。",
    ]
    assert all(not row.get("private") for row in memories["zhong"])

    # Leaving pier and returning should NOT replay the full 300-char arrival
    choose(island, "move", "arcade")
    returned = choose(island, "move", "pier")
    assert not returned["npc_lines"]
    assert "凉棚的竹帘被晒得发白" in returned["narration"]


def test_m1_read_models_use_clock_and_only_present_tracked_npcs(island):
    world = island.world_state
    assert world.player_view()["dossier"] == island.seed["dossier"]
    assert "typhoon_signal" not in world.player_view()
    assert "combat" not in world.player_view()
    world.state["location"] = "pier"
    world.flags.update(lang_suspicion=1, zhong_suspicion=2, mother_suspicion=2, caibo_suspicion=2)
    for minute, signal in ((889, None), (890, 1), (939, 1), (940, 3), (1040, 3), (1064, 3), (1065, 8), (1080, 8)):
        world.state["clock"] = minute
        view = world.player_view()
        assert view.get("typhoon_signal") == signal
        assert ("typhoon_signal" in view) == (signal is not None)
        assert {npc["id"]: npc.get("suspicion") for npc in view["npcs"]} == {
            "mother": None, "lang": 1, "zhong": 2,
        }
    world.state["location"] = "shrine"
    assert {"enter_shrine_late", "stay_away"}.isdisjoint(dict(world.deadline_options()))


def test_ferry_observations_resolve_free_input(island):
    lighter = island.process_turn("我检查一下打火机。")
    assert "海生" in lighter["narration"]
    assert island.world_state.knows("player", "f_lighter_haisheng")
    knot = island.process_turn("我研究一下背带上的水手结。")
    assert "反手收口" in knot["narration"]
    assert island.world_state.flags["knot_inspected"]


def test_dog_and_azhen_followup_advance_suspicion_once_each(island):
    choose(island, "move", "pier")
    choose(island, "move", "arcade")
    entered = choose(island, "move", "shop")
    assert entered["world_view"]["probe"]["id"] == "black_dog"
    assert entered["world_view"]["action_options"] == []
    assert "扑向你膝边" in entered["narration"]
    assert island.world_state.enact("dog_probe_calm")[1] == "blocked"
    assert not island.world_state.knows("player", "f_dog_false")

    reopened = GameEngine(str(island.story_dir), conversation_id=island.session_id,
                          llm=NoStoryModel(), action_secret="borrowed-son-test")
    assert reopened.get_world_view()["probe"] == entered["world_view"]["probe"]
    turn = reopened.turn_counter
    words = "黑仔一扑，我下意识退到柜边。"
    failed = answer(reopened, words, ("grounded",), request_id="black-dog", expected_turn=turn)
    assert "许望从来不怕狗" in failed["narration"]
    assert failed["world_view"]["npcs"][0]["suspicion"] == 1
    assert reopened.world_state.knows("player", "f_dog_false")
    assert "probe" not in failed["world_view"]
    repeated = reopened.process_turn(words, request_id="black-dog", expected_turn=turn, include_details=True)
    assert repeated == failed
    assert reopened.world_state.flags["azhen_suspicion"] == 1

    compared = choose(reopened, "inspect", "compare_handwriting")
    assert compared["world_view"]["probe"]["id"] == "old_debt"
    invented = answer(reopened, "我记得是拿走了你祖母的银镯。", ())
    assert invented["world_view"]["npcs"][0]["suspicion"] == 2
    assert "他从来不会记错" in invented["narration"]
    assert "银镯" not in invented["narration"]


def test_soup_failure_leaves_no_suspicion_and_lang_pressure_is_bounded(island):
    choose(island, "move", "pier")
    choose(island, "move", "arcade")
    entered = choose(island, "move", "hall")
    assert entered["world_view"]["probe"]["id"] == "fishball_soup"
    failed = answer(island, "我连葱花一口全喝了。", ("grounded",))
    assert island.world_state.flags["soup_done"] is True
    assert not island.world_state.flags.get("mother_trust")
    assert "suspicion" not in next(npc for npc in failed["world_view"]["npcs"] if npc["id"] == "mother")
    world = island.world_state
    world.state["clock"] = 1000
    world.flags["lang_suspicion"] = 2
    island._store(world, island.get_transcript_entries(), island.turn_counter)
    choose(island, "move", "arcade")
    pier = choose(island, "move", "pier")
    assert pier["world_view"]["probe"]["id"] == "helmsman"
    after = answer(island, "谁说的？你是不是在骗我？", ("grounded",))
    assert "笑着拍拍你的肩" in after["narration"]
    assert island.world_state.flags["lang_suspicion"] == 2
    assert not island.world_state.knows("player", "f_harbor_log")


@pytest.mark.parametrize("malformed", [False, True])
def test_unsuccessful_model_call_keeps_knot_probe_and_hides_answer_buttons(island, malformed):
    choose(island, "move", "pier")
    arrived = choose(island, "move", "breakwater")
    assert arrived["world_view"]["probe"]["id"] == "sailor_knot"
    assert arrived["world_view"]["action_options"] == []
    before = island.get_world_view()

    class UnusableModel:
        def call(self, *args, **kwargs):
            if malformed:
                return '{"responded":true,"checks":{"consistent":"true"}}'
            raise AdventureError("model connection failed")

    island.registry.client = UnusableModel()
    result = island.process_turn("蔡伯教的，我把手上的结打给你看。")
    assert result["world_view"]["minute"] == before["minute"]
    assert result["world_view"]["probe"] == before["probe"]
    assert not island.world_state.flags.get("knot_probe_done")
    assert "pending_probe" in island.world_state.state
    with pytest.raises(TurnConflict):
        island.process_turn(action_id="old-choice", expected_turn=island.turn_counter, request_id="stale-1")


def test_lighthouse_requires_two_grounded_arguments_and_hands_over_bankbook_after_second_failure(island):
    world = island.world_state
    world.state.update(clock=1005, location="breakwater", relocations={"wang": "breakwater"})
    world.flags["wang_met"] = True
    world.learn("f_red_cloth", "player", "读到红布")
    world.state["pending_probe"] = {"id": "lighthouse"}
    island._store(world, island.get_transcript_entries(), island.turn_counter)
    model = ProbeModel(("dossier", "waiting", "responsibility"))
    island.registry.client = model
    first = island.process_turn("我一本正经编了两条她从没说过的话。这次让阿朗自己担下。")
    assert set(model.prompts[0]["判定项"]) == {"forgiveness", "responsibility"}
    assert first["world_view"]["probe"]["id"] == "lighthouse"
    assert island.world_state.state["pending_probe"]["attempts"] == 1
    assert island.world_state._holder("bankbook") == "wang"
    second = island.process_turn("我还是只说，让阿朗自己担下。")
    assert "probe" not in second["world_view"]
    assert island.world_state._holder("bankbook") == "player"
    assert not island.world_state.flags.get("wang_persuaded")
    assert "替我把这个给她" in second["narration"]


def test_borrowed_son_weather_changes_with_light_not_signal(island):
    world = island.world_state
    for at, weather, signal in ((1039, "正午强光，无风", 3), (1040, "天光发黄，风起，八号风球预警", 3),
                                (1065, "天光发黄，风起，八号风球预警", 8), (1080, "八号风球，风雨压住屋檐", 8)):
        world.state["clock"] = at
        view = world.player_view()
        assert view["weather"] == weather and view["typhoon_signal"] == signal


def _reach_persuaded_wang(engine):
    choose(engine, "inspect", "inspect_lighter")
    choose(engine, "move", "pier")
    choose(engine, "inspect", "greet_mother_pier")
    choose(engine, "inspect", "greet_lang_pier")
    choose(engine, "inspect", "inspect_contract_clause7")
    choose(engine, "move", "arcade")
    choose(engine, "move", "hall")
    answer(engine, "阿妈，我挑开葱花再吃。")
    choose(engine, "inspect", "inspect_altar")
    choose(engine, "inspect", "show_lighter_mother")
    choose(engine, "inspect", "inspect_hall_drawer")
    choose(engine, "move", "upstairs")
    choose(engine, "inspect", "inspect_height_mark")
    choose(engine, "inspect", "look_out_window")
    choose(engine, "move", "hall")
    choose(engine, "move", "arcade")
    choose(engine, "move", "shop")
    answer(engine, "我稳稳站着，放低手掌让黑仔闻。")
    choose(engine, "inspect", "compare_handwriting")
    answer(engine, "我不记得了。你愿意告诉我吗？")
    choose(engine, "move", "arcade")
    choose(engine, "move", "temple")
    choose(engine, "inspect", "inspect_red_cloth")
    choose(engine, "move", "arcade")
    choose(engine, "move", "pier")
    choose(engine, "move", "breakwater")
    answer(engine, "蔡伯教的。我用左手把绳绕两圈，反手收口。")
    choose(engine, "inspect", "read_harbor_log")
    choose(engine, "inspect", "enter_lighthouse")
    persuaded = answer(engine, "阿妈从来没把你当死人，还在等你。这次让阿朗自己认吧。", ("waiting", "responsibility"))
    assert "我回去。" in persuaded["narration"]
    assert engine.world_state.flags["wang_persuaded"] is True


def _advance_to_shrine_stage(engine):
    world = engine.world_state
    world.state["location"] = "shrine"
    world.state["clock"] = 1075
    engine._store(world, engine.get_transcript_entries(), engine.turn_counter)
    stage = engine.process_turn("等到六点整。", include_details=True)
    assert stage["world_view"]["deadline_choice"] is not None
    assert "祠堂的钟敲完第三下" in stage["narration"]
    return stage


def test_true_ending_chao_you_xin(island):
    _reach_persuaded_wang(island)
    _advance_to_shrine_stage(island)
    choose(island, "appointment", "read_clause7")
    final = choose(island, "appointment", "look_at_door")
    assert final["world_view"]["finished"] is True
    assert final["world_view"]["ending"]["title"] == "潮有信"
    assert "谢谢你替我回了一次家" in final["world_view"]["ending"]["text"]


def test_hidden_ending_borrowed_name(island):
    _reach_persuaded_wang(island)
    _advance_to_shrine_stage(island)
    confess = choose(island, "appointment", "confess_identity")
    assert confess["world_view"]["finished"] is False
    final = choose(island, "appointment", "look_at_door")
    assert final["world_view"]["finished"] is True
    assert final["world_view"]["ending"]["title"] == "借来的名字"
    assert "你本来叫什么" in final["world_view"]["ending"]["text"]


def test_brothers_ending_with_harbor_log(island):
    choose(island, "inspect", "inspect_lighter")
    choose(island, "move", "pier")
    choose(island, "move", "arcade")
    choose(island, "move", "temple")
    choose(island, "inspect", "inspect_red_cloth")
    choose(island, "move", "arcade")
    choose(island, "move", "pier")
    choose(island, "move", "breakwater")
    answer(island, "我连绳头也绕不明白。", ("grounded",))
    choose(island, "inspect", "show_lighter_caibo")
    choose(island, "inspect", "read_harbor_log")
    _advance_to_shrine_stage(island)
    choose(island, "appointment", "place_harbor_log")
    final = choose(island, "appointment", "refuse_contract")
    assert final["world_view"]["finished"] is True
    assert final["world_view"]["ending"]["title"] == "兄弟"
    assert "阿妈，是我。" in final["world_view"]["ending"]["text"]


def test_final_payment_ending(island):
    choose(island, "move", "pier")
    _advance_to_shrine_stage(island)
    final = choose(island, "appointment", "sign_contract")
    assert final["world_view"]["finished"] is True
    assert final["world_view"]["ending"]["title"] == "尾款"
    assert "她是朝着防波堤那边喊的" in final["world_view"]["ending"]["text"]


def test_exposed_ending(island):
    choose(island, "move", "pier")
    _advance_to_shrine_stage(island)
    final = choose(island, "appointment", "refuse_contract")
    assert final["world_view"]["finished"] is True
    assert final["world_view"]["ending"]["title"] == "拆穿"
    assert "他不是许望。" in final["world_view"]["ending"]["text"]


def test_typhoon_8_absent_ending(island):
    choose(island, "move", "pier")
    world = island.world_state
    world.state["location"] = "hall"
    world.state["clock"] = 1075
    island._store(world, island.get_transcript_entries(), island.turn_counter)
    stage = island.process_turn("等到六点整。", include_details=True)
    assert stage["world_view"]["deadline_choice"] is not None
    final = choose(island, "appointment", "stay_away")
    assert final["world_view"]["finished"] is True
    assert final["world_view"]["ending"]["title"] == "八号风球"
    assert "今晚你就是他" in final["world_view"]["ending"]["text"]


def test_borrowed_son_catalog_exposes_typhoon_noon_theme(tmp_path, monkeypatch):
    import main

    target = tmp_path / "borrowed_son"
    target.mkdir()
    for path in STORY_DIR.glob("*.json"):
        copy2(path, target)
    monkeypatch.setattr(main, "STORY_LIBRARY", tmp_path)
    monkeypatch.setattr(main, "STORY_DIR", target)
    monkeypatch.setattr(main, "_engines", {})
    client = main.app.test_client()

    catalog = {story["id"]: story for story in client.get("/api/stories").json["stories"]}
    assert catalog["borrowed_son"]["theme"] == "typhoon_noon"
    assert catalog["borrowed_son"]["engine"] == "scenario_world"
    opening = client.post("/api/session/start", json={"story_id": "borrowed_son"})
    assert opening.status_code == 200
    assert opening.json["reader"]["theme"] == "typhoon_noon"
    assert opening.json["reader"]["notebook_title"] == "档案"
    assert opening.json["world_view"]["time"] == "正午 · 14:40"
    assert "typhoon_signal" not in opening.json["world_view"]
    assert [row["id"] for row in opening.json["world_view"]["dossier"]] == [f"d{i}" for i in range(1, 8)]
    assert all(set(row) == {"id", "text"} for row in opening.json["world_view"]["dossier"])

    session_id = opening.json["session_id"]
    engine = main._engine(main._story_catalog()[1]["borrowed_son"], session_id)
    engine.registry.client = NoStoryModel()
    option = next(row for row in opening.json["world_view"]["action_options"] if row["target_id"] == "pier")
    request = {"action_id": option["id"], "session_id": session_id, "expected_turn": 0, "request_id": "pier"}

    def stream():
        response = client.post("/api/turn/stream", json=request)
        assert response.status_code == 200
        return [json.loads(line[6:]) for line in response.get_data(as_text=True).splitlines()
                if line.startswith("data: ")]

    events = stream()
    assert not any(event["type"] == "error" for event in events)
    assert events[-1]["type"] == "complete"
    complete = events[-1]
    assert complete["world_view"]["typhoon_signal"] == 1
    assert complete["world_view"]["dossier"] == opening.json["world_view"]["dossier"]
    assert {npc["id"]: npc.get("suspicion") for npc in complete["world_view"]["npcs"]} == {
        "mother": None, "lang": 0, "zhong": 0,
    }
    assert "suspicion" not in next(npc for npc in complete["world_view"]["npcs"] if npc["id"] == "mother")
    lines = complete["npc_lines"]
    assert [entry["npc_id"] for entry in lines] == ["mother", "mother", "lang"]
    assert all(entry["whisper"] is True for entry in lines)
    assert [(event["npc_id"], event["text"], event["whisper"]) for event in events
            if event["type"] == "npc_chunk"] == [(line["npc_id"], line["text"], True) for line in lines]
    assert [(event["npc_id"], event["whisper"]) for event in events if event["type"] == "npc_line_end"] == [
        ("mother", True), ("mother", True), ("lang", True),
    ]
    retry = stream()
    assert [(event["npc_id"], event["text"], event["whisper"]) for event in retry if event["type"] == "npc_line"] == [
        (line["npc_id"], line["text"], True) for line in lines
    ]
    assert retry[-1] == complete
    main._engines.clear()
    reopened = client.post("/api/session/start", json={"dialogue_id": session_id}).json
    assert [entry for entry in reopened["entries"] if entry["kind"] == "npc"] == lines
    assert reopened["world_view"]["dossier"] == complete["world_view"]["dossier"]
    assert reopened["world_view"]["typhoon_signal"] == 1


def test_shrine_passage_gated_until_1730_and_all_5_typhoon_events_fire(island):
    choose(island, "move", "pier")
    choose(island, "move", "arcade")
    choose(island, "move", "temple")
    # Before 17:30 (1050), shrine is not open
    assert not any(
        conn["id"] == "shrine" for conn in island.get_world_view()["location"]["connections"]
    )
    world = island.world_state
    world.state["clock"] = 1050
    island._store(world, island.get_transcript_entries(), island.turn_counter)
    assert any(
        conn["id"] == "shrine" for conn in island.get_world_view()["location"]["connections"]
    )

    # Verify all 5 typhoon events fire when advancing across 14:40 -> 17:50
    seed = json.loads((STORY_DIR / "story_seed.json").read_text(encoding="utf-8"))
    pc = json.loads((STORY_DIR / "pc_xu_wang.json").read_text(encoding="utf-8"))
    fresh = ScenarioWorld.new(seed, pc)
    fresh.apply({"action": "wait", "until_minute": 1070}, "一直等到五点五十分。")
    assert fresh.state["events"] == ["signal_1", "signal_3", "fleet_home", "signal_8_warn", "clan_bell"]

