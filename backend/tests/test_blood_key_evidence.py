import pytest

from agents.dm_agent import DMAgent
from scenario_world import ScenarioWorld
from test_blood_key_story import choose, inspect, move, train


def clues(result):
    return {row["id"]: row["text"] for row in result["world_view"]["clues"]}


def enter_crime_scene(train):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    inspect(train, "ask_chen_open_cabin3")
    move(train, "cabin_3")


def test_initial_letter_and_crime_scene_offer_observations_without_verdicts(train):
    letter = inspect(train, "inspect_letter")
    letter_text = letter["narration"] + clues(letter)["f_letter_linmu"]
    assert "能把三年前那件事翻过来" in letter["narration"]
    assert "康宁医药厂" in letter_text and "“林”字" in letter_text
    assert all(word not in letter_text for word in ("记者", "林牧", "底片"))

    enter_crime_scene(train)
    window = inspect(train, "inspect_cabin3_window")
    assert "窗扣尖角上挂着一缕线头" in window["narration"]
    assert "酒红色，丝绒" in window["narration"]
    assert "沈微" not in (window["narration"] + clues(window)["f_velvet_thread"])
    assert "林牧" not in (window["narration"] + clues(window)["f_window_escape"])
    assert "f_window_hypothesis" not in clues(window)

    med_case = inspect(train, "inspect_cabin3_medcase")
    assert "碎碘酒瓶" in clues(med_case)["f_med_case"]
    assert "赵明远" not in (med_case["narration"] + clues(med_case)["f_med_case"])
    assert "f_velvet_match" not in clues(med_case)
    assert "f_med_case_match" not in clues(med_case)

    hypothesis = inspect(train, "reason_about_escape")
    assert "可能" in clues(hypothesis)["f_window_hypothesis"]
    assert "仍待查证" in clues(hypothesis)["f_window_hypothesis"]


@pytest.mark.parametrize("text", ["我猜林牧没死，可能是从暗窗逃走的。", "林牧是不是从暗窗逃走了？"])
def test_player_can_voice_a_hypothesis_without_proving_survival(train, text):
    enter_crime_scene(train)
    starting = train.world_state.clock
    premature = train.process_turn(text, include_details=True)
    assert "先靠近窗沿看看血迹" in premature["narration"]
    assert "f_window_hypothesis" not in clues(premature)
    assert train.world_state.clock == starting

    inspect(train, "inspect_cabin3_window")
    hypothesis = train.process_turn(text, include_details=True)
    assert "还得找个亲眼见过他的人" in hypothesis["narration"]
    assert "仍待查证" in clues(hypothesis)["f_window_hypothesis"]
    assert not train.world_state.knows("player", "f_shen_witness_plant")


def test_player_can_voice_a_hypothesis_away_from_the_window(train):
    enter_crime_scene(train)
    inspect(train, "inspect_cabin3_window")
    move(train, "corridor")
    original_time = train.world_state.clock

    hypothesis = train.process_turn("林牧还活着。", include_details=True)

    assert "仍待查证" in clues(hypothesis)["f_window_hypothesis"]
    assert hypothesis["trace"]["dm"]["intent_source"] == "rule"
    assert train.world_state.clock == original_time
    assert train.world_state.location == "corridor"


@pytest.mark.parametrize("free_text", [
    None,
    "沈微，这线头跟你袖口的勾丝对得上吗？",
    "我把那缕酒红线头捏在指间，对着沈微的袖口比了比",
])
def test_comparison_measures_visible_similarities_in_public_without_disclosing_private_testimony(train, free_text):
    enter_crime_scene(train)
    inspect(train, "inspect_cabin3_window")
    inspect(train, "inspect_cabin3_medcase")
    move(train, "corridor")
    arrived = move(train, "dining_link")
    assert {"f_shen_cuff", "f_zhao_marks"} <= set(clues(arrived))
    assert "f_velvet_match" not in clues(arrived) and "f_med_case_match" not in clues(arrived)
    comparisons = {option["target_id"]: option["minutes"]
                   for option in arrived["world_view"]["action_options"] if option["kind"] == "show"}
    assert comparisons["velvet_thread"] == comparisons["med_seal"] == 1

    if free_text:
        matched = train.process_turn(free_text, include_details=True)
        assert matched["trace"]["dm"]["intent_source"] == "rule"
    else:
        matched = choose(train, "show", "velvet_thread")
    assert "相近" in clues(matched)["f_velvet_match"]
    assert not {"f_shen_film", "f_shen_witness_plant"} & set(clues(matched))
    assert not train.world_state.knows("zhao", "f_velvet_match")

    med_case = choose(train, "show", "med_seal")
    assert "相似" in clues(med_case)["f_med_case_match"]
    assert "完全吻合" not in med_case["narration"]


def test_signed_show_requires_seeing_the_cuff_and_never_substitutes_a_hypothesis(train):
    read_world = train.world_state
    read_world.state["location"] = "dining_link"
    read_world.state["items"]["velvet_thread"]["holder"] = "player"
    read_world.learn("f_velvet_thread", "player", "早些时候取到")
    train._store(read_world, train.get_transcript_entries(), train.turn_counter)
    original_time = train.world_state.clock

    option = next(row for row in train.get_world_view()["action_options"]
                  if row["kind"] == "show" and row["target_id"] == "velvet_thread")
    result = train.process_turn(action_id=option["id"], expected_turn=train.turn_counter,
                                request_id="legacy-show", include_details=True)

    assert "先看清袖口" in result["narration"]
    assert "f_velvet_match" not in clues(result)
    assert train.world_state.clock == original_time

    observation = inspect(train, "inspect_shen_cuff")
    assert "f_shen_cuff" in clues(observation)
    assert "f_velvet_match" not in clues(observation)
    assert "f_velvet_match" in clues(choose(train, "show", "velvet_thread"))


def test_legacy_fact_text_is_refreshed_without_changing_sources_or_proof_ids(train):
    inspect(train, "inspect_letter")
    enter_crime_scene(train)
    inspect(train, "inspect_cabin3_window")
    inspect(train, "inspect_cabin3_medcase")
    world = train.world_state
    seen = world.to_dict()
    seen["facts"]["f_letter_linmu"]["text"] = "林牧 · 704次夜车3号厢，康宁劣药底片，速来。"
    seen["facts"]["f_window_escape"]["text"] = "林牧没死，负伤跳窗逃生。"
    seen["facts"]["f_velvet_thread"]["text"] = "这就是沈微大衣袖口的线头。"
    seen["facts"]["f_med_case"]["text"] = "现场物证和赵明远的手伤吻合。"

    restored = ScenarioWorld.from_dict(seen, world.seed, world.pc)
    cards = {row["id"]: row["text"] for row in restored.facts_for("player")}
    for key in ("f_letter_linmu", "f_window_escape", "f_velvet_thread", "f_med_case"):
        assert cards[key] == world.seed["facts"][key]["text"]
        assert restored.state["facts"][key]["sources"] == seen["facts"][key]["sources"]
        assert restored.knows("player", key)
    assert "沈微" not in cards["f_velvet_thread"]
    assert "赵明远" not in cards["f_med_case"]
    assert "林牧" not in cards["f_window_escape"]
    assert "林牧" not in cards["f_letter_linmu"]


def test_asking_zhao_what_he_wanted_leads_to_an_authored_evasion(train):
    move(train, "corridor")
    choose(train, "talk", "chen")
    move(train, "dining_link")

    answer = train.process_turn("（对赵明远）一点三十五，你在三号门口敲门。你找林牧要什么？", include_details=True)

    assert "老陈看错人了" in answer["narration"]
    assert answer["trace"]["dm"]["intent_source"] == "rule"
    assert "testimony:zhao_avoids_motive" in clues(answer)
    assert "f_zhao_alibi_lie" not in clues(answer)


def test_followup_mattress_hiding_keeps_the_key_out_of_sight_on_return(train):
    rejected = train.process_turn("用手帕把钥匙上的血擦掉，塞进鞋垫底下")
    assert "钥匙隔着鞋垫也会顶起一块" in rejected["narration"]
    hidden = train.process_turn("那就塞进床垫暗缝里", include_details=True)
    assert "掰开下铺靠墙的床垫暗缝" in hidden["narration"]
    assert hidden["trace"]["dm"]["intent_source"] == "rule"
    assert train.world_state._holder("bloody_key") == "cabin_2_hidden"
    assert train.world_state.flags["key_hidden"]

    move(train, "corridor")
    move(train, "dining_link")
    inspect(train, "invite_shen_cabin2")
    move(train, "corridor")
    returned = move(train, "cabin_2")
    assert "沈微背靠门板" in returned["narration"]
    assert "眼前放着带血的3号黄铜钥匙" not in returned["narration"]
    assert "bloody_key" not in {item["id"] for item in returned["world_view"]["inventory"]}


@pytest.mark.parametrize("words", ["塞进床垫暗缝里？", "我把合影塞进床垫暗缝里", "我把钥匙放在床垫上"])
def test_mattress_hiding_requires_an_intent_to_hide_the_key(train, words):
    proposal = DMAgent.explicit_intent(train.world_state.dm_view(), words)
    assert not proposal or proposal.get("rule") != "hide_bloody_key"


@pytest.mark.parametrize(("bystander", "carrying"), [(None, True), (None, False), ("chen", True), ("zhao", True)])
def test_free_photo_showdown_requires_carried_evidence_and_privacy(train, bystander, carrying):
    inspect(train, "inspect_letter")
    move(train, "corridor")
    move(train, "dining_link")
    inspect(train, "invite_shen_cabin2")
    move(train, "corridor")
    move(train, "cabin_2")
    world = train.world_state
    if bystander:
        world.state.setdefault("relocations", {})[bystander] = "cabin_2"
    if not carrying:
        world._give("anon_letter", "corridor")
    train._store(world, train.get_transcript_entries(), train.turn_counter)

    result = train.process_turn("我把合影放在小桌上，反手锁门：你认识这个人吧。", include_details=True)

    disclosed = bystander is None and carrying
    assert result["trace"]["dm"]["intent_source"] == "rule"
    assert bool(train.world_state.flags.get("shen_trust")) == disclosed
    assert train.world_state.knows("player", "f_shen_witness_plant") == disclosed
    assert not train.world_state.knows("chen", "f_shen_witness_plant")
    assert not train.world_state.knows("zhao", "f_shen_witness_plant")
    assert ("断口严丝合缝" in result["narration"]) == disclosed
