from copy import deepcopy

import pytest

import desk_visit
import evidence_journey
from test_engine_turns import adventure
from test_landing import split_delivery
from test_scenario_framework import new_world


BUNDLE = "我小心取出蓝布包，连布带钢原样包好，带着去找米拉认领。"
LANDING = "我请阿佟给我看邮袋签收联，再和乔姐一道把药筐交给值班员，逐项核对交班簿。"


@pytest.mark.parametrize("holder",["cellar","cart"])
def test_take_a_known_bundle_before_departing_to_its_expert(adventure,holder):
    game, model = adventure
    w = game.world_state
    w.state.update(clock=1135, location="cellar")
    w._give("sunsteel_ingot",holder)
    w.learn("wrapped_steel","player","先前查过架脚")
    game._store(w,game.get_transcript_entries(),0)
    result = game.process_turn(BUNDLE)
    w = game.world_state
    assert model.plans==0
    if holder=="cellar":
        assert w._holder("sunsteel_ingot")=="player" and w.location=="forge"
        assert w.knows("player","confirmed:steel_marks/mira_blacksmith")
        assert "架脚抽出" in result["narration"] and "第二道吃得深" in result["narration"]
        assert w.flags["wick"]=="none"
    else:
        assert w._holder("sunsteel_ingot")=="cart" and w.location=="cellar"
        assert "已经空了" in result["narration"] and "还没动身" in result["narration"]
    assert w.player_view()==result["world_view"]


def test_take_to_a_publicly_named_workplace_reuses_the_postal_exhibit():
    w = new_world("tidepost")
    w.state["location"]="shed"
    words = "我提起药筐，带着到潮尺邮所找小余核对。"
    plan = evidence_journey.resolve(w.dm_view(),words)
    for clause,step in plan["steps"]:
        assert w.apply(step,clause)["outcome"]=="success"
    assert w._holder("meds")=="player" and w.knows("yu","seen:clinic_tag")
    assert evidence_journey.resolve(w.dm_view(),"假如"+words) is None


def test_desk_clerk_and_carriers_have_different_receipts():
    w = split_delivery()
    wait = {"action":"wait","until_minute":1020,"required_site":"deck"}
    w.apply(wait,"我在船上等五点开船。")
    transfers = deepcopy({k:w.state["items"][k]["transfers"] for k in ("meds","mail")})
    plan = desk_visit.sequence(w.dm_view(),LANDING)
    outcomes = []
    for words,step in plan["steps"]:
        out = w.apply(step,words)
        outcomes.append(out["outcome"])
        if step.get("target")=="tong":
            assert "阿佟" in out["beats"][0] and w.knows("player","arrival:land/mail")
            assert not w.knows("player","arrival:boat/meds")
    assert outcomes==["success","already","success"]
    assert w.state["facts"]["arrival:land/mail"]["sources"]["player"]["source"].startswith("阿佟")
    assert w.state["facts"]["arrival:boat/meds"]["sources"]["player"]["source"].startswith("乔姐")
    assert all(w.state["items"][k]["transfers"]==t for k,t in transfers.items())
    assert set(w.state["follow_through"]["checked"]) >= {"arrival:land/mail/register","arrival:boat/meds/register"}


def test_a_second_named_listener_gets_their_own_question_after_a_loan(adventure):
    game, model = adventure
    text = "我把灰烬灯铜徽借给纸狼头底下的孩子，让他举给奶奶看。我坐到奶奶身边，问她黄昏时广场东边都过了些什么人。"
    result = game.process_turn(text)
    world = game.world_state
    assert model.plans == 0 and world._holder("badge")=="kids_troupe"
    assert "两根手指" in result["narration"]
    assert [(row["intent"]["action"],row["intent"]["target"]) for row in world.state["turn_log"]]==[
        ("lend","kids_troupe"),("ask","grandmother")]
    assert any("黄昏时广场东边" in m["text"] for m in world.state["memories"]["grandmother"])


def test_checking_two_sources_and_trying_to_unload_after_the_delivery():
    w = split_delivery()
    w.apply({"action":"wait","until_minute":1020,"required_site":"deck"},"我在船上等五点开船。")
    words = "我向阿佟讨邮袋回单，当面和交班簿上的招考处收件戳对照。"
    plan = desk_visit.sequence(w.dm_view(),words)
    for phrase,step in plan["steps"]:
        assert w.apply({**step,"_rule_text":step.get("_clause_source",phrase)},phrase)["outcome"]=="success"
    assert set(w.state["follow_through"]["checked"])=={"arrival:land/mail/tong","arrival:land/mail/register"}
    assert not w.knows("player","arrival:boat/meds")
    delivery = "和乔姐把药筐抬进末班货的小门，请值班员清点冰砖和筐签，给我诊所那一联签收条。"
    transfers = deepcopy(w.state["items"]["meds"]["transfers"])
    offer = desk_visit.sequence(w.dm_view(),delivery)
    result = w.apply(offer,delivery)
    assert result["outcome"]=="already" and "诊所那联随筐走了" in result["beats"][0]
    assert w.state["items"]["meds"]["transfers"]==transfers
    assert w.knows("player","arrival:boat/meds")


def test_copy_confirmed_times_from_sources_without_delivering_the_note():
    w = split_delivery()
    w.apply({"action":"wait","until_minute":1020,"required_site":"deck"},"我在船上等五点开船。")
    words = "在便笺上给小余抄下两张签收的时间，跟阿佟和乔姐道谢，收好交班簿，等到十七点二十分交班。"
    steps = desk_visit.sequence(w.dm_view(),words)["steps"]
    assert [p["action"] for _,p in steps]==["copy_checked_times","thank","wait"]
    copy_text,copy_plan = steps[0]
    assert w.apply(copy_plan,copy_text)["outcome"]=="blocked"
    assert w._holder("blank")=="player"
    w.inspect_receipts({"target":"tong","item":"mail"})
    half = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    half.apply(copy_plan,copy_text)
    assert "尚待核对" in half.state["items"]["note_blank"]["written"]
    assert "17:08" not in half.state["items"]["note_blank"]["written"]
    w.inspect_receipts({"item":"meds"})
    for text,plan in steps:
        w.apply(plan,text)
    note = w.state["items"]["note_blank"]
    assert note["holder"]=="player" and note["intended_reader"]=="yu" and len(note["copied_receipts"])==2
    assert "阿佟" in note["written"] and "17:08" in note["written"] and "交班簿" in note["written"]
    assert "我当面核对交班簿" in note["written"] and "你当面核对" not in note["written"]
    assert not w.knows("yu","arrival:boat/meds") and w.clock==1040 and w.state["ending"]
