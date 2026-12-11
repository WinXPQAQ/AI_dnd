import json
from pathlib import Path
from shutil import copy

import pytest

from dialogue_platform import DialoguePlatform, _scene_reply
from game_engine import GameEngine
from test_actor_boundaries import SceneModel, answer, ruling_for
from test_blood_key_story import inspect, move, train
from test_scenario_framework import new_world


@pytest.mark.parametrize("fence", ["{payload}", "```json\n{payload}\n```"])
def test_terminal_reply_object_preserves_only_the_decoded_dialogue(fence):
    action = {"action": "decline"}
    payload = json.dumps({"text": "改天再谈。", "proposed_action": action}, ensure_ascii=False)
    raw = f"我想想。\n{fence.format(payload=payload)}"

    assert _scene_reply([raw], set(), "要答应吗？", "", "") == (("改天再谈。",), action)
    ordinary = "纸条上抄着：{左舷}。"
    assert _scene_reply([ordinary], set(), "纸上写了什么？", "", "") == ([ordinary], None)


@pytest.mark.parametrize("tail", [
    '{"text":"可以","proposed_action":{"action":"testify","fact_ids":["exam"]}',
    '{"text":"可以","proposed_action":null,"proposed_action":{"action":"decline"}}',
    '{"text":"可以"}\n{"proposed_action":{"action":"decline"}}',
    '```json\n{"text":"可以"}\n```\n下面还有一句。',
    '{"text":"可以。你的fact_ids已经更新。"}',
    '答复：proposed_action = testify',
    '"text":"我有事说"',
])
def test_protocol_fragments_are_rejected_instead_of_used_as_speech(tail):
    with pytest.raises(ValueError):
        _scene_reply(["我得想想。\n", tail], set(), "要答应吗？", "", "")


@pytest.mark.parametrize(("speaker", "location", "heard", "raw", "fact", "canon"), [
    ("chen", "corridor", "问老陈3号钥匙的下落",
     '这钥匙……我记得挺清楚的。咱们车上备用钥匙都归值班长保管，他一般放在软卧段的巡检记录本里。'
     '但现在值班长不在，我没看见记录本，钥匙也找不着。\n\n'
     '{"text":"备用钥匙通常由值班长保管，但现在记录本和钥匙都不在。",'
     '"proposed_action":{"action":"testify","fact_ids":["f_key_missing"]}}',
     "f_key_missing", "备用钥匙锁在我值班室里"),
    ("shen", "cabin_2",
     "沈微，门关好了，这里没外人。我把匿名信、半张旧合影，还有从窗扣取下的酒红丝绒线头全摊开给你看——"
     "你袖口的勾丝对得上，说实话吧，刚才到底发生了什么？",
     '你找上我，还真有点意思。这些东西…看来你比我想象中更上心了。\n\n'
     '好吧，既然你都这么说了，我告诉你实话。刚才在餐车，我和赵明远聊了几句，他想从我这儿打探点消息，我没给他。'
     '然后我就回了包厢，没再注意那边的事。\n\n'
     '不过说起来，林牧那家伙…当年办康宁医药那案子，得罪了不少人。现在想想，这事儿没那么简单。\n\n'
     '对了，你手里的底片，是关于什么的？\n'
     '{"text":"","proposed_action":{"action":"testify","fact_ids":["f_shen_film"]}}',
     "f_shen_film", "那卷劣药底片已经在我身上"),
])
def test_captured_blood_key_reply_commits_authorized_testimony(speaker, location, heard, raw, fact, canon):
    world = new_world("blood_key")
    world.state.update(location=location, relocations={speaker: location})
    topic = world.seed["questions"][fact]
    # Use the exact captured output while forcing the reply through the model
    # path. Authored recognition of the input is exercised separately.
    world.seed["questions"] = {
        fact: {**topic, "disclosure_mentions": [], "mentions": [],
               "subjects": [heard.rstrip("。！？?!")], "questions": []},
    }
    if speaker == "shen":
        world.learn("f_letter_linmu", "player", "看过匿名信")
    model = SceneModel(voices=[[raw[:40], raw[40:]]])
    proposal = {"action": "talk", "target": speaker, "utterance": heard}

    lines, _, windows = answer(world, model, proposal, heard)

    assert len(lines) == 1 and canon in lines[0]
    assert "proposed_action" not in lines[0] and fact not in lines[0]
    assert world.knows("player", fact) and not world.knows("zhao", fact)
    assert windows[0]["raw_output"] == raw and windows[0]["proposed_action"] == "testify"
    assert windows[0]["guardrail"]["status"] == "passed"


def test_mixed_reply_cannot_disclose_testimony_in_front_of_a_bystander():
    world = new_world("blood_key")
    world.state.update(location="dining_link", relocations={"shen": "dining_link"})
    world.learn("f_letter_linmu", "player", "看过匿名信")
    raw = '我有消息。\n{"text":"","proposed_action":{"action":"testify","fact_ids":["f_shen_film"]}}'
    model = SceneModel(voices=[[raw], ["这事我不便说。"]])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "shen"}, "沈微，有什么能告诉我？")

    assert lines == ["这事我不便说。"]
    assert not world.knows("player", "f_shen_film") and not world.knows("zhao", "f_shen_film")
    assert windows[0]["guardrail"]["status"] == "retried"


def test_padded_player_echo_is_not_an_answer():
    heard = "到底药和信哪边更急、是谁寄的、为什么船上只能上一件啊？"
    echo = "嗯，我听到了，你问的是药和信哪个更急，是谁寄的，以及为什么船上只能上一件。"
    with pytest.raises(ValueError, match="重复了玩家"):
        _scene_reply([echo], set(), heard, "", "")

    reply = "船上只能上一件。先问诊所什么时候要货。"
    assert _scene_reply([reply], set(), heard, "", "") == ([reply], None)


@pytest.mark.parametrize("line", ["只只能带一件货。", "两边都都照顾到。", "两边都都都照顾到。"])
def test_stutter_is_rejected_without_blocking_natural_reduplication(line):
    with pytest.raises(ValueError, match="卡顿"):
        _scene_reply([line], set(), "这趟怎么走", "", "")

    reply = "慢慢走，先看看水面。这里的船只只能靠左。"
    assert _scene_reply([reply], set(), "这趟怎么走", "", "") == ([reply], None)


def test_prior_npc_line_is_retried_before_publishing():
    world = new_world("tidepost")
    world.record_dialogue("yu", "今天风向一直在变，我得先看清栈桥边的绳结。", ["yu"])
    model = SceneModel(voices=[["那今天风向一直在变，我得先看清栈桥边的绳结。"], ["外头风大，先把袖口扎紧。"]])
    before_facts = dict(world.state["facts"])
    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，你觉得今天冷不冷？")

    assert lines == ["外头风大，先把袖口扎紧。"]
    assert windows[0]["guardrail"] == {"status": "retried", "reason": "台词重复了角色的上一句。"}
    assert len(model.requests) == 2
    assert world.state["facts"] == before_facts


def test_short_prior_npc_line_is_retried():
    world = new_world("tidepost")
    world.record_dialogue("yu", "先看潮水。", ["yu"])
    model = SceneModel(voices=[["先看潮水！"], ["去栈桥看看。"]])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，接下来呢？")

    assert lines == ["去栈桥看看。"]
    assert windows[0]["guardrail"]["status"] == "retried"


@pytest.fixture
def landed_tidepost():
    world = new_world("tidepost")
    world.state.update(location="opposite", clock=1018)
    world.apply({"action": "wait", "until_minute": 1020}, "等到十七点。")
    assert world.clock == 1028
    return world


@pytest.mark.parametrize("stale", [
    "潮门要合了，十七点之后就没船了。你问这儿？就是别耽搁，快走。",
    "十七点潮门就合了，再耽搁可就过不来了。",
    "潮水退了，这会儿就别想着过河了。码头那边阿佟正忙着收推车，帆布棚也快要关了。你要是还有东西要送，得等明早涨潮。",
])
def test_after_landing_time_or_tide_hallucination_is_retried_then_replaced(landed_tidepost, stale):
    cutoff = landed_tidepost.state["facts"]["cutoff"]["text"]
    model = SceneModel(voices=[[stale], [stale]])

    lines, _, windows = answer(landed_tidepost, model, {"action": "talk", "target": "qiao"}, "眼下有什么需要留意的？")

    assert lines == ["船已经靠岸了。今晚这趟算是走完了。"]
    assert windows[0]["guardrail"]["status"] == "fallback"
    assert len(model.requests) == 2
    view = json.loads(model.requests[0][-1]["content"])["角色视角"]
    fact = next(row for row in view["allowed_facts"] if row["id"] == "cutoff")
    assert "十七点已经过了" in fact["text"] and fact["text"] != cutoff
    assert landed_tidepost.state["facts"]["cutoff"]["text"] == cutoff


def test_a_historical_cutoff_stays_publishable_after_landing(landed_tidepost):
    history = "刚才十七点潮门就合了。船已经靠岸，别着急。"
    model = SceneModel(voices=[[history]])

    lines, _, windows = answer(landed_tidepost, model, {"action": "talk", "target": "qiao"}, "眼下有什么需要留意的？")

    assert lines == [history] and windows[0]["guardrail"]["status"] == "passed"


def test_past_fact_rewording_respects_the_current_audience(landed_tidepost):
    landed_tidepost.state["relocations"]["tong"] = "opposite"
    model = SceneModel(voices=[["都到岸了，好好歇一歇。"]])

    answer(landed_tidepost, model, {"action": "talk", "target": "qiao"}, "眼下有什么需要留意的？")

    view = json.loads(model.requests[0][-1]["content"])["角色视角"]
    assert all(row["id"] != "cutoff" for row in view["allowed_facts"])


@pytest.mark.parametrize(("voices", "direction"), [
    ([["我只", "只能说不知道。"], ["这事我都", "都都没听见过。"]], None),
    ([["有消息。\n{\"proposed_", "action\":{\"action\":\"testify\"}"], ["里面的fact_ids不能说。"]], None),
    ([[], ["   "]], "小余顿了顿，没有接话。"),
    ([['{"text":"","proposed_action":{"action":"decline"}}'], ["   "]], "小余顿了顿，没有接话。"),
    ([["哎哟，外头冷。"], ["放心，为您拿一件。"]], "小余顿了顿，没有接话。"),
])
def test_stream_publishes_only_clean_fallback_after_two_bad_replies(tmp_path, voices, direction):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for file in source.glob("*.json"):
        copy(file, tmp_path)
    model = SceneModel(reply='{"action":"talk","target":"yu"}', voices=voices)
    engine = GameEngine(tmp_path, llm=model)
    facts = engine.world_state.to_dict()["facts"]
    memory_count = len(engine.world_state.to_dict()["memories"]["yu"])

    streamed = list(engine.stream_turn("小余，你早上喝什么？", include_details=True))
    entry = engine.session_payload()["entries"][-1]
    if direction is not None:
        assert not [event for event in streamed if event["type"] in {"npc_chunk", "npc_line_end"}]
        assert {"type": "narration", "text": direction} in streamed
        assert streamed[-1]["npc_lines"] == []
        assert entry["kind"] == "dm" and entry["text"] == direction
        memory = engine.world_state.to_dict()["memories"]["yu"][memory_count:]
        assert not any(row["speaker"] == "小余" or row["text"] == direction for row in memory)
    else:
        chunks = [event["text"] for event in streamed if event["type"] == "npc_chunk"]
        end, = [event for event in streamed if event["type"] == "npc_line_end"]
        assert chunks == ["这件事我说不准。你想具体问哪一桩？"]
        assert end["npc_id"] == "yu" and "text" not in end
        assert streamed[-1]["npc_lines"][0]["text"] == entry["text"] == chunks[0]

    assert streamed[-1]["trace"]["npcs"][0]["guardrail"]["status"] == "fallback"
    assert len(model.requests) == 3
    assert engine.world_state.to_dict()["facts"] == facts


def test_blank_first_reply_retries_before_publishing_the_line():
    world = new_world("tidepost")
    model = SceneModel(voices=[[" "], ["先把袖口扎紧。"]])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，今天冷不冷？")

    assert lines == ["先把袖口扎紧。"]
    assert windows[0]["guardrail"]["status"] == "retried"
    assert len(model.requests) == 2


@pytest.mark.parametrize("raw", [
    "门开着。……哎哟，你自己推吧。",
    '门开着。\n{"text":"哦，门开着。","proposed_action":{"action":"decline"}}',
    "没问题，我替您看着。",
    "我之所以站这里……是因为看得见窗外。",
    "雨就这么下吧，鞋湿了啊。",
    "今晚这风绝了。",
    "门开着。雨下着。窗关着。",
    "天刚黑的时候雨才落下来，河面一片白，堤上也一点灯都看不清，连近处的船都看不到桅杆，远处的人影早看不见。",
])
def test_voice_constraints_validate_only_the_reply_selected_for_publication(raw):
    world = new_world("tidepost")
    model = SceneModel(voices=[[raw], ["门没锁。先把袖口扎紧。"]])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，今天冷不冷？")

    assert lines == ["门没锁。先把袖口扎紧。"]
    assert windows[0]["guardrail"]["status"] == "retried"
    assert windows[0]["raw_output"] == raw


def test_blood_key_chen_observes_fixed_voice_without_getting_unconfirmed_facts():
    world = new_world("blood_key")
    world.state["location"] = "corridor"
    model = SceneModel(voices=[["大概还会下雨。"], ["周先生，窗外还在下雨。"]])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "chen"}, "老陈，外面冷不冷？")

    assert lines == ["周先生，窗外还在下雨。"]
    assert windows[0]["guardrail"]["status"] == "retried"
    instruction = model.requests[0][0]["content"]
    assert all(phrase in instruction for phrase in ("至多四十字", "allowed_facts", "称玩家为周先生"))
    assert "先正面回应玩家问的那件事" in instruction


@pytest.mark.parametrize("reply", ["老张先生，雨还在下。", "凌晨四点二十分。窗外还在下雨。"])
def test_blood_key_keeps_the_current_clock_and_player_address(reply):
    world = new_world("blood_key")
    world.state.update(location="corridor", clock=110)
    model = SceneModel(voices=[[reply], ["周先生，凌晨一点五十。"]])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "chen"}, "老陈，现在几点了？")

    assert lines == ["周先生，凌晨一点五十。"]
    assert windows[0]["guardrail"]["status"] == "retried"


def test_ember_road_taren_cannot_invent_how_long_he_guarded_the_archive():
    world = new_world("ember_road")
    world.state["location"] = "archive"
    model = SceneModel(voices=[["快二十年了。"], ["很久了。水都换了几回声。"]])

    lines, _, windows = answer(
        world, model, {"action": "talk", "target": "taren"}, "塔任，你一个人守着这间档室多久了？",
    )

    assert lines == ["很久了。水都换了几回声。"]
    assert windows[0]["guardrail"]["status"] == "retried"


def test_key_custody_question_gets_chen_key_testimony_instead_of_repeating_his_patrol():
    world = new_world("blood_key")
    world.state["location"] = "corridor"
    world.learn("f_patrol_0130", "player", "老陈当面答复")
    model = SceneModel()

    lines, _, windows = answer(
        world, model, {"action": "ask", "target": "chen"}, "问老陈：林牧那把黄铜钥匙平时归谁保管？",
    )

    line, = lines
    assert "客人自己那把" in line and "一点三十五" not in line
    assert world.knows("player", "f_key_missing")
    assert windows[0]["source"] == "authored_testimony"
    assert not model.requests


def test_blood_key_chen_answers_the_full_blind_playtest_key_followup(train):
    inspect(train, "hide_bloody_key")
    move(train, "corridor")
    result = train.process_turn("老陈，你刚才说话时手一直在抖。那把3号钥匙，你到底知道多少？")

    line, = result["npc_lines"]
    assert "备用钥匙锁在我值班室里" in line["text"] and "客人自己那把" in line["text"]
    assert train.world_state.knows("player", "f_key_missing")
    assert train.world_state._holder("bloody_key") == "cabin_2_hidden"
    assert "回值班室取了备用钥匙" in inspect(train, "ask_chen_open_cabin3")["narration"]


@pytest.mark.parametrize(("treated", "description"), [(False, "还没裹伤"), (True, "已用干布裹实")])
def test_nira_projection_uses_the_current_treatment_state(treated, description):
    world = new_world("ember_road")
    world.state["location"] = "camp"
    world.state["flags"]["scout_ready"] = treated
    model = SceneModel(voices=[["灯放近些，让我看看。"]])

    answer(world, model, {"action": "talk", "target": "nira"}, "芮娜，你现在觉得怎样？")

    request, = model.requests
    view = json.loads(request[-1]["content"])["角色视角"]
    assert description in view["current_condition"]
    assert "current_condition" in request[0]["content"]


def test_requested_authored_testimony_does_not_initialize_the_npc_model():
    class UnavailableModel:
        def get_agent_runtime(self, name):
            pytest.fail(f"Authored testimony must not initialize {name}")

    world = new_world("tidepost")
    items = world.state["items"].copy()

    lines, _, windows = answer(world, UnavailableModel(), {"action": "talk", "target": "yu"}, "小余，邮袋又是谁的？")

    assert "青岬招考处" in lines[0]
    assert world.knows("player", "mail_address")
    assert world.state["items"] == items
    assert windows[0]["source"] == "authored_testimony" and windows[0]["model"] is None


def test_authored_testimony_checks_the_audience_again_before_committing(monkeypatch):
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    world.learn("mail_address", "tong", "验看邮袋")
    permitted = world.speech_disclosures

    def changing_audience(npc, listeners, candidates, words, **options):
        cards = permitted(npc, listeners, candidates, words, **options)
        world.state["facts"]["mail_address"]["sources"].pop("tong", None)
        return cards

    monkeypatch.setattr(world, "speech_disclosures", changing_audience)
    model = SceneModel()
    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，邮袋又是谁的？")

    assert "青岬招考处" not in lines[0]
    assert not world.knows("player", "mail_address") and not world.knows("tong", "mail_address")
    assert model.requests == []
    assert windows[0]["guardrail"]["status"] == "fallback"


def test_confirmed_authored_question_keeps_later_clauses_after_a_scene_beat():
    world = new_world("tidepost")
    model = SceneModel()
    ruling = {**ruling_for("yu"), "authored_question": True, "beats": ["门外传来汽笛声。"]}
    proposal = {"action": "ask", "target": "yu", "fact": "mail_address", "inquiry": "directions",
                "utterance": "今早是不是刚换班"}
    replies = list(DialoguePlatform(model).answers(
        world, proposal, ruling, "小余，今早是不是刚换班？邮袋又是谁的？（我在怀疑他）",
    ))

    assert "青岬招考处" in "".join(replies[0][2])
    assert world.knows("player", "mail_address")
    visible_text = world.npc_view("yu")["memory"][-1]["text"]
    assert "邮袋又是谁的" in visible_text and "我在怀疑他" not in visible_text
    assert model.requests == []
