import json
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND / "app"))
import emberlight as e
from world_state import WorldState

STORY = BACKEND / "data/stories/emberlight_demo_v1"


@pytest.fixture
def world():
    seed = json.loads((STORY / "story_seed.json").read_text())
    pc = json.loads((STORY / "pc_seren_arclight.json").read_text())
    return WorldState.new(seed, pc)


def act(w, action, **p):
    return w.apply({"action": action, **p}, p.get("statement", "玩家行动"))


def until(w, name):
    for _ in range(16):
        result = act(w, "wait", until=name, continue_wait=True)
        if not result["interrupted"]:
            return
    pytest.fail("等待被无限打断")


def test_move_cost_quiet_and_sidebar(world):
    gone = act(world, "move", destination=e.FORGE)
    assert not gone["speakers"] and not gone["audience"]
    scene = world.player_view()
    assert scene["location"]["id"] == e.FORGE
    assert {n["id"] for n in scene["npcs"]} == {e.MIRA}
    t = world.clock
    ask = act(world, "ask", target=e.MIRA, minutes=1000)
    assert ask["speakers"] == [e.MIRA] and 2 <= world.clock - t <= 5
    assert act(world, "inspect")["speakers"] == []
    assert world.apply({"action":"move","destination":"unconnected"}, "")["outcome"] == "blocked"


def test_ledger_ownership_loan_return_and_save(world):
    act(world, "move", destination=e.FORGE)
    assert act(world, "borrow", item=e.LEDGER)["outcome"] == "cost"
    act(world, "pledge", item=e.LETTER, target=e.MIRA, statement="我答应保密")
    assert world._holder(e.LEDGER) == e.FORGE and world._holder(e.COPY) == e.PLAYER
    assert world._holder(e.LETTER) == e.MIRA and world.knows(e.PLAYER, "payment")
    act(world, "borrow", item=e.LEDGER)
    assert act(world,"return",item=e.LETTER)["outcome"] == "blocked"
    act(world,"return",item=e.LEDGER)
    act(world,"return",item=e.LETTER)
    restored = WorldState.from_dict(json.loads(json.dumps(world.to_dict())), world.seed, world.pc)
    assert restored.to_dict() == world.to_dict()
    assert restored.player_view() == world.player_view()
    assert restored._holder(e.LEDGER) == e.FORGE and restored._holder(e.LETTER) == e.PLAYER


def test_private_alias_and_transfer(world):
    result = act(world,"introduce",destination=e.FORGE,target=e.MIRA,private=True,statement="像素伯爵")
    world.record_dialogue(e.PLAYER, "叫我像素伯爵。", result["audience"])
    alias = next(f["id"] for f in world.npc_view(e.MIRA)["allowed_facts"] if f["id"].startswith("alias:"))
    assert "像素伯爵" not in str(world.npc_view(e.RON))
    assert "像素伯爵" in str(world.npc_view(e.MIRA))
    assert "赛伦" not in str(world.npc_view(e.MIRA)["memory"])
    assert act(world,"share",target=e.RON,source=e.MIRA,fact=alias)["outcome"] == "blocked"
    until(world,"ceremony")
    act(world,"move",destination=e.SQUARE)
    assert act(world,"share",target=e.RON,source=e.MIRA,fact=alias,private=True)["outcome"] == "success"
    assert "像素伯爵" in str(world.npc_view(e.RON))
    assert "像素伯爵" not in str(world.npc_view(e.GUARD))


def test_evidence_is_shown_not_just_known(world):
    act(world,"pledge",destination=e.FORGE)
    act(world,"inspect",destination=e.CELLAR)
    act(world,"move",destination=e.TAVERN)
    assert not world.knows(e.PLAYER,"confession")
    act(world,"confront",target=e.RON,technique="plain")
    assert not world.knows(e.PLAYER,"confession")
    act(world,"confront",target=e.RON,technique="evidence",evidence=["payment"])
    assert not world.knows(e.PLAYER,"confession")
    act(world,"confront",target=e.RON,technique="evidence",fact="tunnel")
    assert world.knows(e.PLAYER,"confession")
    assert not world.knows(e.PLAYER,"caught")


def test_gossip_takes_time_and_has_a_source(world):
    act(world,"pledge",destination=e.FORGE)
    act(world,"announce",destination=e.SQUARE,fact="payment")
    assert not world.state["relationships"][e.MIRA]["betrayed"]
    act(world,"move",destination=e.FORGE)
    assert not world.state["relationships"][e.MIRA]["betrayed"]
    act(world,"wait",minutes=45)
    assert world.state["relationships"][e.MIRA]["betrayed"]
    assert any("广场亲耳" in m["text"] for m in world.npc_view(e.MIRA)["memory"])


def test_scheduled_windows_and_rehearsal(world):
    cue = act(world,"watch")
    assert cue["interrupted"] and world.clock == e.WHEELS
    assert world._holder(e.STEEL) == "cart"
    act(world,"watch")
    assert world.flags["kids"] == "stayed" and world.knows(e.PLAYER,"witness")
    until(world,"midnight")
    assert world.positions()[e.MIRA] == e.FOREST
    until(world,"dawn")
    assert world._holder(e.STEEL) == "outside"
    assert [q["id"] for q in world.state["events"]].count("departure") == 1


def test_missed_steel_allows_alternative_and_ceremony(world):
    until(world,"dawn")
    act(world,"prepare",destination=e.FORGE,item="substitute_wick",technique="light")
    assert world.flags["wick"] == "substitute"
    act(world,"prepare",destination=e.CELLAR,item=e.INCENSE)
    act(world,"return",destination=e.CHAPEL,item=e.INCENSE)
    assert world.flags["incense_ready"]
    for _ in range(5):
        result = act(world,"attend",continue_wait=True)
        if result["finished"]:
            break
    assert result["finished"] and world.player_view()["ending"]["title"] == "借来的白昼"
    last = world.to_dict()
    assert act(world,"wait")["finished"] and world.to_dict() == last


def test_take_the_cart_instead_of_staying(world):
    act(world,"watch")
    outcome = act(world,"intercept",destination=e.FOREST,technique="illusion")
    assert world.flags["kids"] == "left" and not world.knows(e.PLAYER, "witness")
    assert outcome["outcome"] == "success" and world._holder(e.STEEL) == e.PLAYER
    assert world.knows(e.PLAYER, "caught")
    caught = next(clue for clue in world.player_view()["clues"] if clue["id"] == "caught")
    assert "三道錾纹" in caught["text"] and "日耀钢" not in caught["text"]
    identification = "confirmed:steel_marks/"+e.MIRA
    assert not world.knows(e.PLAYER,identification)
    returned = act(world,"return",destination=e.FORGE,item=e.STEEL,target=e.MIRA)
    assert "库里那块日耀钢" in "".join(returned["beats"])
    assert world.knows(e.MIRA,identification) and world.knows(e.PLAYER,identification)
    assert not world.knows(e.HARLAN,identification)
    restored = type(world).from_dict(world.to_dict(),world.seed,world.pc)
    assert restored.state["facts"][identification] == world.state["facts"][identification]
    until(world,"midnight")
    assert world.positions()[e.MIRA] == e.FORGE
    until(world,"ceremony")
    act(world,"attend")
    assert world.player_view()["ending"]["title"] == "三道錾痕"


def test_wait_exposes_choice_then_honors_reaffirmation(world):
    first = act(world,"wait",until="dawn",continue_wait=True)
    assert first["interrupted"] and world.clock < e.DAWN
    second = act(world,"wait",until="dawn",continue_wait=True)
    assert not second["interrupted"] and world.clock == e.DAWN


def test_mira_three_reunions(world):
    born = world.to_dict()
    renditions = []
    for choice in ("helped","betrayed","unmet"):
        w=WorldState.from_dict(born,world.seed,world.pc)
        if choice != "unmet":
            act(w,"pledge",destination=e.FORGE,statement="我会保密")
        if choice == "betrayed":
            act(w,"announce",destination=e.SQUARE,fact="payment")
        until(w,"midnight")
        r=act(w,"move",destination=e.FOREST)
        renditions.append("".join(r["beats"]))
    assert "第二盏灯" in renditions[0] and "不肯" in renditions[1] and "问来人" in renditions[2]


def test_bounded_creative_actions_persist(world):
    p={"action":"improvise","effect":{"op":"mark","detail":"三角"}}
    world.apply(p,"在广场的井栏边刻一个三角")
    act(world,"move",destination=e.FORGE)
    assert "三角" in str(act(world,"move",destination=e.SQUARE)["beats"])
    act(world,"improvise",effect={"op":"give","item":"paper","target":e.HEAD})
    assert world._holder("paper") == e.HEAD
    assert act(world,"improvise",effect={"op":"give","item":"paper","target":e.KIDS})["outcome"] == "blocked"
    act(world,"improvise",effect={"op":"place","item":e.LETTER})
    assert world._holder(e.LETTER)==e.SQUARE
    act(world,"improvise",effect={"op":"take","item":e.LETTER})
    assert world._holder(e.LETTER)==e.PLAYER


def test_alias_is_not_known_as_a_lie_until_signature_is_shown(world):
    act(world,"introduce",destination=e.FORGE,target=e.MIRA,statement="白帆",private=True)
    assert world.state["relationships"][e.MIRA]["betrayed"] is False
    view = world.npc_view(e.MIRA)
    assert "false_claim" not in str(view)
    act(world,"share",target=e.MIRA,item=e.LETTER,private=True)
    assert world.state["relationships"][e.MIRA]["betrayed"] is True
    assert "署名" in str(world.npc_view(e.MIRA)["memory"])


def test_private_speculation_never_invites_a_response(world):
    result = world.apply({"action":"reflect","target":e.HEAD},"我没开口，暗自猜想村长撒了谎。")
    assert result["speakers"] == [] and result["audience"] == []
    assert world.clock <= e.OPENING + 2


def test_forest_waiting_witnesses_the_actual_reunion(world):
    act(world,"pledge",destination=e.FORGE)
    act(world,"move",destination=e.FOREST)
    for _ in range(10):
        r=act(world,"wait",until="midnight",continue_wait=True)
        if world.clock == e.MIDNIGHT:
            break
    assert "第二盏灯" in str(r["beats"])
    r=act(world,"ask",target=e.MIRA,item="mira_lantern")
    assert world._holder("spare_lantern") == e.PLAYER
    assert "锁" not in str(r["beats"])


def test_mira_remembers_finished_work_and_reads_her_own_workbench(world):
    act(world,"watch")
    act(world,"intercept",destination=e.FOREST,technique="illusion")
    act(world,"prepare",destination=e.FORGE,item=e.STEEL)
    view=world.npc_view(e.MIRA)
    assert "日耀钢灯芯" in view["in_hand"]
    assert "已" in str(view["memory"]) and "灯芯" in str(view["memory"])
    assert "日耀钢灯芯" not in str(world.npc_view(e.RON))


def test_meter_and_repeated_cellar_search_reveal_fresh_observations(world):
    check = act(world, "inspect", destination=e.FORGE, technique="detect")
    assert "零刻度" in check["beats"][-1]
    act(world, "inspect", destination=e.CELLAR)
    again = act(world, "inspect", technique="detect")
    assert world.knows(e.PLAYER, "wrapped_steel")
    assert "蓝布" in again["beats"][-1] and world._holder(e.STEEL) == e.CELLAR
    assert act(world,"borrow",item=e.STEEL)["outcome"] == "success"


def test_key_testimony_identifies_keeper_not_thief(world):
    act(world,"ask",destination=e.FORGE,target=e.MIRA,fact="key_register")
    assert world.knows(e.PLAYER,"key_register")
    assert not world.knows(e.PLAYER,"confession")
    assert not world.knows(e.GUARD,"key_register")


def test_read_watch_book_and_present_the_missing_signature(world):
    from agents.dm_agent import clean_entities
    act(world, "move", destination=e.TAVERN)
    text = "我请托马斯把巡更簿从账本里抽出来，翻到昨夜那几更看看。"
    proposal = clean_entities({"action": "ask", "target": e.GUARD, "item": e.LEDGER}, world.dm_view(), text)
    result = world.apply(proposal, text)
    assert result["outcome"] == "success" and "画押处却空着" in result["beats"][0]
    assert world.knows(e.PLAYER, "missing_signature") and not world.knows(e.PLAYER, "payment")
    act(world, "confront", target=e.RON, evidence=["missing_signature"])
    assert world.knows(e.RON, "missing_signature") and not world.flags.get("ron_witness")


def test_looking_under_the_cart_cover_reveals_cargo_without_taking_it(world):
    from agents.dm_agent import clean_entities
    until(world, "cart")
    act(world, "inspect", destination=e.FOREST)
    act(world, "move", site="ferry")
    text = "我一把扯开篷布，看清车斗里的东西。"
    proposal = clean_entities({"action": "intercept"}, world.dm_view(), text)
    world.apply(proposal, text)
    assert world.knows(e.PLAYER, "cart_cargo") and world._holder(e.STEEL) == "cart"
    act(world, "intercept", technique="hand")
    assert world._holder(e.STEEL) == e.PLAYER


def test_public_festival_invitation_reaches_ceremony_across_windows(world):
    from agents.dm_agent import explicit_action
    for _ in range(8):
        action = world.player_view()["appointment"]["action"]
        p = explicit_action({"action":"wait"}, action, world.dm_view())
        if world.apply(p, action)["finished"]:
            break
    assert world.clock == e.CEREMONY and world.player_view()["finished"]
    assert world.player_view()["appointment"] is None


def test_priest_knows_the_ritual_not_a_fabricated_steel_custody(world):
    from agents.dm_agent import clean_entities
    act(world, "move", destination=e.CHAPEL)
    text = "我问阿拉里克，日耀钢平时归谁保管，有没有备用？"
    p = clean_entities({"action":"ask","target":e.PRIEST}, world.dm_view(), text)
    assert "原钢不进这扇门" in world.apply(p,text)["beats"][0]
    assert world.knows(e.PLAYER,"ritual_custody") and world._holder(e.STEEL) == e.CELLAR


def test_mayor_follows_up_on_player_reporting_an_unsigned_shift(world):
    from agents.dm_agent import clean_entities
    act(world,"inspect",destination=e.TAVERN,fact="missing_signature")
    act(world,"move",destination=e.SQUARE)
    text = "我把巡更簿上那处空白指给村长看，请他查清由谁代签。"
    p = clean_entities({"action":"confront","target":e.HEAD}, world.dm_view(), text)
    assert "挨个核押" in world.apply(p,text)["beats"][0]
    assert world.knows(e.HEAD,"missing_signature")
    until(world,"ceremony")
    assert "留下核押" in act(world,"attend")["beats"][-1]


def test_asking_for_steward_gives_public_routine_without_remote_sighting(world):
    from agents.dm_agent import clean_entities
    act(world,"move",destination=e.CHAPEL)
    text = "我问阿拉里克，罗恩在不在礼拜堂，钥匙登记册放在哪儿。"
    p = clean_entities({"action":"ask","target":e.PRIEST,"destination":e.TAVERN},world.dm_view(),text)
    answer = world.apply(p,text)
    assert world.location == e.CHAPEL and "常在酒馆" in answer["beats"][0]
    assert world.knows(e.PLAYER,"ron_rounds")
    until(world,"rehearsal")
    assert "就在跟前" in world.apply(p,text)["beats"][0]


def test_blind_reader_can_travel_and_ask_for_ron_in_one_turn(world):
    from agents.dm_agent import clean_entities
    act(world, "move", destination=e.FORGE)
    text = "回村庄广场，找村长打听罗恩在哪里。"
    proposal = clean_entities({"action":"ask","target":e.HEAD}, world.dm_view(), text)
    result = world.apply(proposal,text)
    assert world.location == e.SQUARE and result["outcome"] == "success"
    assert world.knows(e.PLAYER,"ron_rounds")


def test_steward_shows_own_register_without_confessing(world):
    from agents.dm_agent import clean_entities
    act(world, "move", destination=e.TAVERN)
    text = "问罗恩：能让我对照钢箱备用钥匙登记簿，看昨夜领用人的名字和归还时间吗？"
    proposal = clean_entities({"action":"ask","target":e.RON}, world.dm_view(), text)
    result = world.apply(proposal,text)
    assert "空的" in result["beats"][0] and world.knows(e.PLAYER,"key_receipt")
    assert not world.knows(e.PLAYER,"missing_signature") and not world.flags.get("ron_witness")


def test_sending_guard_to_cart_keeps_seat_and_earns_his_report(world):
    from agents.dm_agent import clean_entities
    act(world, "watch")
    text = "请托马斯马上帮我拦住窄巷那辆车，就在铁轮声响的方向。"
    p = clean_entities({"action":"intercept","destination":e.FOREST},world.dm_view(),text)
    result = world.apply(p,text)
    assert result["outcome"] == "success" and world.location == e.SQUARE
    assert not world.knows(e.GUARD,"guard_report") and e.GUARD not in world.present
    act(world, "watch")
    assert world.flags["kids"] == "stayed" and world.knows(e.PLAYER,"guard_report")
    assert world._holder(e.STEEL) == "cart" and e.GUARD in world.present


def test_wait_for_curtain_before_chasing_settles_the_show_first(world):
    from agents.dm_agent import clean_entities
    act(world, "watch")
    text = "谢过小栀的凳子，等两个孩子一起谢幕后，沿窄巷追那辆一轻一重的铁轮车进黑松林。"
    p = clean_entities({"action":"intercept","destination":e.FOREST}, world.dm_view(), text)
    world.apply(p,text)
    assert world.location == e.FOREST and world.clock > e.CURTAIN
    assert world.flags["kids"] == "stayed" and world.knows(e.PLAYER,"witness")


def test_join_lighting_with_children_does_not_restart_yesterdays_show(world):
    from agents.dm_agent import clean_entities, explicit_action
    text = "带米拉去看灯座，把孩子们看演出的前排空出来，陪他们一起等到点灯。"
    assert explicit_action({"action":"watch"},text,world.dm_view())["action"] == "attend"
    until(world,"ceremony")
    text = "我在灯座旁跟小栀一起传灯，等六点钟响，看米拉那枚三道短纹的灯芯亮起来。"
    p = clean_entities({"action":"watch"},world.dm_view(),text)
    assert world.apply(p,text)["finished"]


def test_asking_carter_about_cargo_does_not_take_it_or_arrest_anyone(world):
    from agents.dm_agent import clean_entities
    act(world,"watch")
    act(world,"move",destination=e.FOREST)
    text = "拦住车夫，说我不抓人，只想知道车里装的是谁的东西。"
    p = clean_entities({"action":"intercept"},world.dm_view(),text)
    result = world.apply(p,text)
    assert "雇我" in result["beats"][0] and world._holder(e.STEEL) == "cart"
    assert world.knows(e.PLAYER,"carter_claim") and not world.knows(e.PLAYER,"caught")
    assert not world.flags.get("harlan_caught")


def test_pledge_return_records_custody_across_a_reload(world):
    act(world,"pledge",item=e.LETTER,destination=e.FORGE,target=e.MIRA)
    saved=WorldState.from_dict(world.to_dict(),world.seed,world.pc)
    act(saved,"return",item=e.LETTER,target=e.MIRA)
    trace=saved.state["items"][e.LETTER]["transfers"]
    assert [(v["from"],v["to"]) for v in trace] == [(e.PLAYER,e.MIRA),(e.MIRA,e.PLAYER)]
    assert trace[0]["at"] < trace[1]["at"]


def test_priest_and_smith_can_fit_the_alternative_wick_together(world):
    until(world,"dawn")
    act(world,"ask",destination=e.CHAPEL,target=e.PRIEST,fact="wick_measure")
    assert world.knows(e.PLAYER,"wick_measure") and not world.knows(e.MIRA,"wick_measure")
    act(world,"prepare",destination=e.FORGE,item="substitute_wick")
    assert world.knows(e.MIRA,"wick_measure") and world.flags["wick_fitted"]
    until(world,"ceremony")
    assert "灯座的棉线" in act(world,"attend")["beats"][-1]


def test_case_filing_and_completed_incense_in_public_notebook(world):
    from agents.dm_agent import clean_entities
    world.learn("caught",e.PLAYER,"亲历")
    world.learn("confession",e.PLAYER,"罗恩当面承认")
    words="把罗恩的证词和哈兰货签交给村长奥尔德，请托马斯作证并看守花灯。"
    p=clean_entities({"action":"confront","target":e.HEAD},world.dm_view(),words)
    assert "记下" in world.apply(p,words)["beats"][0]
    assert all(world.knows(e.HEAD,key) for key in ("caught","confession"))
    act(world,"inspect",destination=e.CHAPEL)
    act(world,"prepare",destination=e.CELLAR,item=e.INCENSE)
    act(world,"return",destination=e.CHAPEL,item=e.INCENSE)
    note=next(c for c in world.player_view()["clues"] if c["id"]=="need_incense")
    assert "已经交给" in note["text"] and "缺" not in note["text"]


def test_asking_ron_who_borrowed_keys_is_not_asking_where_ron_is(world):
    from agents.dm_agent import clean_entities
    act(world,"move",destination=e.TAVERN)
    text="请罗恩单独说说，那天是谁领的，没写名字是不是有什么难处？"
    p=clean_entities({"action":"ask","target":e.RON,"fact":"ron_rounds"},world.dm_view(),text)
    result=world.apply(p,text)
    assert "押是我的" in result["beats"][0] and world.knows(e.PLAYER,"key_receipt")
    assert not world.knows(e.PLAYER,"confession")


def test_festival_appointment_and_social_promise_do_not_open_ledger(world):
    from agents.dm_agent import explicit_action
    act(world,"move",destination=e.FORGE)
    act(world,"promise",target=e.MIRA,statement="我答应明晚陪你看灯")
    assert not world.knows(e.PLAYER,"payment")
    words="拿上灯芯，明天十八点到广场灯座旁赴约，请米拉和小栀一起点灯。"
    p=explicit_action({"action":"pledge"},words,world.dm_view())
    assert p["action"]=="attend"
    world.apply(p,words)
    assert world.location==e.SQUARE and world._holder(e.LETTER)==e.PLAYER


def test_copying_stewards_signature_and_showing_seal_are_not_forge_account_actions(world):
    from agents.dm_agent import clean_entities
    act(world,"move",destination=e.TAVERN)
    words="抄下罗恩值班簿上的签名和时刻，问托马斯有谁来过。"
    p=clean_entities({"action":"copy","target":e.GUARD,"item":e.LEDGER},world.dm_view(),words)
    assert world.apply(p,words)["outcome"]=="success"
    assert world._holder("key_note")==e.PLAYER and not world.knows(e.PLAYER,"payment")
    words="向罗恩出示学院封蜡信件，请他为孩子们的灯节交出备用钥匙。"
    p=clean_entities({"action":"pledge","item":e.LETTER},world.dm_view(),words)
    assert world.apply(p,words)["outcome"]=="cost"
    assert world._holder(e.LETTER)==e.PLAYER and world._holder("reserve_key")==e.RON


@pytest.mark.parametrize(("delivery", "holder"), [
    ("去余烬礼拜堂，把净化香束交给阿拉里克，替他在祭台安好。问他灯节还缺什么。", e.PRIEST),
    ("把随身的净化香束放进祭台旁的香炉。", "altar"),
])
def test_player_can_stock_the_altar_by_either_route(world, delivery, holder):
    from agents.dm_agent import clean_entities
    act(world, "move", destination=e.CELLAR)
    take = "取一把干香收好。"
    world.apply(clean_entities({"action":"improvise"}, world.dm_view(), take), take)
    assert world._holder(e.INCENSE) == e.PLAYER
    act(world, "move", destination=e.CHAPEL)
    world.apply(clean_entities({"action":"ask","target":e.PRIEST}, world.dm_view(), delivery), delivery)
    assert world._holder(e.INCENSE) == holder and world.flags["incense_ready"]
    clues = {fact["id"]: fact["text"] for fact in world.player_view()["clues"]}
    assert "缺" not in clues["need_incense"]
    assert "空着" not in "".join(act(world,"inspect")["beats"])
    assert "香备齐了" in "".join(act(world,"ask",target=e.PRIEST,fact="need_incense")["beats"])


def test_lighting_with_mira_after_vespers_finishes_at_the_bell(world):
    from agents.dm_agent import explicit_action
    world._advance(e.VESPERS, allow_interrupt=False)
    words = "站到灯座旁，等晚六点与孩子们和米拉一起点灯。"
    action = explicit_action({"action":"wait","until":"ceremony"}, words, world.dm_view())
    assert world.apply(action,words)["finished"]
    assert world.clock == e.CEREMONY


def test_copy_the_blanks_in_the_book_ron_just_showed(world):
    from agents.dm_agent import clean_entities
    act(world, "move", destination=e.TAVERN)
    act(world, "ask", target=e.RON, topic="borrower")
    words = "我不逼罗恩填名字，拿出空白抄录纸，把空格也照样抄下，请他替这份抄本作证。"
    action = clean_entities({"action":"improvise"},world.dm_view(),words)
    result = world.apply(action,words)
    assert world._holder("key_note") == e.PLAYER and world._holder("paper") == "used"
    assert "抄条" in "".join(result["beats"]) and not world.flags.get("ron_witness")


def test_lighting_the_prepared_wick_only_closes_at_the_actual_ceremony(world):
    from agents.dm_agent import DMAgent
    words = "最后一声钟落下，我和米拉在灯座旁用锻好的灯芯点亮节灯。"
    world.flags["wick"] = "sunsteel"
    world.state.update(location=e.SQUARE,clock=e.CEREMONY-1)
    assert DMAgent.explicit_intent(world.dm_view(),words) is None
    world.state["clock"] = e.CEREMONY
    for passive in ("我看看米拉怎么点亮节灯。","我不点亮节灯。"):
        assert DMAgent.explicit_intent(world.dm_view(),passive) is None
    plan = DMAgent.explicit_intent(world.dm_view(),words)
    assert plan == {"action":"attend","destination":e.SQUARE}
    assert world.apply(plan,words)["finished"]
    assert world.player_view()["ending"]["title"] == "三道錾痕"


def test_chosen_passage_changes_where_the_cart_event_is_heard(world):
    from intent import via_route
    world.state.update(clock=e.WHEELS-6,location=e.CHAPEL)
    world.learn("tunnel",e.PLAYER,"亲自调查")
    other = type(world).from_dict(world.to_dict(),world.seed,world.pc)
    for w,waypoint,sign in ((world,"地窖旧通道","西墙"),(other,"广场","掌声")):
        words = "穿过"+waypoint+"去黑松林，沿拖痕寻找日耀钢。"
        plan = via_route(w.dm_view(),words)
        legs = plan["steps"]
        w.apply(legs[0][1],legs[0][0])
        result = w.apply(legs[1][1],legs[1][0])
        assert result["interrupted"] and sign in "".join(result["beats"])
        assert w.location == legs[0][1]["destination"] and w.clock==e.WHEELS
        assert w._holder(e.STEEL)=="cart" and not w.knows(e.PLAYER,"caught")
