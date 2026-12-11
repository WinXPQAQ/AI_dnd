"""Schema, progression, and 6-ending verification for Story 3: 《借来的儿子》 (borrowed_son)."""
import json
from pathlib import Path
from shutil import copy2

import pytest

from game_engine import GameEngine
from scenario_world import ScenarioWorld


STORY_DIR = Path(__file__).resolve().parents[1] / "data" / "stories" / "borrowed_son"


class NoStoryModel:
    def call(self, *args, **kwargs):
        pytest.fail("Scripted borrowed_son route should resolve without an LLM call")

    call_stream = call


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
    assert "signal_1" in island.world_state.state["events"]
    assert "你不是我儿子。" in arrived["narration"]
    assert "今晚别走。" in arrived["narration"]
    assert "别乱讲话。签了字就走。" in arrived["narration"]
    assert island.world_state.knows("player", "f_mother_knows")
    assert island.world_state.knows("player", "f_lang_whisper")

    # Leaving pier and returning should NOT replay the full 300-char arrival
    choose(island, "move", "arcade")
    returned = choose(island, "move", "pier")
    assert "你不是我儿子" not in returned["narration"]
    assert "凉棚的竹帘被晒得发白" in returned["narration"]


def _reach_persuaded_wang(engine):
    choose(engine, "inspect", "inspect_lighter")
    choose(engine, "move", "pier")
    choose(engine, "inspect", "greet_mother_pier")
    choose(engine, "inspect", "greet_lang_pier")
    choose(engine, "inspect", "inspect_contract_clause7")
    choose(engine, "move", "arcade")
    choose(engine, "move", "hall")
    choose(engine, "inspect", "inspect_altar")
    choose(engine, "inspect", "eat_fishball_soup")
    choose(engine, "inspect", "show_lighter_mother")
    choose(engine, "inspect", "inspect_hall_drawer")
    choose(engine, "move", "upstairs")
    choose(engine, "inspect", "inspect_height_mark")
    choose(engine, "inspect", "look_out_window")
    choose(engine, "move", "hall")
    choose(engine, "move", "arcade")
    choose(engine, "move", "shop")
    choose(engine, "inspect", "dog_probe_calm")
    choose(engine, "inspect", "compare_handwriting")
    choose(engine, "move", "arcade")
    choose(engine, "move", "temple")
    choose(engine, "inspect", "inspect_red_cloth")
    choose(engine, "move", "arcade")
    choose(engine, "move", "pier")
    choose(engine, "move", "breakwater")
    choose(engine, "inspect", "tie_sailor_knot")
    choose(engine, "inspect", "read_harbor_log")
    choose(engine, "inspect", "enter_lighthouse")
    persuaded = choose(engine, "inspect", "persuade_wang")
    assert "她还记得？" in persuaded["narration"]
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

