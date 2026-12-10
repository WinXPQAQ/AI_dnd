import json
import shutil
from pathlib import Path

import pytest

from game_engine import GameEngine
from test_action_options import option_id
from test_actor_boundaries import SceneModel


QIAO_QUESTION = "乔姐，末班船只容一件大货，你跑这趟这么久，真就没有别的送法能把两边的急件都照顾到吗？"
QIAO_SPLIT_QUESTION = "乔姐，邮袋里其实就六张招考回执，要是把邮袋拆开，只把回执随身带着，你船上能帮着带过去吗？"
QIAO_REORDERED_QUESTION = "乔姐，实在不行我拆开邮袋、把回执带走行不行？或者今天这趟船我到底该先装药筐，还是先装邮袋？旧石堤那边还能过吗？"
QIAO_ALTERNATE_METHODS = (
    "乔姐，船上只能装一件大货，要是两件都急着送对岸，还有没有别的法子能一起带过去？",
    "乔姐，一件是药筐，一件是装回执的邮袋，还有什么别的法子能带上船？",
    "乔姐，除了大舱位，邮袋还有别的运法吗？",
    "乔姐，装不下两件大货，能让回执带上船吗？",
)
YU_QUESTION = "小余，先别急着走，到底药和信哪边更急、是谁寄的、为什么船上只能上一件啊？"
YU_CARGO_QUESTION = "小余，药筐和邮袋到底哪边更急、是谁寄的？为什么船上只能装一件？"
TONG_QUESTION = "阿佟你车怎么坏的？你觉得今天这船该拉药还是拉邮袋？有没有两全其美的办法？"
TONG_ALTERNATE_ROUTE = "阿佟，你这推车怎么坏了？船只能拉一件货，还有别的路能把另一件送过去吗？"
REPAIRED_QUESTION = "阿佟，车修好了，两件货有没有办法都送到？"
PACKET_HANDOVER = "把封蜡的薄信套交给乔姐"
PACKET_FOR_CROSSING = PACKET_HANDOVER + "放进船衣内袋带过岸"


@pytest.fixture
def tidepost(tmp_path):
    source = Path(__file__).resolve().parents[1] / "data" / "stories" / "tidepost"
    for path in source.glob("*.json"):
        shutil.copy(path, tmp_path)

    def start(proposal, *replies):
        model = SceneModel(reply=json.dumps(proposal, ensure_ascii=False), voices=([line] for line in replies))
        return GameEngine(str(tmp_path), llm=model, action_secret="fixture")

    return start


def relocate(game, location, *, clock=None, bystanders=(), repaired=False):
    world = game.world_state
    if world.location != location:
        world.apply({"action": "move", "destination": location}, "换个地方。")
    if clock is not None:
        world.state["clock"] = clock
    world.state["relocations"] = dict.fromkeys(bystanders, location)
    if repaired:
        world.state["relationships"]["tong"]["helped"] = True
        world.flags["cart"] = True
    game._store(world, [], 0)


def text_from(result, npc_id):
    return next(line["text"] for line in result["npc_lines"] if line["npc_id"] == npc_id)


def ask_with_button(game, npc_id):
    return game.process_turn(action_id=option_id(game, "talk", npc_id), request_id="ask-" + npc_id,
                             expected_turn=game.session_payload()["turn_counter"], include_details=True)


def test_qiao_corrects_a_dm_fact_guess_and_repeats_the_packet_tip(tidepost):
    game = tidepost({"action": "ask", "target": "qiao", "fact": "clinic"},
                    "末班船只只能装一件大货。", "这事我没见过。")
    relocate(game, "pier")

    result = game.process_turn(QIAO_QUESTION, include_details=True)
    line = text_from(result, "qiao")
    assert "小余" in line and "蜡封" in line and "内袋" in line
    first_source = game.world_state.state["facts"]["packet"]["sources"]["player"]
    assert first_source["source"] == "乔姐当面答复"
    assert not game.world_state.knows("player", "clinic")

    repeated = ask_with_button(game, "qiao")
    assert text_from(repeated, "qiao") == line
    assert "packet" not in repeated["trace"]["world_diff"]["clues_added"]
    assert sum(clue["id"] == "packet" for clue in repeated["world_view"]["clues"]) == 1
    assert game.world_state.state["facts"]["packet"]["sources"]["player"] == first_source


@pytest.mark.parametrize("question", [None, YU_QUESTION, YU_CARGO_QUESTION])
def test_yu_answers_urgency_and_recipient_without_inventing_a_sender(tidepost, question):
    game = tidepost({"action": "ask", "target": "yu", "fact": "clinic"}, "我还在理账。")
    result = game.process_turn(question) if question else ask_with_button(game, "yu")

    line = text_from(result, "yu")
    assert "六封回执" in line and "今晚" in line and "青岬招考处" in line
    if question:
        assert "寄件人我也没核过" in line
    world = game.world_state
    assert world.knows("player", "mail_address") and world.knows("player", "testimony:six_receipts")
    assert not world.knows("player", "exam") and not world.knows("player", "clinic")


@pytest.mark.parametrize(("question", "clock", "repaired", "answer"), [
    (TONG_QUESTION, 975, False, "等我把轮销装回去"),
    (TONG_ALTERNATE_ROUTE, 979, False, "等我把轮销装回去"),
    (None, 975, False, "等我把轮销装回去"),
    (None, 980, True, "石脊"),
    (REPAIRED_QUESTION, 980, True, "另一件可以走末班船"),
    (REPAIRED_QUESTION, 995, True, "这会儿不接过堤的货"),
])
def test_tong_describes_the_causeway_in_its_current_state(tidepost, question, clock, repaired, answer):
    game = tidepost({"action": "talk", "target": "tong"}, "我手头还有点忙。")
    relocate(game, "shed", clock=clock, repaired=repaired)
    result = ask_with_button(game, "tong") if question is None else game.process_turn(question)

    assert answer in text_from(result, "tong")
    assert game.world_state.state["facts"]["path"]["sources"]["player"]["source"] == "阿佟当面答复"


@pytest.mark.parametrize("question", [None, QIAO_SPLIT_QUESTION, QIAO_REORDERED_QUESTION, *QIAO_ALTERNATE_METHODS])
def test_qiao_explains_the_split_without_handling_the_mail(tidepost, question):
    game = tidepost({"action": "ask", "target": "qiao"}, "这招考回执我可没说能带。")
    relocate(game, "pier", clock=997)
    mail_before = game.world_state.state["items"]["mail"].copy()

    result = game.process_turn(question) if question else ask_with_button(game, "qiao")

    line = text_from(result, "qiao")
    assert "小余桌上点件" in line and "薄信套" in line and "内袋" in line
    world = game.world_state
    assert world.knows("player", "packet") and not world.knows("player", "path")
    assert world.location == "pier" and world.state["items"]["mail"] == mail_before


@pytest.mark.parametrize("question", [QIAO_QUESTION, QIAO_SPLIT_QUESTION, QIAO_REORDERED_QUESTION])
def test_guessed_fact_and_forged_proposal_cannot_bypass_an_unknown_bystander(tidepost, question):
    forged = '{"proposed_action":{"action":"testify","fact_ids":["packet","forged"]}}'
    game = tidepost({"action": "ask", "target": "qiao", "fact": "packet"}, forged, "我这会儿在看吃水。")
    relocate(game, "pier", bystanders=("tong",))
    assert not game.world_state.knows("tong", "packet")
    result = game.process_turn(question, include_details=True)

    assert text_from(result, "qiao") == "我这会儿在看吃水。"
    assert "packet" not in result["trace"]["npcs"][0]["context_summary"].get("disclosure_options", [])
    world = game.world_state
    assert not world.knows("player", "packet") and not world.knows("tong", "packet")
    assert "forged" not in world.state["facts"]


def test_casual_words_do_not_reveal_mail_contents_or_address(tidepost):
    game = tidepost({"action": "talk", "target": "yu"}, "先写你想说的话吧。")
    result = game.process_turn("小余，你写信有什么好办法？", include_details=True)

    assert text_from(result, "yu") == "先写你想说的话吧。"
    assert "disclosure_options" not in result["trace"]["npcs"][0]["context_summary"]
    assert not game.world_state.knows("player", "mail_address")
    assert not game.world_state.knows("player", "testimony:six_receipts")


@pytest.mark.parametrize(("npc", "location", "question", "fact"), [
    ("tong", "shed", "阿佟，你这手套另一件去哪了？", "path"),
    ("qiao", "pier", "乔姐，你这儿平时也收回执吗？", "packet"),
    ("qiao", "pier", "乔姐，下雨了，油布能带上船吗？", "packet"),
])
def test_loose_cargo_words_are_not_alternate_route_questions(tidepost, npc, location, question, fact):
    game = tidepost({"action": "talk", "target": npc}, "今天没留心这个。")
    relocate(game, location)

    result = game.process_turn(question, include_details=True)

    assert text_from(result, npc) == "今天没留心这个。"
    assert not game.world_state.knows("player", fact)


def prepare_packet(game):
    world = game.world_state
    world.apply({"action": "move", "destination": "shed"}, "去帆布棚。")
    world.apply({"action": "take", "item": "mail"}, "拿起邮袋。")
    world.apply({"action": "move", "destination": "office"}, "回潮尺邮所。")
    wrapped = world.apply({"action": "story_rule", "rule": "wrap"}, "和小余一起把六张回执重新包进蜡布薄信套。")
    assert wrapped["outcome"] == "success" and world._holder("packet") == "player"
    game._store(world, [], 0)


@pytest.mark.parametrize(("action", "clock"), [
    (PACKET_HANDOVER, 1011), (PACKET_FOR_CROSSING, 1017), ("把薄信套递给乔姐。", 1011),
])
def test_thin_packet_handoff_does_not_move_the_player(tidepost, action, clock):
    game = tidepost({"action": "move", "destination": "wall"})
    prepare_packet(game)
    old_save = game.world_state
    old_save.state["items"]["packet"].pop("aliases")
    game._store(old_save, [], 0)
    relocate(game, "pier", clock=clock)

    result = game.process_turn(action, include_details=True)

    world = game.world_state
    assert result["trace"]["dm"]["intent_source"] == "rule"
    assert world.location == "pier" and world.clock == clock + 2
    assert world._holder("packet") == "qiao"
    fact = world.state["facts"]["receipt:courier/packet"]
    assert fact["handover"] == {"place": "pier", "at": clock, "previous_holder": "player", "recipient": "qiao"}
    assert set(fact["sources"]) == {"player", "qiao"}


@pytest.mark.parametrize(("location", "clock", "holder", "reason"), [
    ("pier", 1011, "", "薄件才行"),
    ("office", 1011, "player", "船衣在乔姐身上"),
    ("pier", 1019, "player", "来不及"),
])
def test_thin_packet_handoff_checks_custody_presence_and_time(tidepost, location, clock, holder, reason):
    game = tidepost({"action": "move", "destination": "wall"})
    if holder:
        prepare_packet(game)
    relocate(game, location, clock=clock)

    result = game.process_turn(PACKET_FOR_CROSSING, include_details=True)

    world = game.world_state
    assert result["trace"]["dm"]["intent_source"] == "rule"
    assert world.location == location and world._holder("packet") == holder
    assert reason in result["narration"]
    assert "receipt:courier/packet" not in world.state["facts"]
