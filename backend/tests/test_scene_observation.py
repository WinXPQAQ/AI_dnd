from pathlib import Path
import json

import pytest
import emberlight as e
from intent import exhibit_intent
from world_state import WorldState


@pytest.fixture
def world():
    story = Path(__file__).resolve().parents[1] / "data/stories/emberlight_demo_v1"
    return WorldState.new(json.loads((story/"story_seed.json").read_text()),
                          json.loads(next(story.glob("pc_*.json")).read_text()))


def test_checking_present_sleeves_cannot_move_a_player_or_identify_the_keyholder(world):
    world.state.update(clock=1464, location=e.FOREST)
    world.flags["mira_searching"] = True
    world._give(e.STEEL, "cart")
    world.learn("cart_mark", "player", "见过窄辙")
    assert set(world.present) == {e.MIRA, e.SCOUT, e.HARLAN}
    words = "我仔细观察在场三人的袖口，有没有蓝绳。"
    # A proposed cut to the ferry must yield to the player's actual subject.
    result = world.apply({"action":"inspect","fact":"witness","target":e.MIRA,
                          "destination":e.TAVERN,"site":"ferry"}, words)
    line = "".join(result["beats"])
    assert "黑铁屑" in line and "棕皮带" in line and "系带看不见" in line
    assert world.location == e.FOREST and "site" not in world.state
    assert not world.knows("player","confession") and not world.knows("player","witness")
    assert not world.knows("player","cart_cargo") and world._holder(e.STEEL) == "cart"
    sight = "sight:sleeves/"+e.HARLAN+"@黑松林"
    assert world.knows("player",sight) and not world.knows(e.MIRA,sight)
    assert world.clock >= e.LAST_FERRY


def test_only_people_in_reach_can_be_examined(world):
    world.state.update(location=e.FORGE)
    words = "我仔细看一眼哈兰的袖口。"
    result = world.apply({"action":"inspect"}, words)
    assert result["outcome"] == "blocked"
    assert "斗篷" not in "".join(result["beats"])
    words = "我观察米拉的袖口。"
    assert "黑铁屑" in "".join(world.apply({"action":"inspect"}, words)["beats"])


def test_surveying_a_road_stays_put_until_the_player_follows_it(world):
    world.state.update(location=e.FOREST,clock=1170)
    world._give(e.STEEL, "cart")
    world.learn("cart_mark","player","看见车辙")
    world.apply({"action":"inspect","fact":"cart_mark","follow":True},"我察看路边的树皮。")
    assert not world.state.get("site")
    world.apply({"action":"inspect","fact":"cart_mark","follow":True},"我沿着车辙走到渡口。")
    assert world.state["site"] == "ferry" and not world.knows("player","cart_cargo")


def test_lockbox_picks_the_local_fixture_and_never_invents_a_mark(world):
    world.state["location"] = e.FORGE
    words = "我翻看锁箱的盖子、锁舌和内壁，用测魔仪扫过箱底，把可疑痕迹画在空白抄录纸上。"
    result = world.apply({"action":"story_rule","rule":"examine_cart_crate"},words)
    assert result["outcome"] == "success"
    line = "".join(result["beats"])
    assert "锁舌" in line and "零刻度" in line and "纸还空着" in line
    assert world.knows("player","locks") and not world.knows("player","cart_cargo")
    assert world._holder("paper") == "player"
    world.state["location"] = e.FOREST
    assert world.apply({"action":"inspect"},words)["outcome"] == "blocked"


def test_collecting_a_sample_preserves_origin_and_separates_later_identification(world):
    world.state.update(location=e.CELLAR,clock=1487)
    world.learn("tunnel","player","查看旧通道")
    # Restore an archive from before this evidence had an inventory entry.
    old = world.to_dict()
    del old["items"]["cellar_cord"]
    world = WorldState.from_dict(old,world.seed,world.pc)
    words = "我用空白抄录纸包起那截蓝麻绳，带给托马斯查验。"
    res = world.apply({"action":"inspect","item":"paper","target":e.GUARD},words)
    assert res["outcome"] == "success" and "不在这里" in "".join(res["beats"])
    assert world._holder("cellar_cord") == "player" and world._holder("paper") == "cellar_cord"
    assert world.state["items"]["cellar_cord"]["found_where"] == world.location_name()
    assert world.state["items"]["cellar_cord"]["found_at"] == 1487
    assert world.knows("player","found:cellar_cord") and not world.knows(e.GUARD,"found:cellar_cord")
    assert not world.knows(e.GUARD,"seen:cord_fibers")
    world = WorldState.from_dict(world.to_dict(),world.seed,world.pc)
    assert world.apply({"action":"inspect"},words)["outcome"] == "already"
    assert len(world.state["items"]["cellar_cord"]["transfers"]) == 1
    world.state["location"] = world.positions()[e.GUARD]
    witness = "我请托马斯辨认这截蓝麻绳。"
    plan = exhibit_intent(world.dm_view(),witness)
    assert world.apply(plan,witness)["outcome"] == "success"
    assert world.knows(e.GUARD,"seen:cord_fibers") and not world.knows(e.GUARD,"found:cellar_cord")


@pytest.mark.parametrize("words", ["如果我捡起蓝麻绳会怎样？","我不捡蓝麻绳。","我能不能包起蓝麻绳？"])
def test_discussing_a_collection_never_takes_an_item(world,words):
    world.state["location"] = e.CELLAR
    world.learn("tunnel","player","亲历")
    plan = {"action":"collect_scene","subject":"loose_cord","destination":e.TAVERN}
    assert world.apply(plan,words)["outcome"] == "blocked"
    assert world.location == e.CELLAR and world._holder("cellar_cord") == e.CELLAR
    assert world._holder("paper") == "player"


def test_inspection_of_the_cellar_cache_does_not_remove_or_deliver_artifacts(world):
    world.state["location"] = e.CELLAR
    before = {key:world._holder(key) for key in (e.STEEL,e.INCENSE)}
    steel = world.apply({"action":"inspect","item":e.STEEL,"technique":"detect"},"我用测魔仪照一下布包。")
    assert "三道錾纹" in "".join(steel["beats"]) and world.knows("player","wrapped_steel")
    incense = world.apply({"action":"inspect","item":e.INCENSE},"我查看香束有没有受潮。")
    assert "干香" in "".join(incense["beats"])
    assert {key:world._holder(key) for key in before} == before
    assert not world.flags.get("incense_ready")
    assert world.apply({"action":"prepare","item":e.INCENSE},"我把干香从架上拿下来。")["outcome"] == "success"
    world.state["location"] = e.CHAPEL
    world.apply({"action":"inspect","item":e.INCENSE},"我看看手里的香束。")
    assert world._holder(e.INCENSE) == "player" and not world.flags.get("incense_ready")
    world.apply({"action":"prepare","item":e.INCENSE},"我把香束亲手交给牧师。")
    assert world._holder(e.INCENSE) == e.PRIEST and world.flags["incense_ready"]


def test_retrieving_a_previously_placed_sample_retains_original_provenance(world):
    world.state["location"] = e.CELLAR
    world.learn("tunnel","player","亲历")
    world.apply({"action":"inspect"},"我看看蓝麻绳，等会儿带走。")
    assert world._holder("cellar_cord") == e.CELLAR
    world.apply({"action":"inspect"},"我捡起蓝麻绳。")
    source = world.state["items"]["cellar_cord"]["found_where"]
    world.state["location"] = e.SQUARE
    world.apply({"action":"improvise","effect":{"op":"place","item":"cellar_cord"}},
                "我先把蓝麻绳放在广场台阶上。")
    assert world._holder("cellar_cord") == e.SQUARE
    world.apply({"action":"inspect"},"我捡起蓝麻绳。")
    assert world._holder("cellar_cord") == "player"
    assert world.state["items"]["cellar_cord"]["found_where"] == source
