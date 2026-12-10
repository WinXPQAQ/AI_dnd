import json
from pathlib import Path
import shutil

from agents import DMAgent
from dialogue_platform import DialoguePlatform
from game_engine import GameEngine
from narrator import Narrator
from test_scenario_framework import new_world


SECRET = "紫蜡邮戳藏在第三个暗格"


class SceneModel:
    def __init__(self, *, reply="", voices=()):
        self.reply = reply
        self.voices = iter(voices)
        self.requests = []

    def call(self, messages, model, **options):
        self.requests.append(messages)
        return self.reply

    def call_stream(self, messages, model, **options):
        self.requests.append(messages)
        yield from next(self.voices)

    def get_agent_runtime(self, name):
        return self, name


def ruling_for(npc_id):
    return {"speakers": [npc_id], "audience": [npc_id], "finished": False, "outcome": "success", "beats": []}


def answer(world, model, proposal, text):
    cues, windows = [], []
    replies = list(DialoguePlatform(model).answers(
        world, proposal, ruling_for(proposal["target"]), text, cue_traces=cues, npc_traces=windows,
    ))
    return ["".join(tokens) for _, _, tokens in replies], cues, windows


def test_dm_recovers_named_tidepost_target_from_fenced_proposal():
    world = new_world("tidepost")
    model = SceneModel(reply='提案如下\n```json\n{"proposal":{"action":"talk"},"director_cues":'
                             '[{"npc_id":"yu","pacing":"brief"}]}\n```')
    dm = DMAgent(model, "gemma")

    proposal = dm.propose(world.dm_view(), [], "我和小余聊聊，说说你平时爱喝什么？")

    assert proposal["target"] == "yu"
    assert proposal["director_cues"] == [{"npc_id": "yu", "pacing": "brief"}]
    assert dm.model_calls == 1 and dm.model_latency_ms >= 0


def test_unknown_director_fact_is_blocked_without_crossing_npc_windows():
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    world.testimony_fact("sealed_mark", SECRET, "yu", "亲眼见到")
    world.learn("sealed_mark", "player", "当面证词")
    world.record_dialogue("player", SECRET, ["yu"], private=True)
    model = SceneModel(voices=[["来得早。"], ["今天天气不错。"]])

    first, cues, first_window = answer(
        world, model, {"action": "talk", "target": "yu", "private": True,
                       "director_cues": [{"npc_id": "yu", "focus_fact_ids": ["sealed_mark"]}]},
        "小余，你今天几点开门？",
    )
    second, blocked, second_window = answer(
        world, model, {"action": "talk", "target": "tong", "private": True,
                       "director_cues": [{"npc_id": "tong", "focus_fact_ids": ["sealed_mark"]}]},
        "阿佟，你今天几点开门？",
    )

    assert first == ["来得早。"] and second == ["今天天气不错。"]
    assert cues[0]["gate_status"] == "accepted"
    assert first_window[0]["received_cue"]["focus_fact_ids"] == ["sealed_mark"]
    assert blocked[0]["blocked_fact_ids"] == ["sealed_mark"] and blocked[0]["gate_status"] == "blocked"
    first_payload, second_payload = [request[-1]["content"] for request in model.requests]
    assert SECRET in first_payload and "本轮表演提示" in first_payload
    assert SECRET not in second_payload and "本轮表演提示" not in second_payload
    assert "sealed_mark" not in second_window[0]["context_summary"]["allowed_facts"]
    assert not world.knows("tong", "sealed_mark")


def test_public_cue_and_split_reply_cannot_disclose_a_private_fact():
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    world.testimony_fact("sealed_mark", SECRET, "yu", "亲眼见到")
    world.learn("sealed_mark", "player", "当面证词")
    model = SceneModel(voices=[["紫蜡邮戳藏", "在第三个暗格。"], ["我只是在理账。"]])

    lines, cues, windows = answer(
        world, model, {"action": "talk", "target": "yu",
                       "director_cues": [{"npc_id": "yu", "focus_fact_ids": ["sealed_mark"]}]},
        "小余，你在做什么？",
    )

    assert lines == ["我只是在理账。"]
    assert cues[0]["gate_status"] == "blocked"
    assert windows[0]["guardrail"]["status"] == "retried"
    assert not world.knows("tong", "sealed_mark")


def test_public_reply_projection_withholds_private_context_before_paraphrasing():
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    world.testimony_fact("sealed_mark", SECRET, "yu", "亲眼见到")
    world.learn("sealed_mark", "player", "当面证词")
    confidence = "我昨夜独自从北岸乘船过河"
    world.record_dialogue("player", confidence, ["yu"], private=True)
    world.record_dialogue("player", "今早有阵雾。", ["yu", "tong"])

    class ParaphrasingModel(SceneModel):
        def call_stream(self, messages, model, **options):
            self.requests.append(messages)
            payload = messages[-1]["content"]
            if confidence in payload:
                yield "你昨晚原是一个人从河对面来的呀。"
            elif SECRET in payload:
                yield "第三格里那枚印是紫色的。"
            else:
                yield "今早起过雾。"

    model = ParaphrasingModel()
    proposal = {"action": "talk", "target": "yu"}
    lines, _, windows = answer(world, model, proposal, "小余，你在做什么？")

    assert lines == ["今早起过雾。"]
    payload = json.loads(model.requests[0][-1]["content"])["角色视角"]
    assert SECRET not in str(payload) and confidence not in str(payload)
    assert windows[0]["context_summary"]["memory_tail"] == [row["text"] for row in payload["memory"]]
    assert "今早有阵雾。" in windows[0]["context_summary"]["memory_tail"]

    world.learn("sealed_mark", "tong", "当面证词")
    lines, _, windows = answer(world, model, proposal, "小余，这件事怎么说？")

    assert lines == ["第三格里那枚印是紫色的。"]
    assert "sealed_mark" in windows[0]["context_summary"]["allowed_facts"]
    assert confidence not in str(windows[0]["context_summary"])
    assert any(row.get("private") and row["text"] == confidence for row in world.npc_view("yu")["memory"])


def test_shared_fact_id_does_not_disclose_a_witness_specific_annotation():
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    world.testimony_fact("sealed_mark", "有一枚备用邮戳。", "yu", "亲见")
    world.learn("sealed_mark", "player", "听说")
    world.learn("sealed_mark", "tong", "听说")
    world.state["annotations"] = {"yu": {"sealed_mark": {"text": SECRET}}}
    model = SceneModel(voices=[["我在记账。"]])

    _, cues, windows = answer(world, model, {"action": "talk", "target": "yu", "director_cues": [
        {"npc_id": "yu", "focus_fact_ids": ["sealed_mark"]},
    ]}, "小余，你在做什么？")

    assert cues[0]["blocked_fact_ids"] == ["sealed_mark"]
    assert "sealed_mark" not in windows[0]["context_summary"]["allowed_facts"]
    assert SECRET not in model.requests[0][-1]["content"]


def test_tidepost_npc_prompt_knows_its_location_and_only_public_remote_context():
    world = new_world("tidepost")
    world.apply({"action": "move", "destination": "pier"}, "我前往东栈桥。")
    world.state["relocations"] = {"tong": "office", "yu": "opposite"}
    world.testimony_fact("sealed_mark", SECRET, "yu", "亲眼见到")
    model = SceneModel(voices=[["我手上还拉着缆绳。"]])

    lines, _, _ = answer(world, model, {"action": "talk", "target": "qiao"}, "乔姐，你现在忙吗？")

    assert lines == ["我手上还拉着缆绳。"]
    system, user = model.requests[0]
    assert "账本" not in system["content"]
    payload = json.loads(user["content"])["角色视角"]
    assert payload["current_location"] == "东栈桥"
    office, shed, pier = payload["known_cast_and_places"]
    assert "潮尺邮所" in office and "小余" in office
    assert all(word in shed for word in ("帆布棚", "阿佟", "货签"))
    assert all(word in pier for word in ("东栈桥", "乔姐", "末班船", "一件大货"))
    assert "对岸收件处" not in user["content"] and SECRET not in user["content"]
    assert world.npc_view("yu")["current_location"] == "对岸收件处"


def test_npc_offer_commits_authored_terms_and_other_action_cannot_transfer_item():
    world = new_world("tidepost")
    world.apply({"action": "move", "destination": "shed"}, "去帆布棚")
    model = SceneModel(voices=[
        ['{"text":"","proposed_action":{"action":"offer_agreement","agreement_id":"wheel_cloth"}}'],
        ['{"text":"","proposed_action":{"action":"give","item":"rag"}}'],
        ["油布还要挡雨。"],
    ])

    lines, _, windows = answer(world, model, {"action": "talk", "target": "tong"}, "阿佟，借油布有什么条件？")
    assert world.agreement_status("wheel_cloth") == "offered"
    assert lines == [world.seed["agreements"]["wheel_cloth"]["quote"]]
    assert windows[0]["committed_text"] == lines[0]
    assert world._holder("rag") == "tong"

    lines, _, windows = answer(world, model, {"action": "talk", "target": "tong"}, "阿佟，油布收在哪儿？")
    assert lines == ["油布还要挡雨。"]
    assert windows[0]["guardrail"]["status"] == "retried"
    assert world._holder("rag") == "tong"


def test_narrator_modes_use_only_visible_committed_facts():
    world = new_world("tidepost")
    model = SceneModel(reply="窗缝里浮着凉意。")
    narrator = Narrator(model)
    facts = ["邮所的木窗半开。"]
    projection = {**world.player_view(), "unseen": SECRET}

    assert narrator.render(projection, facts, "template")["output_text"] == facts[0]
    assert model.requests == []
    result = narrator.render(projection, facts, "llm", protected_facts=[SECRET])
    assert result["output_text"] == "窗缝里浮着凉意。"
    payload = json.loads(model.requests[0][-1]["content"])
    assert payload["刚落账的可见事实"] == facts and SECRET not in str(payload)
    model.reply = SECRET
    assert narrator.render(projection, facts, "llm", protected_facts=[SECRET])["output_text"] == ""


def test_tidepost_colloquial_mail_question_commits_grounded_answer_after_echo(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for file in source.glob("*.json"):
        shutil.copy(file, tmp_path)
    model = SceneModel(reply='{"action":"talk","target":"yu"}', voices=[["邮袋又是谁的。"]])
    game = GameEngine(str(tmp_path), llm=model)
    result = game.process_turn("小余你别光说半截话，把前因后果给我讲清楚，药筐是谁的，邮袋又是谁的？",
                               include_details=True)

    assert result["npc_lines"][0]["npc_id"] == "yu"
    assert "青岬招考处" in result["npc_lines"][0]["text"]
    assert {clue["id"] for clue in result["world_view"]["clues"]} == {"cutoff", "mail_address"}
    assert game.world_state.state["facts"]["mail_address"]["sources"]["player"]["source"] == "小余当面答复"
    window = result["trace"]["npcs"][0]
    assert window["guardrail"]["status"] == "fallback"
    assert "mail_address" in window["context_summary"]["disclosure_options"]
    assert "青岬招考处" not in model.requests[-1][-1]["content"]


def test_first_disclosure_keeps_partial_testimony_separate_from_underlying_fact():
    world = new_world("tidepost")
    model = SceneModel(voices=[[json.dumps({"proposed_action": {"action": "testify", "fact_ids": ["exam"]}})]])
    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，有什么能先告诉我？")

    assert "六封回执" in lines[0]
    assert world.knows("player", "testimony:six_receipts") and not world.knows("player", "exam")
    assert windows[0]["proposed_action"] == "testify"
    assert "今晚最后一戳" not in model.requests[0][-1]["content"]


def test_first_disclosure_stays_out_of_a_bystander_window_and_rejects_forged_ids():
    world = new_world("tidepost")
    world.state["relocations"] = {"tong": "office"}
    action = {"proposed_action": {"action": "testify", "fact_ids": ["mail_address", "forged"]}}
    model = SceneModel(voices=[[json.dumps(action)], ["我还在整理邮戳。"],
                              [json.dumps(action)], ["我再核对一下。"]])
    proposal = {"action": "talk", "target": "yu"}
    lines, _, windows = answer(world, model, proposal, "小余，有什么能先告诉我？")
    assert lines == ["我还在整理邮戳。"]
    assert "mail_address" not in windows[0]["context_summary"].get("disclosure_options", [])
    assert not world.knows("player", "mail_address") and not world.knows("tong", "mail_address")

    lines, _, windows = answer(world, model, {**proposal, "private": True}, "小余，有什么能先告诉我？")
    assert lines == ["我再核对一下。"]
    assert "mail_address" in windows[0]["context_summary"]["disclosure_options"]
    assert not world.knows("player", "mail_address") and "forged" not in world.state["facts"]


def test_small_talk_keeps_new_clues_out_of_prompt_and_rejects_profile_recital():
    world = new_world("tidepost")
    model = SceneModel(voices=[["我就是分拣邮差，总用蓝铅笔在日期下面画线。"], ["来杯热水就好。"]])
    lines, _, windows = answer(world, model, {"action": "talk", "target": "yu"}, "小余，你平时爱喝什么？")

    assert lines == ["来杯热水就好。"]
    assert windows[0]["guardrail"]["status"] == "retried"
    assert "disclosures" not in model.requests[0][-1]["content"]
    assert not world.knows("player", "mail_address")


def test_two_cargo_question_uses_current_causeway_testimony_when_model_repeats_itself(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for file in source.glob("*.json"):
        shutil.copy(file, tmp_path)
    model = SceneModel(reply='{"action":"ask","target":"qiao","destination":"pier","fact":"packet"}',
                       voices=[["那车是有点小毛病，扶一下轮子能弄回去。"]])
    game = GameEngine(str(tmp_path), llm=model)
    world = game.world_state
    world.apply({"action": "move", "destination": "shed"}, "去帆布棚")
    items = {key: row["holder"] for key, row in world.state["items"].items()}
    game._store(world, [{"kind": "npc", "npc_id": "tong", "speaker": "阿佟",
                         "text": "这车是有点小毛病，扶一下轮子能弄回去。"}], 0)

    result = game.process_turn("我能不能想办法两样都带走，或者找别人借条小船？", include_details=True)

    assert result["npc_lines"][0]["npc_id"] == "tong"
    assert "旧石堤外沿有路" in result["npc_lines"][0]["text"]
    assert "小船" not in result["npc_lines"][0]["text"]
    assert result["trace"]["npcs"][0]["context_summary"]["disclosure_options"] == ["path"]
    world = game.world_state
    assert world.state["facts"]["path"]["sources"]["player"]["source"] == "阿佟当面答复"
    assert world.location == "shed" and {key: row["holder"] for key, row in world.state["items"].items()} == items


def test_alternative_route_disclosure_uses_closure_and_respects_ambient_listeners():
    world = new_world("tidepost")
    world.apply({"action": "move", "destination": "shed"}, "去帆布棚")
    world.state["clock"] = 995
    world.state["relocations"] = {"yu": "shed"}
    proposal = {"action": "talk", "target": "tong"}
    question = "阿佟，两件都送走有办法吗？"
    model = SceneModel(voices=[["我没法帮你拿主意。"], ["可以试试。"]])

    lines, _, windows = answer(world, model, proposal, question)
    assert lines == ["我没法帮你拿主意。"]
    assert "disclosure_options" not in windows[0]["context_summary"]
    assert not world.knows("player", "path") and not world.knows("yu", "path")

    lines, _, _ = answer(world, model, {**proposal, "private": True}, question)
    assert "已经贴上石脊" in lines[0] and "不接过堤的货" in lines[0]
    assert world.knows("player", "path") and not world.knows("yu", "path")
