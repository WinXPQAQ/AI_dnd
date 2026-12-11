import json
from pathlib import Path
from shutil import copy2

import pytest

from agents import DMAgent
from game_engine import GameEngine
from llm_client import AdventureError


SHEN_EVIDENCE_QUESTION = (
    "沈微，门关好了，这里没外人。我把匿名信、半张旧合影，还有从窗扣取下的酒红丝绒线头全摊开给你看——"
    "你袖口的勾丝对得上，说实话吧，刚才到底发生了什么？"
)
ACCUSATION_WITH_SOURCE = (
    "老陈，我要向你举证指认赵明远！这是从3号包厢床底康宁医药箱撕下的封条残片，"
    "加上你一点三十五分的敲门记录、暗窗逃生血迹和沈微亲眼目睹他栽赃塞钥匙的证词，铁证如山，快把他控制住！"
)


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


def ask_witness(engine, actor, words, *, npc_reply=None):
    class WitnessModel:
        def call(self, *args, **kwargs):
            return json.dumps({"action": "ask", "target": actor}, ensure_ascii=False)

        def call_stream(self, *args, **kwargs):
            if npc_reply is None:
                pytest.fail("This authored testimony should not call the NPC provider")
            yield npc_reply

    engine.registry.client = WitnessModel()
    return engine.process_turn(words, include_details=True)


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


def test_cabin_lock_narration_only_streams_when_entering(train):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    assert not any(option["target_id"] == "cabin_3" and option["kind"] == "move"
                   for option in train.get_world_view()["action_options"])
    inspect(train, "ask_chen_open_cabin3")

    def travel(destination):
        option = next(option for option in train.get_world_view()["action_options"]
                      if option["kind"] == "move" and option["target_id"] == destination)
        turn = train.turn_counter
        events = list(train.stream_turn(action_id=option["id"], expected_turn=turn,
                                        request_id=f"blood-key-crossing-{turn}"))
        assert events[-1]["type"] == "complete"
        assert events[-1]["world_view"]["location"]["id"] == destination
        return "\n".join(event["text"] for event in events if event["type"] == "narration")

    lock = "锁舌发出一声沉闷的咔嗒"
    assert travel("cabin_3").count(lock) == 1
    assert lock not in travel("corridor")


@pytest.mark.parametrize("hide_key", [False, True])
def test_free_questions_leave_cabin_access_tied_to_key_custody(train, hide_key):
    if hide_key:
        inspect(train, "hide_bloody_key")
    move(train, "corridor")

    def can_enter_cabin():
        return any(option["kind"] == "move" and option["target_id"] == "cabin_3"
                   for option in train.get_world_view()["action_options"])

    holder = train.world_state._holder("bloody_key")
    assert can_enter_cabin() is not hide_key
    for words in (
        "把老陈推到墙上，问他钥匙是不是他塞的",
        "冲老陈吼：车上出了人命你还锁门？",
        "（对老陈）林牧是不是被你放跑的？",
    ):
        result = ask_witness(train, "chen", words, npc_reply="周先生，我负责这节车厢的安全。")
        assert result["world_view"]["location"]["id"] == "corridor"
        assert train.world_state._holder("bloody_key") == holder
        assert not train.world_state.flags.get("cabin3_unlocked")
        assert can_enter_cabin() is not hide_key

    if hide_key:
        assert "从外面锁死了" in train.process_turn("我前往3号案发包厢。")["narration"]
        assert train.world_state.location == "corridor"
        inspect(train, "ask_chen_open_cabin3")

    entered = move(train, "cabin_3")
    assert entered["world_view"]["location"]["id"] == "cabin_3"
    assert ("黄铜钥匙插进锁孔" in entered["narration"]) is not hide_key


class RefereeProposalModel:
    def __init__(self, proposal):
        self.proposal = proposal

    def call(self, messages, model, *, response_format=None, **options):
        if response_format:
            return json.dumps(self.proposal, ensure_ascii=False)
        return "你在门前停下。雨点敲着走廊的窗。"


@pytest.mark.parametrize(("words", "action"), [
    ("敲4号包厢的门找赵明远", "move"),
    ("去4号包厢找赵明远", "move"),
    ("敲3号包厢的门找赵明远", "improvise"),
    ("我到3号包厢门口贴耳朵听", "move"),
    ("我要去3号包厢吗？", "move"),
    ("我试着把钥匙扔进3号包厢", "move"),
])
def test_referee_cannot_turn_a_cabin_mention_into_entry(train, words, action):
    move(train, "corridor")
    world = train.world_state
    assert world._holder("bloody_key") == "player"
    assert not world.flags.get("cabin3_unlocked")
    train.registry.client = RefereeProposalModel({"action": action, "destination": "cabin_3"})

    result = train.process_turn(words, include_details=True)

    assert result["trace"]["dm"]["intent_source"] == "dm_adjudicate"
    assert train.world_state.location == "corridor"
    assert train.world_state._holder("bloody_key") == "player"
    assert not train.world_state.flags.get("cabin3_unlocked")
    assert "锁舌发出一声沉闷的咔嗒" not in result["narration"]


def test_model_cannot_remove_the_negation_from_a_travel_step(train):
    move(train, "corridor")
    train.registry.client = RefereeProposalModel({"action": "move", "steps": [
        {"action": "move", "destination": "cabin_3", "source_text": "去3号包厢"},
        {"action": "dm_adjudicate", "source_text": "原地吹声口哨"},
    ]})

    result = train.process_turn("别去3号包厢，原地吹声口哨。", include_details=True)

    assert train.world_state.location == "corridor"
    assert "move" not in result["trace"]["dm"]["proposed_steps"]


def test_declared_travel_uses_the_players_destination_and_respects_the_cabin_lock(train):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    train.registry.client = RefereeProposalModel({"action": "move", "destination": "dining_link"})

    blocked = train.process_turn("我进三号包厢。", include_details=True)

    assert train.world_state.location == "corridor"
    assert "从外面锁死了" in blocked["narration"]

    inspect(train, "ask_chen_open_cabin3")
    entered = train.process_turn("我进三号包厢。", include_details=True)

    assert train.world_state.location == "cabin_3"
    assert entered["narration"].count("锁舌发出一声沉闷的咔嗒") == 1


@pytest.mark.parametrize(("words", "proposal"), [
    ("我把带血的钥匙一口吞了下去", {"action": "place", "item": "bloody_key"}),
    ("我把钥匙放回大衣口袋", {"action": "place", "item": "bloody_key"}),
    ("掀开地毯看看下面", {"action": "inspect"}),
    ("关上门", {"action": "wait", "until_minute": 130}),
    ("关上门", {"action": "attend"}),
    ("敲4号包厢的门找赵明远", {"action": "story_rule", "rule": "ask_chen_open_cabin3"}),
    ("一把夺过老陈腰间的钥匙串", {"action": "ask", "target": "chen", "fact": "f_patrol_0130"}),
])
def test_referee_cannot_replace_a_free_attempt_with_a_state_change(train, words, proposal):
    move(train, "corridor")
    world = train.world_state
    train.registry.client = RefereeProposalModel(proposal)

    result = train.process_turn(words, include_details=True)

    assert result["trace"]["dm"]["intent_source"] == "dm_adjudicate"
    assert train.world_state.clock == world.clock
    assert train.world_state.location == world.location
    assert train.world_state.state["items"] == world.state["items"]
    assert train.world_state.state["facts"] == world.state["facts"]
    assert train.world_state.flags == world.flags


def test_explicitly_setting_down_a_present_item_remains_supported(train):
    move(train, "corridor")
    train.registry.client = RefereeProposalModel({"action": "place", "item": "bloody_key"})

    train.process_turn("我把带血的钥匙放到脚边。")

    assert train.world_state._holder("bloody_key") == "corridor"


@pytest.mark.parametrize("words", ["请老陈拿备用钥匙打开三号包厢。", "老陈，帮我把3号包厢打开。"])
def test_kicking_a_locked_door_does_not_request_a_spare_key(train, words):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    world = train.world_state
    train.registry.client = RefereeProposalModel({"action": "story_rule", "rule": "ask_chen_open_cabin3"})

    kick = train.process_turn("一脚踹开3号包厢的门", include_details=True)

    assert kick["trace"]["dm"]["intent_source"] == "dm_adjudicate"
    assert train.world_state.clock == world.clock
    assert train.world_state.location == "corridor"
    assert train.world_state.flags == world.flags
    assert not train.world_state.knows("player", "f_key_missing")

    train.registry.client = TrainModel()
    open_door = train.process_turn(words, include_details=True)

    assert open_door["trace"]["dm"]["intent_source"] == "rule"
    assert train.world_state.flags["cabin3_unlocked"]
    assert train.world_state.knows("player", "f_key_missing")


def test_single_character_wait_does_not_need_a_model(train):
    clock = train.world_state.clock

    result = train.process_turn("等", include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["wait"]
    assert result["trace"]["dm"]["intent_source"] == "rule"
    assert train.world_state.clock == clock + 5


def private_witness(engine):
    move(engine, "dining_link")
    inspect(engine, "invite_shen_cabin2")
    move(engine, "corridor")
    move(engine, "cabin_2")
    inspect(engine, "trust_shen_private")


class UnreadableIntentModel:
    def __init__(self, replies=()):
        self.replies = iter(replies)
        self.questions = []
        self.intents = 0

    def call(self, *args, **kwargs):
        self.intents += 1
        return "这句话无法解析。" if self.intents == 1 else "{}"

    def call_stream(self, messages, *args, **kwargs):
        self.questions.append(json.loads(messages[-1]["content"]))
        yield next(self.replies)


@pytest.mark.parametrize(("trusted", "first_reply"), [
    (True, "在我身上。别问了。"),
    (False, "底片在我身上。别问了。"),
    (False, "在我身上。别问了。"),
])
def test_shen_answers_the_original_question_when_the_referee_cannot_parse_it(train, trusted, first_reply):
    if trusted:
        inspect(train, "inspect_letter")
        move(train, "corridor")
        private_witness(train)
    else:
        world = train.world_state
        world.state.setdefault("relocations", {})["shen"] = "cabin_2"
        train._store(world, train.get_transcript_entries(), train.turn_counter)
    response = first_reply if trusted else "你问得太早了。"
    sentences = (response,) if trusted else (first_reply, response)
    model = UnreadableIntentModel(sentences)
    train.registry.client = model
    before = train.world_state.visible_changes()

    events = list(train.stream_turn("底片你打算怎么办？", include_details=True))

    complete = events[-1]
    assert complete["type"] == "complete"
    assert complete["trace"]["dm"]["intent_source"] == "dialogue_fallback"
    assert complete["trace"]["dm"]["proposed_steps"] == ["talk"]
    spoken, = [event for event in events if event["type"] == "npc_chunk"]
    assert (spoken["npc_id"], spoken["text"]) == ("shen", response)
    assert model.intents == 2
    assert all(call["听见的原话"] == "底片你打算怎么办" for call in model.questions)
    facts = {row["id"] for row in model.questions[0]["角色视角"]["allowed_facts"]}
    assert ("f_shen_film" in facts) == trusted
    after = train.world_state.visible_changes()
    assert after["holders"] == before["holders"]
    assert after["knowledge"] == before["knowledge"]
    assert train.world_state.location == "cabin_2"


@pytest.mark.parametrize(("others", "words", "model_calls"), [
    ([], "我把封条拿起来，底片你打算怎么办？", 2),
    ([], "我在心里想：底片你打算怎么办？", 0),
    ([], "赵明远，底片你打算怎么办？", 2),
    (["zhao"], "底片你打算怎么办？", 2),
])
def test_unreadable_intent_does_not_guess_conversational_targets_or_swallow_actions(train, others, words, model_calls):
    world = train.world_state
    world.state.setdefault("relocations", {}).update({who: "cabin_2" for who in ["shen", *others]})
    model = UnreadableIntentModel()

    assert DMAgent(model, "gemma").propose(world.dm_view(), [], words) == {"action": "dm_adjudicate"}

    assert model.intents == model_calls
    assert not model.questions
    assert train.turn_counter == 0


def test_a_transport_failure_is_not_reclassified_as_unreadable_intent(train):
    world = train.world_state
    world.state.setdefault("relocations", {})["shen"] = "cabin_2"
    train._store(world, train.get_transcript_entries(), train.turn_counter)

    class UnavailableModel(UnreadableIntentModel):
        def call(self, *args, **kwargs):
            raise AdventureError("模型服务暂不可用。")

    model = UnavailableModel()
    train.registry.client = model

    with pytest.raises(AdventureError, match="模型服务暂不可用"):
        train.process_turn("底片你打算怎么办？")

    assert not model.questions
    assert train.turn_counter == 0


def test_unreadable_intent_can_recover_a_private_named_question_with_a_bystander(train):
    inspect(train, "inspect_letter")
    move(train, "corridor")
    private_witness(train)
    world = train.world_state
    world.state.setdefault("relocations", {})["zhao"] = "cabin_2"
    train._store(world, train.get_transcript_entries(), train.turn_counter)
    model = UnreadableIntentModel(["在我身上。别问了。"])
    train.registry.client = model
    zhao_before = train.world_state.npc_view("zhao")["memory"]

    result = train.process_turn("我低声问沈微：底片你打算怎么办？", include_details=True)

    assert result["trace"]["dm"]["intent_source"] == "dialogue_fallback"
    assert result["npc_lines"][0]["text"] == "在我身上。别问了。"
    assert train.world_state.npc_view("zhao")["memory"] == zhao_before
    assert not train.world_state.knows("zhao", "f_shen_film")


def read_scene(engine):
    choose(engine, "talk", "chen")
    assert engine.world_state.knows("player", "f_patrol_0130")
    inspect(engine, "ask_chen_open_cabin3")
    move(engine, "cabin_3")
    inspect(engine, "inspect_cabin3_window")
    inspect(engine, "inspect_cabin3_medcase")
    move(engine, "corridor")


def prepare_accusation(engine, *, testify=True):
    inspect(engine, "hide_bloody_key")
    inspect(engine, "inspect_letter")
    move(engine, "corridor")
    read_scene(engine)
    private_witness(engine)
    inspect(engine, "bring_shen_testify")
    move(engine, "corridor")
    if testify:
        inspect(engine, "shen_testify_to_chen")


def speak_with_proposal(engine, words, proposal):
    class ProposalModel:
        def call(self, *args, **kwargs):
            return json.dumps(proposal, ensure_ascii=False)

    engine.registry.client = ProposalModel()
    return engine.process_turn(words, include_details=True)


@pytest.mark.parametrize("proposal", [
    {"action": "story_rule", "rule": "accuse_zhao_to_chen", "target": "chen", "destination": "cabin_3"},
    {"action": "story_rule", "rule": "accuse_zhao_to_chen", "target": "chen"},
])
def test_accusation_at_the_deadline_keeps_the_player_with_chen(train, proposal):
    prepare_accusation(train)
    world = train.world_state
    world.state["clock"] = 128
    train._store(world, train.get_transcript_entries(), train.turn_counter)

    result = speak_with_proposal(train, ACCUSATION_WITH_SOURCE, proposal)

    assert train.world_state.location == "corridor"
    assert train.world_state.clock == 130
    assert result["world_view"]["deadline_choice"]["label"] == "铁警登车"
    assert result["trace"]["dm"]["proposed_steps"] == ["story_rule"]
    assert not result["trace"]["world_diff"]["rejected_actions"]
    final = choose(train, "appointment", "present_evidence")["world_view"]
    assert final["ending"]["title"] == "隧道尽头的证人"


def test_separate_model_step_cannot_turn_an_evidence_source_into_travel(train):
    prepare_accusation(train)
    words = "我把从3号包厢床底撕下的封条递给老陈。我要举证指认赵明远！"
    proposal = {"action": "sequence", "steps": [
        {"action": "move", "destination": "cabin_3", "source_text": "从3号包厢床底"},
        {"action": "story_rule", "rule": "accuse_zhao_to_chen", "source_text": "我要举证指认赵明远！"},
    ]}

    result = speak_with_proposal(train, words, proposal)

    assert train.world_state.location == "corridor"
    assert result["trace"]["dm"]["proposed_steps"] == ["story_rule"]
    assert not result["trace"]["world_diff"]["rejected_actions"]


def test_named_destination_still_controls_an_explicit_trip_before_accusation(train):
    prepare_accusation(train)
    move(train, "dining_link")
    world = train.world_state
    world.state["clock"] = 124
    train._store(world, train.get_transcript_entries(), train.turn_counter)
    proposal = {"action": "story_rule", "rule": "accuse_zhao_to_chen", "destination": "cabin_3"}

    result = speak_with_proposal(train, "我先去走廊，再告诉老陈。" + ACCUSATION_WITH_SOURCE, proposal)

    assert train.world_state.location == "corridor"
    assert result["trace"]["dm"]["proposed_steps"] == ["move", "story_rule"]
    assert not result["trace"]["world_diff"]["rejected_actions"]


def test_source_reference_never_moves_the_player_for_an_offstage_accusation(train):
    move(train, "corridor")
    move(train, "dining_link")
    clock = train.world_state.clock
    proposal = {"action": "story_rule", "rule": "accuse_zhao_to_chen", "destination": "cabin_3"}

    result = speak_with_proposal(train, ACCUSATION_WITH_SOURCE, proposal)

    assert train.world_state.location == "dining_link"
    assert train.world_state.clock == clock
    assert "得回到软卧走廊" in result["narration"]
    assert not result["npc_lines"]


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
def test_blood_key_signed_routes_reach_their_ending_after_the_0210_choice(train, route, ending):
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
    arrival = result["world_view"]
    assert not arrival["finished"] and arrival["minute"] == 130
    assert arrival["deadline_choice"]["label"] == "铁警登车"
    final = choose(train, "appointment", "comply")["world_view"]
    assert final["finished"] and final["minute"] == 130
    assert final["ending"]["title"] == ending
    assert final["ending"]["afterword"]["label"] == "天亮之后"


def test_last_minute_invitation_opens_a_final_choice_without_extra_travel(train):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    move(train, "dining_link")
    world = train.world_state
    world.state["clock"] = 129
    train._store(world, train.get_transcript_entries(), train.turn_counter)
    before = train.get_world_view()
    invitation = next(option for option in before["action_options"] if option["target_id"] == "invite_shen_cabin2")
    assert before["remaining_minutes"] == 1
    assert invitation["minutes"] == 1 and invitation["reaches_deadline"]

    closing = inspect(train, "invite_shen_cabin2")
    assert "谁是 2 号包厢的周沉" in closing["narration"]
    arrived = closing["world_view"]
    assert not arrived["finished"] and arrived["minute"] == 130
    assert arrived["location"]["connections"] == []
    assert {option["target_id"] for option in arrived["action_options"]} == {"comply"}
    assert arrived["inventory"] == before["inventory"]
    reopened = GameEngine(str(train.story_dir), conversation_id=train.session_id,
                          llm=TrainModel(), action_secret="blood-key-test")
    assert reopened.get_world_view() == arrived

    blocked = train.process_turn("我去二号包厢找沈微", include_details=True)
    assert blocked["world_view"]["deadline_choice"] == arrived["deadline_choice"]
    assert blocked["world_view"]["location"]["id"] == "dining_link"
    assert blocked["world_view"]["inventory"] == arrived["inventory"]
    assert blocked["trace"]["world_diff"]["rejected_actions"] == ["deadline_choice (blocked)"]
    missing_key = train.process_turn("把钥匙交给铁警", include_details=True)
    assert missing_key["trace"]["world_diff"]["rejected_actions"] == ["deadline_choice (blocked)"]
    assert not missing_key["world_view"]["finished"]
    assert train.world_state._holder("bloody_key") == "cabin_2_hidden"
    final = train.process_turn("配合搜身")
    assert final["world_view"]["ending"]["title"] == "侥幸过关"
    assert final["world_view"]["minute"] == 130


def test_complete_evidence_can_be_submitted_to_police_after_the_deadline(train):
    prepare_accusation(train)
    arrival = choose(train, "appointment", "corridor")
    assert arrival["world_view"]["minute"] == 130
    assert not train.world_state.flags.get("zhao_exposed")
    final = choose(train, "appointment", "present_evidence")
    assert final["world_view"]["ending"]["title"] == "隧道尽头的证人"


def test_a_late_accusation_does_not_create_missing_evidence(train):
    move(train, "corridor")
    arrival = train.process_turn("我在软卧走廊等到02:10。")["world_view"]
    assert {option["target_id"] for option in arrival["action_options"]} == {"hand_over_key", "comply"}
    result = train.process_turn("当众指认赵明远")
    assert "另起一行，记下你指认的人" in result["narration"]
    assert "先验你身上的东西" in result["narration"] and "记性不错" not in result["narration"]
    assert result["world_view"]["ending"]["title"] == "铁窗末班车"
    assert not train.world_state.flags.get("zhao_exposed")


def test_deadline_can_call_a_present_witness_before_the_final_accusation(train):
    prepare_accusation(train, testify=False)
    arrival = train.process_turn("我在软卧走廊等到02:10。")["world_view"]
    assert {option["target_id"] for option in arrival["action_options"]} == {"present_evidence", "call_witness", "comply"}
    assert not train.world_state.knows("chen", "f_shen_witness_plant")

    called = choose(train, "appointment", "call_witness")
    closing = called["world_view"]
    assert "我看见赵明远进了 3 号" in called["narration"]
    assert closing["minute"] == 130 and not closing["finished"]
    assert train.world_state.knows("chen", "f_shen_witness_plant")
    assert {option["target_id"] for option in closing["action_options"]} == {"present_evidence", "comply"}

    blocked = train.process_turn("请沈微作证", include_details=True)
    assert blocked["trace"]["world_diff"]["rejected_actions"] == ["deadline_choice (blocked)"]
    assert not blocked["world_view"]["finished"]
    assert choose(train, "appointment", "present_evidence")["world_view"]["ending"]["title"] == "隧道尽头的证人"


def test_deadline_cannot_call_a_witness_in_another_compartment(train):
    prepare_accusation(train, testify=False)
    move(train, "dining_link")
    arrival = train.process_turn("我在餐车过道等到02:10。")["world_view"]
    assert arrival["location"]["id"] == "dining_link"
    assert {option["target_id"] for option in arrival["action_options"]} == {"present_evidence", "comply"}

    blocked = train.process_turn("看向沈微", include_details=True)
    assert blocked["trace"]["world_diff"]["rejected_actions"] == ["deadline_choice (blocked)"]
    assert not train.world_state.knows("chen", "f_shen_witness_plant")
    assert not blocked["world_view"]["finished"]
    final = choose(train, "appointment", "present_evidence")
    assert final["world_view"]["ending"]["title"] == "侥幸过关"
    assert "周先生，记性不错" in final["narration"]
    assert not train.world_state.flags.get("shen_testified_police")


@pytest.mark.parametrize(("call_witness", "has_seal"), [(True, True), (False, True), (False, False)])
def test_cabin_two_deadline_can_hear_the_witness_but_still_requires_the_seal(train, call_witness, has_seal):
    inspect(train, "hide_bloody_key")
    inspect(train, "inspect_letter")
    move(train, "corridor")
    read_scene(train)
    move(train, "dining_link")
    inspect(train, "invite_shen_cabin2")
    move(train, "corridor")
    move(train, "cabin_2")
    world = train.world_state
    world.state["clock"] = 128
    if not has_seal:
        world._give("med_seal", "cabin_3")
    train._store(world, train.get_transcript_entries(), train.turn_counter)

    arrival = inspect(train, "trust_shen_private")["world_view"]
    assert arrival["minute"] == 130 and arrival["location"]["id"] == "cabin_2"
    assert {npc["id"] for npc in arrival["npcs"]} == {"shen"}
    assert {option["target_id"] for option in arrival["action_options"]} == {
        "present_evidence", "call_witness", "comply",
    }
    if call_witness:
        hearing = choose(train, "appointment", "call_witness")
        assert "警长，我看见赵明远进了 3 号" in hearing["narration"]
        assert not hearing["world_view"]["finished"] and hearing["world_view"]["minute"] == 130
        assert {option["target_id"] for option in hearing["world_view"]["action_options"]} == {
            "present_evidence", "comply",
        }

    final = choose(train, "appointment", "present_evidence")
    assert final["world_view"]["minute"] == 130
    assert final["world_view"]["ending"]["title"] == ("隧道尽头的证人" if has_seal else "侥幸过关")
    assert ("警长，我看见赵明远进了 3 号" in final["narration"]) == (has_seal and not call_witness)
    assert train.world_state.flags.get("shen_testified_police", False) is has_seal
    assert not train.world_state.knows("chen", "f_shen_witness_plant")


def test_deadline_can_take_physical_custody_of_the_key(train):
    arrival = train.process_turn("在2号包厢等到02:10。")["world_view"]
    assert arrival["minute"] == 130
    assert train.world_state._holder("bloody_key") == "player"
    handed_over = choose(train, "appointment", "hand_over_key")

    assert "你把黄铜钥匙递给警长" in handed_over["narration"]
    assert train.world_state._holder("bloody_key") == "railway_police"
    assert train.world_state.flags["key_confiscated"]
    assert handed_over["world_view"]["ending"]["title"] == "铁窗末班车"


@pytest.mark.parametrize("stream", [False, True])
def test_failed_accusation_publishes_hint_separately_from_the_story(train, stream, monkeypatch):
    move(train, "corridor")
    proposal = {"action": "story_rule", "rule": "accuse_zhao_to_chen", "target": "chen"}
    monkeypatch.setattr(train.registry.client, "call", lambda *args, **kwargs: json.dumps(proposal))
    request = {"player_text": "老陈，我要举证指认赵明远！", "request_id": "accusation-hint"}
    hint = "先勘察 3 号包厢的暗窗。"
    if stream:
        events = list(train.stream_turn(**request))
        assert [event["text"] for event in events if event["type"] == "hint"] == [hint]
        assert all(hint not in event["text"] for event in events if event["type"] == "narration")
        result = events[-1]
    else:
        result = train.process_turn(**request)

    assert result["hint"] == hint
    assert "光凭推测我不能扣人" in result["narration"] and hint not in result["narration"]
    assert all(hint not in entry["text"] for entry in result["turn_entries"])
    assert not result["world_view"]["finished"]
    assert not train.world_state.flags.get("zhao_exposed")


def test_shoe_stash_does_not_silently_use_the_mattress(train):
    result = train.process_turn("把钥匙上的血用手帕擦掉，塞进鞋垫底下", include_details=True)
    assert "搜身的人让你脱鞋就找得着" in result["narration"]
    assert train.world_state._holder("bloody_key") == "player"
    assert not train.world_state.flags.get("key_hidden")
    assert result["world_view"]["minute"] == 100
    assert result["trace"]["dm"]["intent_source"] == "rule"


@pytest.mark.parametrize("proof", ["letter", "thread"])
def test_witness_discloses_to_player_privately_without_teaching_bystander(train, proof):
    if proof == "letter":
        inspect(train, "inspect_letter")
    move(train, "corridor")
    if proof == "thread":
        move(train, "cabin_3")
        inspect(train, "inspect_cabin3_window")
        move(train, "corridor")
    move(train, "dining_link")
    answer = choose(train, "talk", "shen")
    assert not {"f_shen_witness_plant", "f_shen_film"} & {
        clue["id"] for clue in answer["world_view"]["clues"]
    }
    inspect(train, "invite_shen_cabin2")
    move(train, "corridor")
    move(train, "cabin_2")
    private = inspect(train, "trust_shen_private")
    narration = private["narration"]
    beats = ("信是我寄的", "3 号窗扣勾的", "底片在我身上", "手一直在抖")
    assert [narration.index(beat) for beat in beats] == sorted(narration.index(beat) for beat in beats)
    assert ("断口严丝合缝" in narration) == (proof == "letter")
    assert "砸伤" not in narration
    witness, = [clue["text"] for clue in private["world_view"]["clues"] if clue["id"] == "f_shen_witness_plant"]
    assert "听见林牧喊了一声" in witness

    for fact in ("f_shen_witness_plant", "f_shen_film"):
        assert train.world_state.knows("player", fact)
        assert not train.world_state.knows("zhao", fact)


@pytest.mark.parametrize("number", ["3", "三"])
def test_asking_for_the_named_keys_whereabouts_uses_authored_testimony(train, number):
    move(train, "corridor")
    answer = ask_witness(train, "chen", f"问老陈{number}号钥匙的下落")

    assert "备用钥匙锁在我值班室里" in answer["npc_lines"][0]["text"]
    assert train.world_state.knows("player", "f_key_missing")


@pytest.mark.parametrize(("proof", "public"), [(True, False), (False, False), (True, True)])
def test_shen_cuff_comparison_respects_proof_and_listeners(train, proof, public):
    if proof:
        inspect(train, "inspect_letter")
    move(train, "corridor")
    move(train, "dining_link")
    if not public:
        inspect(train, "invite_shen_cabin2")
        move(train, "corridor")
        move(train, "cabin_2")
    answer = ask_witness(train, "shen", SHEN_EVIDENCE_QUESTION,
                         npc_reply="这儿人多，改天说吧。" if public else None)

    assert not train.world_state.knows("zhao", "f_shen_film")
    assert train.world_state.knows("player", "f_shen_film") == (proof and not public)
    assert train.world_state.knows("player", "testimony:shen_guards_film") == (not proof and not public)
    assert ("劣药底片已经在我身上" in answer["npc_lines"][0]["text"]) == (proof and not public)


@pytest.mark.parametrize("question", [
    "老陈，你刚才巡厢记了什么？断电前到底谁去过三号包厢？",
    "老陈，刚才你巡厢的时候看到什么没有？3号包厢的门是谁锁的，断电前走廊里还有谁走动过？",
    "断电前到底谁去过三号包厢？",
])
def test_past_room_questions_stay_with_the_witness(train, question):
    move(train, "corridor")
    result = train.process_turn(question, include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert [line["npc_id"] for line in result["npc_lines"]] == ["chen"]
    assert train.world_state.knows("player", "f_patrol_0130")


def test_explicit_trip_and_past_room_question_are_separate(train):
    words = "我去软卧走廊，问老陈：断电前到底谁去过三号包厢？"
    result = train.process_turn(words, include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["move", "talk"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert train.world_state.knows("player", "f_patrol_0130")


def test_named_single_question_about_a_room_does_not_move(train):
    move(train, "corridor")
    result = train.process_turn("老陈，三号包厢里有什么？", include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["talk"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert [line["npc_id"] for line in result["npc_lines"]] == ["chen"]


@pytest.mark.parametrize("invitation", [
    "低声约沈微回2号包厢私聊",
    "请沈微去二号包厢单独谈谈。",
])
def test_spoken_rendezvous_moves_only_the_invitee(train, invitation):
    move(train, "corridor")
    move(train, "dining_link")
    result = train.process_turn(invitation, include_details=True)

    assert result["trace"]["dm"]["proposed_steps"] == ["story_rule"]
    assert not result["trace"]["world_diff"]["rejected_actions"]
    assert result["world_view"]["location"]["id"] == "dining_link"
    assert train.world_state.positions()["shen"] == "cabin_2"
    assert not train.world_state.knows("zhao", "f_shen_witness_plant")


def test_spoken_rendezvous_cannot_reach_a_remote_invitee(train):
    move(train, "corridor")
    result = train.process_turn("低声约沈微回2号包厢私聊", include_details=True)

    assert result["trace"]["world_diff"]["rejected_actions"] == ["story_rule (blocked)"]
    assert result["world_view"]["location"]["id"] == "corridor"
    assert train.world_state.positions()["shen"] == "dining_link"
    assert not result["npc_lines"]
