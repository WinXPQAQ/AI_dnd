"""Model calls are replaced here so streaming, privacy, and disk commits are observable."""
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from game_engine import AdventureError, GameEngine, TurnConflict


class ScriptedModel:
    def __init__(self):
        self.proposal = {"action": "inspect", "destination": "forge"}
        self.plans = 0
        self.voices = []
        self.fail = False

    def call(self, messages, model, **kwargs):
        self.plans += 1
        return json.dumps(self.proposal, ensure_ascii=False)

    def call_stream(self, messages, model, **kwargs):
        payload = json.loads(messages[-1]["content"])
        if "角色视角" in payload:
            self.voices.append(payload)
        yield "一声"
        if self.fail:
            raise AdventureError("测试断流")
        yield "轻响。"


@pytest.fixture
def adventure(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "emberlight_demo_v1"
    for path in source.glob("*.json"):
        shutil.copy(path, tmp_path)
    model = ScriptedModel()
    engine = GameEngine(str(tmp_path), conversation_id="20261126_123000_test", llm=model)
    return engine, model


def test_disconnect_and_provider_error_leave_exact_previous_save(adventure):
    engine, model = adventure
    before = engine.snapshot_path.read_bytes()
    model.proposal = {"action":"ask", "destination":"forge", "target":"mira_blacksmith",
                      "utterance":"锁眼有过划痕吗"}
    stream = engine.stream_turn("去铁匠铺问米拉，锁眼有过划痕吗？", request_id="abc")
    assert next(stream)["type"] == "narration"  # authoritative event, already settled
    assert next(stream)["type"] == "npc_chunk"
    assert next(stream)["text"] == "轻响。"
    stream.close()
    assert engine.snapshot_path.read_bytes() == before
    model.fail = True
    with pytest.raises(AdventureError):
        engine.process_turn("去铁匠铺问米拉，锁眼有过划痕吗？", request_id="abc")
    assert engine.snapshot_path.read_bytes() == before
    model.fail = False
    result = engine.process_turn("去铁匠铺问米拉，锁眼有过划痕吗？", request_id="abc")
    assert result["world_view"]["location"]["id"] == "forge"
    assert result["turn_counter"] == 1


def test_old_and_new_engine_share_exactly_once_commit(adventure):
    engine, model = adventure
    intro = engine.play_opening_scene()
    assert intro and engine.get_transcript_entries()[0]["text"] == intro
    other = GameEngine(str(engine.story_dir), conversation_id=engine.session_id, llm=model)
    assert other.play_opening_scene() is None
    with ThreadPoolExecutor(max_workers=2) as executor:
        requests = [executor.submit(x.process_turn, "去铁匠铺", request_id="also-mine", expected_turn=0)
                    for x in (engine, other)]
        one, two = [r.result(timeout=8) for r in requests]
    assert model.plans == 1
    assert one == two and one["turn_counter"] == 1
    assert other.session_payload() == engine.session_payload()
    with pytest.raises(TurnConflict):
        engine.process_turn("换个行动", request_id="also-mine")
    with pytest.raises(TurnConflict):
        other.process_turn("换个行动", request_id="new", expected_turn=0)


def test_only_present_authorized_listeners_receive_secret(adventure):
    engine, model = adventure
    model.proposal = {"action": "introduce", "destination": "forge", "target": "mira_blacksmith",
                      "statement": "折耳狸", "utterance": "我叫折耳狸", "private": True}
    engine.process_turn("我走到铁匠铺，悄悄对米拉说我叫折耳狸。")
    assert not any(p["角色视角"]["id"] == "village_head" for p in model.voices)
    model.proposal = {"action": "ask", "destination": "tavern", "target": "accomplice_steward",
                      "utterance": "你知道我叫什么吗"}
    engine.process_turn("去酒馆问罗恩，你知道我叫什么吗？")
    rons = [p for p in model.voices if p["角色视角"]["id"] == "accomplice_steward"]
    assert rons and "折耳狸" not in json.dumps(rons, ensure_ascii=False)
    assert "折耳狸" in json.dumps(engine.world_state.npc_view("mira_blacksmith"), ensure_ascii=False)
    assert "dm_background" not in json.dumps(model.voices)
    assert "roleplay_notes" not in json.dumps(model.voices)


def test_legacy_archive_imports_recorded_lines_once(adventure):
    source, model = adventure
    old = source.story_dir / "20251217_221703_old"
    (old / "logs").mkdir(parents=True)
    (old / "npcs").mkdir()
    legacy = {"current_scene": {"location": {"id": "forge"}, "time": "黄昏"}}
    (old / "logs" / "initial_world_state.json").write_text(json.dumps(legacy))
    log = [{"type":"dm_intro", "text":"旧开场。", "timestamp":100},
           {"type":"player", "text":"门闩呢？", "timestamp":101},
           {"type":"npc_speak", "who":"mira_blacksmith", "text":"在内侧。", "timestamp":102}]
    (old / "app.log").write_text("\n".join(f"world_event[{row['type']}]: {row!r}" for row in log))
    (old / "npcs" / "mira_blacksmith.state.json").write_text(json.dumps(
        {"npc_id":"mira_blacksmith","memory":["赛伦记下了门闩的位置。"]}, ensure_ascii=False))
    engine = GameEngine(str(source.story_dir), conversation_id=old.name, llm=model)
    assert not engine.play_opening_scene()
    assert engine.turn_counter == 1
    assert [e["text"] for e in engine.get_transcript_entries()] == [e["text"] for e in log]
    assert engine.get_world_view()["location"]["id"] == "forge"
    assert "门闩" in json.dumps(engine.world_state.npc_view("mira_blacksmith"), ensure_ascii=False)
    assert not GameEngine(str(source.story_dir), conversation_id=old.name, llm=model).play_opening_scene()


def test_explicitly_unspoken_aside_cannot_be_quoted_to_an_npc():
    from dialogue_platform import audible_words

    text = "我怀疑哈兰藏着两把钥匙，嘴上只问米拉，箱子几时开的？"
    assert audible_words({"utterance":"哈兰藏着两把钥匙"}, text) == ""
    assert audible_words({"utterance":"箱子几时开的"}, text) == "箱子几时开的"
    assert audible_words({"utterance":"我怀疑哈兰"}, "我对米拉说：我怀疑哈兰。") == "我怀疑哈兰"
    assert audible_words({"utterance":"他是内应"}, "（他是内应）我问钥匙还在不在？") == ""


@pytest.mark.parametrize(("command", "guessed", "expected"), [
    ("我留在林边，等到午夜。", "intercept", {"action":"wait","until":"midnight"}),
    ("我去酒馆歇到天亮。", "move", {"action":"wait","until":"dawn"}),
    ("我再抄一行账，原件还给她。", "return", {"action":"copy","item":"ember_ritual_ledger"}),
    ("回铺子请她用铜丝绕个灯捻，施法续光。", "move", {"action":"prepare","item":"substitute_wick"}),
    ("我不抄账，我把封信还给她。", "return", {"action":"return"}),
    ("要是等到午夜会怎样？", "ask", {"action":"ask"}),
])
def test_literal_intent_boundaries(command, guessed, expected):
    from agents.dm_agent import explicit_action
    corrected = explicit_action({"action":guessed, "destination":"forge"}, command, {})
    assert all(corrected.get(k) == v for k, v in expected.items())


def test_authoritative_beats_reach_player_without_model_rewrite(adventure):
    engine, model = adventure
    model.proposal = {"action":"watch", "destination":"village_square"}
    result = engine.process_turn("我坐下，看他们彩排。")
    assert "轮" in result["narration"] and not result["npc_lines"]
    assert "轻响" not in result["narration"]
    reread = engine.get_transcript_entries()
    assert reread[-1]["text"] == result["narration"]

def test_departure_and_action_in_one_sentence():
    from agents.dm_agent import clean_entities

    view = {"characters":{"guard":{}}, "player":{"location":{"id":"cellar"}},
            "locations":{"chapel":"余烬礼拜堂","cellar":"礼拜堂地窖"}}
    proposal = {"action":"confront","target":"guard"}
    assert clean_entities(proposal, view, "我回礼拜堂找管钥匙的人。")["destination"] == "chapel"
    assert "destination" not in clean_entities(proposal, view, "我不回礼拜堂。")
    assert clean_entities(proposal, view, "我去礼拜堂地窖找人。")["destination"] == "cellar"


def test_mira_cannot_identify_an_unwitnessed_last_visitor(adventure):
    engine, model = adventure
    model.proposal = {"action":"ask","target":"mira_blacksmith","destination":"forge"}
    turn = engine.process_turn("我去米拉铁匠铺，问米拉昨晚最后一个进库的人是谁。")
    assert "备用钥匙谁来领" in turn["narration"] and not model.voices
    model.proposal = {"action":"ask","target":"mira_blacksmith","topic":"case","fact":"confession"}
    turn = engine.process_turn("米拉，你亲耳听见他的口供了吗？")
    assert "做不了证" in turn["narration"] and not model.voices
    assert not engine.world_state.knows("player","confession")


def test_helping_smith_is_not_going_to_rehearsal():
    from agents.dm_agent import explicit_action
    p=explicit_action({"action":"watch","destination":"village_square"},"帮米拉锻灯芯。",{})
    assert p=={"action":"prepare","item":"sunsteel_ingot"}


def test_private_aside_is_not_saved_to_a_bystander_if_the_referee_omits_private(adventure):
    engine,model=adventure
    model.proposal={"action":"ask","target":"grandmother","fact":"witness","utterance":"昨晚能从最后一排看见铁匠铺门口吗"}
    engine.process_turn("我在奶奶身边坐下，单独问她昨晚能从最后一排看见铁匠铺门口吗？")
    saved=json.loads(engine.snapshot_path.read_text())["world"]
    assert any("最后一排" in row["text"] for row in saved["memories"]["grandmother"])
    assert not any("最后一排" in row["text"] for row in saved["memories"]["village_head"])
    model.proposal={"action":"talk","target":"village_head","utterance":"日耀钢已经归还米拉。可以替她留个座吗？"}
    engine.process_turn("到村庄广场向奥尔德报告钢已归还，请他明天给小栀的奶奶留一个看得清的前排位子。")
    assert model.voices[-1]["听见的原话"].endswith("前排位子")
    assert "最后一排" not in str(model.voices[-1]["角色视角"]["memory"])


def test_misattributed_inspection_does_not_prompt_an_unheard_question(adventure):
    engine,model=adventure
    model.proposal={"action":"ask","target":"mira_blacksmith","destination":"forge","utterance":"锁眼有过划痕吗"}
    engine.process_turn("去铁匠铺查看锁眼")
    assert not model.voices


def test_named_question_and_named_recipient_remain_distinct_in_the_same_turn(adventure):
    engine, model = adventure
    model.proposal = {"action":"lend","target":"grandmother","item":"badge"}
    words="我蹲在小栀的奶奶身边，问她坐在哪儿最能看清孩子的脸，再把铜徽借给狼头孩子试试反光。"
    engine.process_turn(words)
    w=engine.world_state
    trace=[entry["intent"] for entry in w.state["turn_log"]]
    assert [(p["action"],p["target"]) for p in trace]==[("ask","grandmother"),("lend","kids_troupe")]
    assert w._holder("badge")=="kids_troupe" and w.state["loans"]["badge"]=="kids_troupe"
    assert any(m.get("对谁说")=="小栀的奶奶" and "坐在哪儿" in m["text"] for m in w.state["memories"]["grandmother"])
    assert w.flags["try_reflector"]


def test_immediate_trial_after_lending_executes_one_transfer_and_records_the_loan(adventure):
    engine,model=adventure
    model.proposal={"action":"improvise","target":"kids_troupe",
                    "effect":{"op":"give","item":"badge","target":"kids_troupe"}}
    words="我蹲下来把铜徽借给演狼的孩子，问他要不要现在试试，让我和奶奶看看最后一排能不能看见。"
    turn=engine.process_turn(words)
    w=engine.world_state
    steps=w.state["turn_log"]
    assert len(steps)==1 and steps[0]["outcome"]=="success"
    assert steps[0]["intent"]=={"action":"lend","item":"badge","target":"kids_troupe","trial":"try_reflector"}
    assert w.state["loans"]=={"badge":"kids_troupe"} and w._holder("badge")=="kids_troupe"
    assert "闪了两下" in turn["narration"] and "手边没有" not in turn["narration"]
    engine.process_turn("我向小栀要回铜徽。")
    assert engine.world_state._holder("badge")=="player"


def test_independent_question_after_loan_stays_with_its_borrower(adventure):
    engine,model=adventure
    model.proposal={"action":"improvise","target":"kids_troupe",
                    "effect":{"op":"give","item":"badge","target":"kids_troupe"}}
    engine.process_turn("我把铜徽借给演狼的孩子，问他昨晚谁在台前？")
    steps=engine.world_state.state["turn_log"]
    assert [(step["intent"]["action"],step["intent"]["target"]) for step in steps]==[
        ("lend","kids_troupe"),("ask","kids_troupe")]


def test_inviting_a_present_person_to_visit_someone_else_does_not_move_either(adventure):
    engine,model=adventure
    model.proposal={"action":"ask","target":"mira_blacksmith","destination":"forge"}
    result=engine.process_turn("问奶奶能不能陪我去找米拉，路上说说她听过的灯节往事。")
    w=engine.world_state
    assert w.state["turn_log"][-1]["intent"]=={"action":"invite","target":"grandmother","trip":None}
    assert w.location=="village_square" and "grandmother" in w.present and "mira_blacksmith" not in w.present
    assert w.seed["npcs"]["grandmother"]["decline_trip"] in result["narration"]
    assert result["narration"] in w.npc_view("grandmother")["memory"][-1]["text"]
    assert w.npc_view("mira_blacksmith")["memory"]==[]


def test_model_supplied_steps_use_bound_recipients_and_the_new_scene(adventure):
    engine, model = adventure
    first="我去礼拜堂找阿拉里克"
    second="我把铜徽借给祭司"
    engine.seed["npcs"]["priest_alaric"]["aliases"]=["祭司"]
    model.proposal = {"action":"move","destination":"chapel","steps":[
        {"source_text":first,"action":"move","destination":"chapel"},
        {"source_text":second,"action":"lend","target":"village_head","item":"badge"}]}
    engine.process_turn(first+"，"+second+"。")
    w=engine.world_state
    assert w.location=="chapel" and w._holder("badge")=="priest_alaric"
    assert w.state["loans"]["badge"]=="priest_alaric"


def test_pronoun_in_later_lending_step_uses_explicit_actor_and_only_borrower_can_return(adventure):
    engine, model = adventure
    model.proposal = {"action":"ask","target":"grandmother","utterance":"坐哪儿看得清"}
    words="我问奶奶坐哪儿看得清，再把铜徽借给她拿着。"
    engine.process_turn(words)
    assert engine.world_state._holder("badge")=="grandmother"
    assert engine.world_state.state["loans"]["badge"]=="grandmother"
    wrong = engine.process_turn("我向小栀要回铜徽。")
    assert all(p["id"]!="badge" for p in wrong["world_view"]["inventory"])
    engine.process_turn("我向奶奶要回铜徽。")
    assert engine.world_state._holder("badge")=="player"


def test_later_pronoun_does_not_rebind_to_a_different_person_when_the_actor_leaves(adventure):
    engine, model=adventure
    saved=json.loads(engine.snapshot_path.read_text())
    saved["world"]["clock"]=1195  # Grandmother goes home one minute later.
    engine.snapshot_path.write_text(json.dumps(saved))
    model.proposal={"action":"ask","target":"grandmother","utterance":"坐哪儿看得清"}
    engine.process_turn("我问奶奶坐哪儿看得清，再把铜徽借给她拿着。")
    w=engine.world_state
    assert "grandmother" not in w.present and w._holder("badge")=="player"
    last=w.state["turn_log"][-1]
    assert last["intent"]["target"]=="grandmother" and last["outcome"]=="blocked"


def test_player_can_help_a_person_sit_then_direct_the_next_question_to_her(adventure):
    engine, model=adventure
    # A stale hint from the model cannot send the question to the troupe.
    model.proposal={"action":"ask","target":"kids_troupe","utterance":"能否辨认现在的狼头"}
    engine.process_turn("我扶小栀的奶奶在最后一排坐下，问她能否辨认现在的狼头，请她挑一处喜欢的位置。")
    w=engine.world_state
    log=w.state["turn_log"]
    assert [(t["intent"]["action"],t["intent"].get("target")) for t in log]==[("story_rule","grandmother"),("ask","grandmother")]
    assert w.state["relationships"]["grandmother"]["helped"]
    assert any(m.get("对谁说")=="小栀的奶奶" and "能否辨认" in m["text"] for m in w.state["memories"]["grandmother"])


def test_following_a_trace_gets_to_the_scene_without_an_unasked_seizure(adventure):
    engine,model=adventure
    model.proposal={"action":"watch","destination":"village_square"}
    engine.process_turn("我在广场坐下看彩排。")
    assert engine.world_state._holder("sunsteel_ingot")=="cart"
    model.proposal={"action":"intercept","destination":"forest_edge","technique":"stealth"}
    result=engine.process_turn("先不睡了，我推开酒馆门，顺着一轻一重的铁轮声追去林边，避开泥里明显的车辙免得踩坏。")
    w=engine.world_state
    assert w.location=="forest_edge" and w.knows("player","cart_mark")
    assert w._holder("sunsteel_ingot")=="cart" and not any(p["id"]=="sunsteel_ingot" for p in result["world_view"]["inventory"])
    assert "caught" not in [clue["id"] for clue in result["world_view"]["clues"]]


def test_a_trial_attaches_the_badge_and_records_what_the_actual_observer_saw(adventure):
    engine,model=adventure
    model.proposal={"action":"ask","target":"kids_troupe","utterance":"奶奶坐在哪里"}
    engine.process_turn("我蹲下来问孩子奶奶坐在哪里，把铜徽别到他的纸狼额头，先去请奶奶从后排看看亮度。")
    w=engine.world_state
    assert w._holder("badge")=="kids_troupe" and w.flags["try_reflector"]
    assert any("闪了两下" in m["text"] for m in w.state["memories"]["grandmother"])


def test_shortened_model_clause_cannot_drop_the_negation_required_for_a_rule(tmp_path):
    source=Path(__file__).resolve().parents[1]/"data"/"stories"/"tidepost"
    for path in source.glob("*.json"):
        shutil.copy(path,tmp_path)
    model=ScriptedModel()
    engine=GameEngine(str(tmp_path),conversation_id="20261126_123000_test",llm=model)
    engine.process_turn("去帆布棚把防潮邮袋提起来。")
    model.proposal={"action":"move","destination":"office"}
    engine.process_turn("去潮尺邮所。")
    assert engine.world_state._holder("mail")=="player"
    for line in ("我不想把防潮邮袋交给小余保管。","可不可以把防潮邮袋交给小余保管？"):
        model.proposal={"action":"story_rule","rule":"keep_mail_sealed"}
        engine.process_turn(line)
        assert engine.world_state._holder("mail")=="player"
    engine.process_turn("我把防潮邮袋交给小余保管。")
    model.proposal={"action":"ask","steps":[
        {"action":"ask","source_text":"我先问小余关门时辰","target":"yu","utterance":"关门时辰"},
        {"action":"story_rule","rule":"wrap","source_text":"把邮袋改包"}]}
    engine.process_turn("我先问小余关门时辰，千万别把邮袋改包。")
    assert engine.world_state._holder("mail")=="yu" and "packet" not in engine.world_state.state["items"]


def test_unworkable_rubbing_does_not_prevent_an_independent_question_to_a_present_witness(tmp_path):
    source=Path(__file__).resolve().parents[1]/"data"/"stories"/"tidepost"
    for path in source.glob("*.json"):
        shutil.copy(path,tmp_path)
    model=ScriptedModel()
    engine=GameEngine(str(tmp_path),conversation_id="20261126_123000_test",llm=model)
    model.proposal={"action":"move","destination":"shed"}
    engine.process_turn("去帆布棚。")
    model.proposal={"action":"inspect","destination":"pier"}
    engine.process_turn("我拿空白纸拓下药签，问阿佟药筐送给谁。")
    w=engine.world_state
    assert w.location=="shed" and w._holder("blank")=="player"
    assert [(t["intent"]["action"],t["outcome"]) for t in w.state["turn_log"][-2:]]==[
        ("transcribe","blocked"),("ask","success")]
    assert w.knows("player","testimony:clinic_destination") and not w.knows("player","exam")
