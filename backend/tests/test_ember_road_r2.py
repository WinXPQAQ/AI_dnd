import pytest

from test_ember_road_story import choose, ember_road, save_checkpoint


def narrated(result):
    return "\n".join(entry["text"] for entry in result["turn_entries"] if entry["kind"] != "player")


def test_ember_road_taren_explains_the_note_only_after_it_was_seen(ember_road):
    world = ember_road.world_state
    world.state["location"] = "archive"
    save_checkpoint(ember_road, world)
    words = "塔任，账页最后那行小字是谁写的？"

    assert "你先翻到那儿" in narrated(ember_road.process_turn(words))
    assert not ember_road.world_state.knows("player", "keeper_record")
    choose(ember_road, "inspect", "read_note")
    turn = ember_road.process_turn(words)

    assert "最后那行小字，是我" in narrated(turn)
    assert "写完就没敢再上山" in narrated(turn)
    assert ember_road.world_state.location == "archive"
    assert not ember_road.world_state.knows("player", "oath")


def test_ember_road_updated_record_text_keeps_the_saved_source(ember_road):
    world = ember_road.world_state
    world.learn("keeper_record", "player", "读到旧档室中原始账页")
    world.state["facts"]["keeper_record"]["text"] = "旧版线索里的白钟结论。"
    previous_source = world.state["facts"]["keeper_record"]["sources"]["player"].copy()
    save_checkpoint(ember_road, world)

    record = ember_road.world_state.state["facts"]["keeper_record"]
    assert "笔迹不同" in record["text"]
    assert record["sources"]["player"] == previous_source


@pytest.mark.parametrize(("signals", "releases_echo"), [(True, True), (False, True), (True, False)])
def test_ember_road_daivi_names_the_two_costs_only_after_the_named_route(ember_road, signals, releases_echo):
    choose(ember_road, "inspect", "take_lamp")
    world = ember_road.world_state
    world.state["location"] = "peak"
    world.flags.update(echo_released=releases_echo, echo_won=not releases_echo)
    if signals:
        world.learn("keeper_record", "player", "读过账页")
        world.learn("rescuer", "player", "听芮娜转告")
    save_checkpoint(ember_road, world)

    text = narrated(choose(ember_road, "inspect", "mark_trail"))
    assert "一盏车灯也晃了三次" in text
    assert ("以后的车队，还认得路" in text) == (signals and releases_echo)
    assert ("放开，我就回家了" in text) == (signals and releases_echo)


def test_ember_road_fog_ticks_use_local_signals_and_all_nine_still_leave(ember_road):
    choose(ember_road, "inspect", "take_lamp")
    world = ember_road.world_state
    world.state.update(clock=239, location="tower")
    world.flags.update(echo_released=True, scout_ready=True)
    world.learn("keeper_record", "player", "读过账页")
    world.learn("rescuer", "player", "听芮娜转告")
    save_checkpoint(ember_road, world)

    assert "薄霜从石缝里渗出来" in narrated(ember_road.process_turn("等到04:00。"))
    assert "钟壁上的霜花一直爬到了木梁" in narrated(ember_road.process_turn("等到05:00。"))
    assert "车灯被雾压得很低" in narrated(choose(ember_road, "move", "peak"))
    assert "其余的车灯被雾遮住了" in narrated(ember_road.process_turn("等到05:30。"))
    assert ember_road.world_state.state["events"] == ["fog_frost", "fog_ankle", "fog_dawn"]

    choose(ember_road, "inspect", "mark_trail")
    choose(ember_road, "inspect", "release_bell")
    result = choose(ember_road, "appointment", "peak")
    assert "九个人" in result["world_view"]["ending"]["scene"]
    assert "只数得出七盏" not in narrated(result)
