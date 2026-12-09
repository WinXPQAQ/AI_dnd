import json
from pathlib import Path

import pytest

from intent import concrete_action, enforce_scope, ground_plan, safe_clauses
from scenario_world import ScenarioWorld
from world_state import WorldState


STORIES = Path(__file__).resolve().parents[1] / "data/stories"


def new_world(name):
    root = STORIES / name
    seed = json.loads((root / "story_seed.json").read_text())
    pc = json.loads(next(root.glob("pc_*.json")).read_text())
    return (ScenarioWorld if "scenario" in seed else WorldState).new(seed,pc)


def act(world, action, **params):
    return world.apply({"action":action,**params},"试玩行动")


@pytest.mark.parametrize(("name","witness","other","place"),[
    ("tidepost","yu","tong","shed"),
    ("emberlight_demo_v1","village_head","mira_blacksmith","forge"),
])
def test_unwritten_claim_has_recipient_but_cannot_change_the_premise(name,witness,other,place):
    world = new_world(name)
    claim = "今天的客人都叫齿轮先生"
    text = "写在纸上：“"+claim+"”。"
    before = set(world.state["facts"])
    result = world.apply({"action":"write_note","statement":claim},text)
    assert result["outcome"] == "success"
    note = next(k for k,v in world.state["items"].items() if v.get("written")==claim)
    assert act(world,"deliver_note",item=note,target=witness)["outcome"]=="success"
    assert world._holder(note)==witness
    assert claim in "".join(act(world,"recall_note",target=witness)["beats"])
    assert set(world.state["facts"]) == before
    world = type(world).from_dict(world.to_dict(),world.seed,world.pc)
    act(world,"move",destination=place)
    result = act(world,"recall_note",target=other)
    assert claim not in "".join(result["beats"])
    assert not any(m.get("note")==note for m in world.state["memories"][other])


def test_tidepost_observation_and_cargo_custody_survive_travel():
    world = new_world("tidepost")
    act(world,"move",destination="pier")
    assert act(world,"story_rule",rule="ship_meds")["outcome"]=="blocked"
    assert world._holder("meds")=="shed"
    act(world,"move",destination="shed")
    act(world,"take",item="meds")
    assert "冷藏药筐" not in world.description()
    act(world,"move",destination="pier")
    assert act(world,"story_rule",rule="ship_meds")["outcome"]=="success"
    act(world,"story_rule",rule="unship_meds")
    assert world._holder("meds")=="pier"
    act(world,"story_rule",rule="ship_meds")
    assert world._holder("meds")=="boat"
    assert [r["from"] for r in world.state["items"]["meds"]["transfers"]]==["shed","player","boat","pier"]


def test_time_knowledge_and_relationship_gate_the_land_route():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    assert act(w,"story_rule",rule="land",item="mail")["outcome"]=="blocked"
    act(w,"story_rule",rule="repair")
    assert not w.knows("player","path") and w.knows("tong","path")
    timely=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert act(timely,"story_rule",rule="land",item="mail")["outcome"]=="success"
    act(w,"ask",target="tong",fact="path")
    w.state["clock"]=994
    assert act(w,"story_rule",rule="land",item="mail")["outcome"]=="blocked" and w._holder("mail")=="shed"
    assert w.knows("player","path") and not w.knows("yu","path")


def test_clauses_must_be_in_the_input_and_ordered():
    text="先拿起药筐，再去栈桥。"
    first={"source_text":"先拿起药筐","action":"take","item":"meds"}
    second={"source_text":"再去栈桥","action":"move","destination":"pier"}
    assert len(safe_clauses({"steps":[first,second]},text))==2
    assert not safe_clauses({"steps":[second,first]},text)
    assert not safe_clauses({"steps":[first,{**second,"source_text":"强迫船主卸货"}]},text)


def test_permission_is_not_a_move_and_leaving_by_a_named_landmark_is():
    w=new_world("emberlight_demo_v1")
    act(w,"move",destination="chapel")
    plan=enforce_scope({"action":"ask","destination":"cellar"},w.dm_view(),"问阿拉里克昨夜有没有人下过地窖，我能进去找失物吗？")
    assert "destination" not in plan
    act(w,"move",destination="cellar")
    for words in ("上楼回余烬礼拜堂。","离开地窖，爬上木梯到祭坛旁。"):
        assert enforce_scope({"action":"move"},w.dm_view(),words)["destination"]=="chapel"


def test_peeking_cannot_silently_take_or_book():
    w=new_world("emberlight_demo_v1")
    p=ground_plan({"action":"intercept","destination":"forest_edge"},w.dm_view(),"我只想绕到车后，看车上装了什么。")
    assert p["action"]=="inspect" and p["fact"]=="cart_cargo"
    w=new_world("tidepost")
    p=ground_plan({"action":"story_rule","rule":"ship_meds"},w.dm_view(),"我只想看看药筐里装了什么。")
    assert p["action"]=="inspect"


def test_courier_order_does_not_transport_the_player():
    w=new_world("tidepost")
    text="阿佟，你帮我把邮袋推过旧石堤。我留药筐给东栈桥的船，你看这条路还赶得及吗？"
    p=concrete_action({"action":"inspect","destination":"wall"},w.dm_view(),text)
    assert p=={"action":"story_rule","rule":"land","item":"mail"}


def test_arrival_at_deadline_commits_the_reached_place():
    w=new_world("tidepost")
    w.state["clock"]=w.seed["scenario"]["deadline"]-w.seed["scenario"]["travel"]
    result=act(w,"move",destination="pier")
    assert result["finished"] and w.location=="pier"


def test_dm_accepts_a_catalogued_rule_as_the_model_action():
    from agents.dm_agent import DMAgent
    class Model:
        def call(self,*args,**kwargs):
            return '{"action":"hand_stage_light","destination":"village_square","item":"stage_light"}'
    w=new_world("emberlight_demo_v1")
    plan=DMAgent(Model(),"test").propose(w.dm_view(),[],"我到村庄广场，把我们卷好的薄铜戏灯交给小栀，给孩子排戏用。")
    assert plan["action"]=="story_rule" and plan["rule"]=="hand_stage_light"


@pytest.mark.parametrize(("noun","item","other"),[("药筐","meds","mail"),("邮袋","mail","meds")])
def test_commission_binds_the_requested_cargo_and_relocates_its_carrier(noun,item,other):
    world=new_world("tidepost")
    act(world,"move",destination="shed")
    act(world,"story_rule",rule="repair")
    act(world,"ask",target="tong",fact="path")
    words="请阿佟现在用旧推车运"+noun+"，贴旧堤外墙的石脊走。"
    proposed={"action":"story_rule","rule":"land","item":other}
    chosen=concrete_action(proposed,world.dm_view(),words)
    assert chosen["item"]==item
    assert world.apply(chosen,words)["outcome"]=="success"
    assert world._holder(item)=="tong" and world._holder(other)=="shed"
    assert "tong" not in world.present and "阿佟推车走了" in world.description()
    world=type(world).from_dict(world.to_dict(),world.seed,world.pc)
    act(world,"wait",until_minute=world.clock+5)
    assert world._holder(item)=="delivered" and world.positions()["tong"]=="opposite"
    assert not world.knows("player","arrival:land/"+item)
    assert world.enact("land",other)[1]=="blocked"


def test_mixed_question_splits_known_from_unknown_without_teaching_the_witness():
    w=new_world("tidepost")
    words="问小余：药要送给谁，邮袋里是什么？"
    r=w.apply({"action":"ask","target":"yu","fact":"clinic"},words)
    assert r["voiced"] and "药签不归我填" in r["beats"][0] and "六封" in r["beats"][0]
    assert w.knows("player","testimony:six_receipts") and not w.knows("player","exam") and not w.knows("yu","clinic") and not w.knows("player","clinic")


@pytest.mark.parametrize(("story","paper","venue","named_site"),[
    ("tidepost","空白便笺","东栈桥","船尾"),
    ("emberlight_demo_v1","抄录纸","黑松林","渡口"),
])
def test_free_form_paper_prop_and_landmark_use_the_same_world_primitives(story,paper,venue,named_site):
    w = new_world(story)
    text = "拿出"+paper+"，折一只小船。"
    p = ground_plan({"action":"improvise"},w.dm_view(),text)
    assert w.apply(p,text)["outcome"]=="success"
    assert any(v["name"]=="折纸·小船" and v["holder"]=="player" for v in w.state["items"].values())
    go = "我去"+venue+"的"+named_site+"。"
    p = ground_plan({"action":"move"},w.dm_view(),go)
    w.apply(p,go)
    assert named_site in w.player_view()["location"]["name"]
    assert w._holder("sunsteel_ingot")!="player"


@pytest.mark.parametrize(("text","item"),[
    ("把防潮邮袋交给阿佟，让他推车贴旧堤外墙走石脊，赶在潮头前送信。","mail"),
    ("把冷藏药筐搬到棚边，交给阿佟，拜托他沿堤送到青岬诊所。","meds"),
])
def test_named_handover_before_an_order_keeps_its_referent(text,item):
    w=new_world("tidepost")
    p=concrete_action({"action":"story_rule","rule":"land"},w.dm_view(),text)
    assert p["item"]==item


def test_only_witnessed_departure_updates_a_prior_observation():
    for there in (True,False):
        w=new_world("emberlight_demo_v1")
        act(w,"move",destination="cellar")
        w.learn("wrapped_steel","player","查看架下")
        if not there:
            act(w,"move",destination="village_square")
        w._advance(19*60+25,allow_interrupt=False)
        clue=next(f for f in w.player_view()["clues"] if f["id"]=="wrapped_steel")
        assert ("已被拖走" in clue["text"])==there
        assert "cart" not in clue["text"]


@pytest.mark.parametrize("story,key,who,other", [
    ("emberlight_demo_v1","wolf_bench","kids_troupe","mira_blacksmith"),
    ("tidepost","wheel_cloth","tong","yu"),
])
def test_terms_survive_departure_and_require_actual_work(story,key,who,other):
    w = new_world(story)
    if story == "tidepost":
        act(w,"move",destination="shed")
    def deal(mode):
        return act(w,"agreement",target=who,agreement=key,mode=mode)
    items = {i:v["holder"] for i,v in w.state["items"].items()}
    deal("offer")
    assert w.agreement_status(key)=="offered"
    assert w.npc_view(who)["agreements"][0]["id"] == key
    assert not w.npc_view(other)["agreements"]
    deal("accept")
    assert deal("settle")["outcome"]=="blocked"
    assert items == {i:v["holder"] for i,v in w.state["items"].items()}
    assert not w.state["memories"][other]
    w = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    if story == "tidepost":
        act(w,"move",destination="office")
        assert deal("recall")["outcome"]=="blocked"
        act(w,"move",destination="shed")
        act(w,"story_rule",rule="repair")
    else:
        act(w,"move",destination="forge")
        assert deal("recall")["outcome"]=="blocked"
        act(w,"story_rule",rule="work_stage_light")
        act(w,"move",destination="village_square")
        act(w,"story_rule",rule="hand_stage_light")
    assert deal("settle")["outcome"]=="success"
    assert deal("settle")["outcome"]=="already"
    assert w.player_view()["agreements"][0]["status"]=="已兑现"


def test_invitation_resolves_in_departure_scene_and_expires():
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    direct = {"action":"invite","target":"tong","trip":"wall"}
    assert w.apply(direct,"请你跟我去旧堤")["outcome"]=="blocked" and w.location=="shed"
    act(w,"story_rule",rule="repair")
    assert w.apply(direct,"请你跟我去旧堤")["outcome"]=="success"
    assert w.location == "wall" and "tong" in w.present
    assert w.npc_view("tong")["memory"][-1]["speaker"]=="亲历"
    w.state["clock"] += 6
    assert w.positions()["tong"]=="shed"


def test_invitation_needs_a_named_trip_and_binds_the_addressee_before_the_destination():
    from intent import invitation_intent
    w=new_world("tidepost")
    text="我问阿佟能不能陪我去找乔姐。"
    guess={"action":"ask","target":"qiao","destination":"wall"}
    p=invitation_intent(guess,w.dm_view(),text)
    assert p=={"action":"invite","target":"tong","trip":None}
    assert "没有这位同行人" in w.apply(p,text)["beats"][0]
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    assert "往哪儿走" in w.apply(p,text)["beats"][0] and w.location=="shed"
    assert invitation_intent(guess,w.dm_view(),"我问阿佟愿不愿意陪我喝茶，聊聊旧石堤。") is None
    named="我问阿佟能不能陪我去旧石堤找乔姐。"
    route=invitation_intent(guess,w.dm_view(),named)
    assert route["target"]=="tong" and w.apply(route,named)["outcome"]=="success"
    assert w.location=="wall" and "tong" in w.present


def test_inviting_a_driver_to_move_a_load_is_a_request_at_the_cart():
    from intent import convoy_invitation
    world = new_world("emberlight_demo_v1")
    world.state.update(clock=1200,location="forest_edge",site="ferry")
    world._give("sunsteel_ingot","cart")
    words = "我邀请车夫连箱拉回米拉铺子，由米拉当面指认三道錾纹。奈娅和我跟车，车夫仍掌缰。"
    request = convoy_invitation(world.dm_view(),words)
    assert request == {"action":"invite","trip":"forge","target":"ferry_carter","with_load":True}
    ruling = world.apply(request,words)
    assert "等人点货" in "".join(ruling["beats"]) and ruling["outcome"]=="blocked"
    assert world.location=="forest_edge" and world._holder("sunsteel_ingot")=="cart"
    assert not world.state.get("escorts") and not world.knows("mira_blacksmith","caught")
    assert convoy_invitation(world.dm_view(),"如果"+words) is None
    assert convoy_invitation(world.dm_view(),"我不"+words[1:]) is None


def test_permission_to_walk_with_someone_does_not_cover_transporting_their_load():
    from intent import convoy_invitation
    world = new_world("tidepost")
    act(world,"move",destination="shed")
    words = "我邀请阿佟把货箱运到旧石堤，我也跟车。"
    unrepaired = world.apply(convoy_invitation(world.dm_view(),words),words)
    assert unrepaired["outcome"]=="blocked" and "我可以陪你" not in "".join(unrepaired["beats"])
    act(world,"story_rule",rule="repair")
    ruling = world.apply(convoy_invitation(world.dm_view(),words),words)
    assert ruling["outcome"]=="blocked" and "货怎么交运" in "".join(ruling["beats"])
    assert world.location=="shed" and world._holder("mail")=="shed"


@pytest.mark.parametrize("story,words,rule,item,who",[
    ("emberlight_demo_v1","我摘下铜徽借给孩子，请他试试反光。","try_reflector","badge","kids_troupe"),
    ("tidepost","把油布递给乔姐当信号旗挥一挥。","signal_skiff","rag","qiao"),
])
def test_item_purpose_has_an_observable_trial_and_a_later_effect(story,words,rule,item,who):
    from intent import trial_intent
    w=new_world(story)
    if story=="tidepost":
        act(w,"move",destination="shed")
        act(w,"story_rule",rule="repair")
        act(w,"story_rule",rule="lend_rag")
        act(w,"move",destination="pier")
    assert trial_intent({"action":"ask"},w.dm_view(),"要是"+words+"会怎么样？") is None
    plan=trial_intent({"action":"improvise","target":who},w.dm_view(),words)
    assert plan=={"action":"story_rule","rule":rule}
    result=w.apply(plan,words)
    assert result["outcome"]=="success"
    assert w._holder(item)==who and w.flags[rule]
    assert result["beats"][0] in str(w.npc_view(who)["memory"])
    assert w.epilogues()[-1] in [row["text"] for row in w.seed["epilogues"] if row["if"].get("flag")==[rule,True]]


def test_promised_cargo_uses_the_carriers_actual_route_knowledge():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    terms={"agreement":"wheel_cargo/mail","target":"tong"}
    act(w,"agreement",**terms,mode="offer")
    act(w,"agreement",**terms,mode="accept")
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    act(w,"story_rule",rule="repair")
    assert not w.knows("player","path")
    assert act(w,"story_rule",rule="land",item="meds")["outcome"]=="blocked"
    assert w.apply({"action":"agreement", **terms,"mode":"settle"},"我把邮袋交给阿佟。")["outcome"]=="success"
    assert w.agreement_status("wheel_cargo/mail")=="in_transit"
    act(w,"wait",until_minute=w.clock+7)
    assert w.agreement_notes()[0]["status"]=="已交运，待回单"
    act(w,"attend")
    assert w.agreement_status("wheel_cargo/mail")=="in_transit"
    assert not w.knows("player","arrival:land/mail")
    assert w.state["ending"]["receipts"][0]["agreement"]=="wheel_cargo/mail"
    assert w.state["ending"]["receipts"][0]["source"]=="次日交班的签收路单"
    assert w._holder("mail")=="delivered" and not w.knows("player","path")


def test_later_trip_and_immediate_delivery_are_parsed_after_the_first_step():
    from intent import ordered_stages
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"agreement",target="tong",agreement="wheel_cargo/meds",mode="offer")
    assert ordered_stages("我同意，把药筐交给阿佟。",w.dm_view())==("我同意","把药筐交给阿佟。")
    assert ordered_stages("如果我同意，把药筐交给谁？",w.dm_view()) is None
    assert ordered_stages("我在棚里等到五点，再去栈桥。",w.dm_view())==("我在棚里等到五点","再去栈桥。")
    reply=w.topical_reply("tong","药筐和邮袋分别送给谁？")
    assert "诊所" in reply


def test_shared_question_mentions_both_items_without_leaking_the_other_witness():
    w=new_world("tidepost")
    text="我问小余，药筐和邮袋分别送给谁，若今夜不能送到会怎样？"
    reply=w.topical_reply("yu",text)
    assert "药签不归我填" in reply and "六封" in reply
    assert not w.knows("player","clinic") and w.knows("player","testimony:six_receipts") and not w.knows("player","exam")


def test_commission_with_second_cargo_reserved_for_self_is_no_new_quote():
    from intent import agreement_intent, errand_intent
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    words="跟阿佟说：“拜托你推冷藏药筐走旧石堤去青岬诊所。我拿防潮邮袋去东栈桥赶船。”帮他把药筐绑稳。"
    guess={"action":"agreement","agreement":"wheel_cargo/meds","mode":"offer","target":"tong"}
    assert agreement_intent(guess,w.dm_view(),words) is None
    assert errand_intent(guess,w.dm_view(),words)=={"action":"story_rule","rule":"land","item":"meds"}


@pytest.mark.parametrize(("story","thing","who"),[
    ("emberlight_demo_v1","badge","kids_troupe"),("tidepost","rag","yu")])
def test_player_lends_and_can_reclaim_from_the_same_person(story,thing,who):
    w=new_world(story)
    if story=="tidepost":
        act(w,"move",destination="shed")
        act(w,"story_rule",rule="repair")
        act(w,"story_rule",rule="lend_rag")
        act(w,"move",destination="office")
    assert w.apply({"action":"lend","item":thing,"target":who},"把它借给你用。")["outcome"]=="success"
    assert w._holder(thing)==who
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert w.apply({"action":"lend","item":thing,"target":who},"把它借给你用。")["outcome"]=="already"
    assert w.apply({"action":"reclaim","item":thing,"target":who},"我来要回借出去的东西。")["outcome"]=="success"
    assert w._holder(thing)=="player" and thing not in w.state["loans"]


def test_checklist_does_not_reveal_the_distant_store():
    w=new_world("emberlight_demo_v1")
    act(w,"inspect",destination="chapel")
    assert w.knows("player","incense_list") and not w.knows("player","need_incense")
    snapshot=w.to_dict()
    snapshot["facts"]["need_incense"]["sources"]["player"]={"source":"地窖清单","at":w.clock}
    restored=type(w).from_dict(snapshot,w.seed,w.pc)
    assert not restored.knows("player","need_incense") and restored.knows("priest_alaric","need_incense")


def test_declined_or_overdue_terms_do_not_revive_on_attempted_settlement():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    args={"target":"tong","agreement":"wheel_cargo/mail"}
    act(w,"agreement",**args,mode="offer")
    act(w,"agreement",**args,mode="decline")
    assert act(w,"agreement",**args,mode="settle")["outcome"]=="blocked"
    assert w.agreement_status("wheel_cargo/mail")=="declined"
    act(w,"agreement",**args,mode="offer")
    act(w,"agreement",**args,mode="accept")
    w.state["clock"]=994
    assert act(w,"agreement",**args,mode="settle")["outcome"]=="missed"
    assert w.agreement_status("wheel_cargo/mail")=="expired" and w._holder("mail")=="shed"


def test_timed_crossing_checks_load_elapsed_time_and_reverse_travel():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    act(w,"move",destination="wall")
    assert act(w,"move",destination="opposite")["outcome"]=="blocked" and w.location=="wall"
    act(w,"place",item="meds")
    w.state["clock"]=994
    assert act(w,"move",destination="opposite")["outcome"]=="success" and w.clock==1000
    assert act(w,"move",destination="wall")["outcome"]=="blocked" and w.location=="opposite"


def test_failed_return_does_not_reveal_an_unmet_suspect():
    w=new_world("emberlight_demo_v1")
    w._give("sunsteel_ingot","outside")
    w._finish()
    assert "哈兰" not in w.state["ending"]["text"]


def test_named_cargo_before_a_pronoun_stays_bound_to_real_transfer_and_receipt():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"ask",target="tong",fact="path")
    text="我从棚里领出防潮邮袋，递到车边阿佟手里，让他马上走石脊。"
    proposal=concrete_action({"action":"story_rule","rule":"land"},w.dm_view(),text)
    assert proposal["item"]=="mail" and w.apply(proposal,text)["outcome"]=="success"
    restored=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert restored.player_view()["receipts"]==[{"item":"mail","text":"你在帆布棚把防潮邮袋托给阿佟，看着他推车往旧石堤去了。","at":w.clock-2}]


def test_unavailable_companion_refuses_before_the_player_leaves():
    from intent import invitation_intent
    w=new_world("emberlight_demo_v1")
    who="village_head"
    text="我请奥尔德陪我去礼拜堂。"
    p=invitation_intent({"action":"ask","target":who,"destination":"chapel"},w.dm_view(),text)
    assert p=={"action":"invite","target":who,"trip":"chapel"}
    assert w.apply(p,text)["outcome"]=="blocked" and w.location=="village_square"


def test_ending_commits_boat_arrival_before_exposing_the_final_scene():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    act(w,"move",destination="pier")
    act(w,"story_rule",rule="ship_meds")
    result=act(w,"wait",until_minute=1020)
    assert result["finished"] and w._holder("meds")=="clinic" and w._holder("mail")=="shed"
    assert "qiao" not in w.present and w.positions()["qiao"]=="opposite"
    r=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert r._holder("meds")=="clinic" and r.state["items"]["meds"]["transfers"][-1]["at"]==1028


def test_lamp_handover_uses_the_named_recipient_and_existing_payment_counts():
    from intent import addressed_handover
    w=new_world("emberlight_demo_v1")
    act(w,"story_rule",destination="forge",rule="work_stage_light")
    text="回广场，把薄铜戏灯交给奶奶，让她拿着。约好明晚她晃两下灯，小栀就向她鞠躬。"
    p=addressed_handover(w.dm_view(),text)
    assert p=={"action":"story_rule","rule":"elder_stage_light","destination":"village_square"}
    assert w.apply(p,text)["outcome"]=="success" and w._holder("stage_light")=="grandmother"
    args={"agreement":"wolf_bench","target":"kids_troupe"}
    act(w,"agreement",**args,mode="offer")
    act(w,"agreement",**args,mode="accept")
    assert not w.flags.get("front_bench") and w.agreement_status("wolf_bench")=="accepted"
    other=new_world("emberlight_demo_v1")
    act(other,"story_rule",destination="forge",rule="work_stage_light")
    act(other,"story_rule",destination="village_square",rule="hand_stage_light")
    act(other,"agreement",**args,mode="offer")
    act(other,"agreement",**args,mode="accept")
    assert other.flags["front_bench"] and other.agreement_status("wolf_bench")=="settled"


def test_missing_deadline_does_not_repeat_an_affirmative_promise():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    w.state["clock"]=996
    r=act(w,"agreement",agreement="wheel_cargo/meds",target="tong",mode="offer")
    assert r["outcome"]=="missed" and "不接" in r["beats"][0] and "答应" not in r["beats"][0]
    assert w._holder("meds")=="shed" and not w.agreement_notes()


def test_current_spoken_report_can_be_heard_when_the_model_changes_one_pronoun():
    from dialogue_platform import audible_words
    words="告诉托马斯老卫兵，渡口的木箱露出三道錾纹。请他去看住车。"
    p={"action":"share","utterance":"渡口的木箱露出三道錾纹。请你去看住车。"}
    assert audible_words(p,words)=="渡口的木箱露出三道錾纹"


def test_looking_at_a_broken_cart_does_not_repair_it():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    text="一起看看旧车哪里坏了"
    proposed={"action":"story_rule","rule":"repair","target":"tong"}
    p=ground_plan(proposed,w.dm_view(),text)
    assert p["rule"]=="repair_inspect"
    assert w.apply(p,text)["outcome"]=="success" and not w.matches({"helped":"tong"})
    assert act(w,"story_rule",rule="repair")["outcome"]=="success"


@pytest.mark.parametrize(("story","key","who","other","item","start","registrar"),[
    ("emberlight_demo_v1","steel_marks","scout_naia","mira_blacksmith","sunsteel_ingot","forest_edge","merchant_harlan"),
    ("tidepost","clinic_tag","tong","yu","meds","shed","qiao"),
])
def test_witness_separates_visible_marks_from_actual_custody(story,key,who,other,item,start,registrar):
    w=new_world(story)
    if story.startswith("ember"):
        w.state["clock"]=1170
        w._give(item,"cart")
        w.learn("cart_cargo","player","查看箱口")
    act(w,"move",destination=start)
    if story.startswith("ember"):
        act(w,"story_rule",rule="guide_ferry")
    assert act(w,"witness",target=other,exhibit=key)["outcome"]=="blocked"
    assert not w.knows(other,"seen:"+key)
    assert act(w,"witness",target=who,exhibit=key)["outcome"]=="success"
    assert w.knows(who,"seen:"+key) and not w.knows(who,"handoff:"+key)
    assert w._holder(item)!="player"
    act(w,"story_rule",rule=w.seed["exhibits"][key]["take_rule"])
    assert w._holder(item)=="player" and w.knows(who,"handoff:"+key)
    assert not w.knows(other,"handoff:"+key) and not w.knows(registrar,"record:"+key)
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert w.state["attestations"][key][who]["handoff"]["to"]=="player"
    if story=="tidepost":
        act(w,"move",destination="pier")
    else:
        act(w,"move",destination=start)
    result=act(w,"identify",target=registrar,exhibit=key)
    assert result["outcome"]=="success" and w.knows(registrar,"record:"+key)
    assert not w.knows(registrar,"handoff:"+key)
    assert act(w,"identify",target=registrar,exhibit=key)["outcome"]=="already"


def test_no_hindsight_or_remote_witness_and_no_automatic_take_on_a_question():
    from intent import exhibit_intent
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    query="请阿佟做见证，看看药签。我能否把药筐提起来？"
    p=exhibit_intent(w.dm_view(),query)
    assert p["action"]=="witness" and w.apply(p,query)["outcome"]=="success"
    assert w._holder("meds")=="shed"
    act(w,"move",destination="office")
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    assert not w.knows("tong","handoff:clinic_tag")
    act(w,"move",destination="office")
    act(w,"witness",target="yu",exhibit="clinic_tag")
    assert w.knows("yu","seen:clinic_tag") and not w.knows("yu","handoff:clinic_tag")


def test_exact_ferry_actions_keep_the_witness_and_registrar_distinct():
    from intent import exhibit_intent
    w=new_world("emberlight_demo_v1")
    a="我请奈娅做见证，当着哈兰的面把箱中那块有三道錾纹的钢取出来。"
    p=exhibit_intent(w.dm_view(),a)
    assert [(s["action"],s.get("target")) for _,s in p["steps"]]==[("witness","scout_naia"),("story_rule",None)]
    b="我指着木箱给哈兰看：“日耀钢，三道錾纹，请在货单上记清。我来取回日耀钢交给米拉。”"
    assert exhibit_intent(w.dm_view(),b)=={"action":"identify","exhibit":"steel_marks","target":"merchant_harlan"}


def test_a_listener_hears_the_witness_without_becoming_an_eyewitness():
    from intent import exhibit_intent
    w=new_world("emberlight_demo_v1")
    w.state["clock"]=1170
    w._give("sunsteel_ingot","cart")
    w.learn("cart_cargo","player","看箱口")
    act(w,"move",destination="forest_edge")
    act(w,"story_rule",rule="guide_ferry")
    act(w,"witness",target="scout_naia",exhibit="steel_marks")
    words="请奈娅向赶车人作证，说明这块日耀钢是谁取出的。"
    p=exhibit_intent(w.dm_view(),words)
    assert "没看见" in "".join(w.apply(p,words)["beats"])
    assert w.knows("ferry_carter","seen:steel_marks") and not w.knows("ferry_carter","handoff:steel_marks")
    act(w,"story_rule",rule="recover_examined_steel")
    w.apply(p,words)
    assert w.knows("ferry_carter","handoff:steel_marks")
    assert "当面作证" in w.state["facts"]["handoff:steel_marks"]["sources"]["ferry_carter"]["source"]
    assert "ferry_carter" not in w.state["attestations"]["steel_marks"]


def test_two_actors_keep_their_own_cargo_and_can_decline_a_different_method():
    from intent import ordered_stages
    w = new_world("tidepost")
    view = w.dm_view()
    words = "阿佟，请你把防潮邮袋装上推车走旧石堤送到对岸招考处，我带冷藏药筐去赶末船。"
    first, second = ordered_stages(words,view)
    assert second == "我带冷藏药筐去赶末船。"
    assert concrete_action({"action":"story_rule","rule":"land"},view,first)["item"] == "mail"
    act(w,"move",destination="shed")
    plan = concrete_action({"action":"story_rule","rule":"land"},w.dm_view(),"请阿佟背邮袋走旧石堤。")
    assert "背不得" in "".join(w.apply(plan,words)["beats"])
    assert w._holder("mail") == "shed"


def test_a_requested_favor_can_be_kept_after_curtain_or_missed():
    from intent import favor_intent
    w = new_world("emberlight_demo_v1")
    offer = "我问灰烬少年剧团：奶奶喜欢最后一排，你们愿意在谢幕时走到她跟前，让她摸一摸狼耳朵吗？"
    redeem = "现在谢幕了，我扶着奶奶的手触碰纸狼耳朵，听听她给孩子们说什么。"
    w.apply(favor_intent(w.dm_view(),offer),offer)
    assert w.agreement_status("curtain_visit") == "accepted"
    plan = favor_intent(w.dm_view(),redeem)
    assert w.apply(plan,redeem)["outcome"] == "blocked"
    w.state["clock"] = 1195
    assert w.apply(plan,redeem)["outcome"] == "success"
    restored = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert restored.agreement_status("curtain_visit") == "settled"
    assert any("硬纸折痕" in row["text"] for row in restored.state["memories"]["grandmother"])
    assert any("折角" in line for line in restored.epilogues())
    assert favor_intent(w.dm_view(),"我想问奶奶还记得狼耳朵吗？") is None


def test_carrying_at_the_origin_preserves_the_stop_and_speech_between_two_trips():
    from intent import carrying_trip
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    text = "我扛起防潮邮袋，穿过邮所时告诉小余药已过堤，再赶到东栈桥找乔姐，把邮袋放进船上大舱位，用钥匙扣紧。"
    steps = carrying_trip(w.dm_view(),text)["steps"]
    assert [p["action"] if p else words for words,p in steps] == ["take","move","告诉小余药已过堤","move","story_rule"]
    assert steps[-1][1]["rule"] == "ship_mail"
    for words,plan in steps:
        if plan:
            assert w.apply(plan,words)["outcome"] == "success"
    assert w._holder("mail") == "boat" and w.location == "pier"
    assert carrying_trip(w.dm_view(),"假如我扛起药筐去东栈桥呢？") is None


def test_relay_distinguishes_a_firsthand_receipt_from_an_unverified_report():
    from intent import relay_receipt, route_question
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    words = "阿佟，我想让药上船。旧石堤能推车绕到对岸吗？六封回执今天就得盖章，我愿意自己跟车去。"
    w.apply(route_question(w.dm_view(),words),words)
    assert w.knows("player","path") and w.agreement_notes() == []
    act(w,"move",destination="office")
    report = "告诉小余药已过堤"
    plan = relay_receipt(w.dm_view(),report)
    assert "回单" in "".join(w.apply(plan,report)["beats"])
    assert not w.knows("yu",plan["fact"])
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"story_rule",rule="land",item="meds")
    act(w,"move",destination="office")
    assert not w.knows("yu",plan["fact"])
    w.apply(plan,report)
    assert not w.knows("yu",plan["fact"])
    departure = relay_receipt(w.dm_view(),"告诉小余药已经出发")
    w.apply(departure,"告诉小余药已经出发")
    assert w.state["facts"][departure["fact"]]["sources"]["yu"]["source"] == "玩家当面转告"
    assert relay_receipt(w.dm_view(),"告诉小余药没有过堤") is None


def test_trial_can_use_a_prop_already_in_the_actors_hands():
    w = new_world("emberlight_demo_v1")
    w._give("badge","kids_troupe")
    assert act(w,"story_rule",rule="try_reflector")["outcome"] == "success"
    assert len(w.state["items"]["badge"]["transfers"]) == 1


def test_guide_learns_the_view_at_the_ferry_by_going_with_the_player():
    w = new_world("emberlight_demo_v1")
    act(w,"move",destination="forest_edge")
    result = act(w,"story_rule",rule="guide_ferry")
    assert result["outcome"]=="success" and w.state["site"]=="ferry"
    assert "只有麻绳" in "".join(result["beats"])
    assert "只有麻绳" in w.state["memories"]["scout_naia"][-1]["text"]
    w._give("sunsteel_ingot","cart")
    assert "车还在跳板这头" in "".join(act(w,"story_rule",rule="guide_ferry")["beats"])


def test_reading_one_label_grants_only_the_readers_own_observation():
    from intent import exhibit_intent
    w = new_world("tidepost")
    words = "读一读冷藏药筐上的货签，看看它能在路上撑多久。"
    plan = exhibit_intent(w.dm_view(),words)
    assert w.apply(plan,words)["outcome"] == "blocked"
    act(w,"move",destination="shed")
    assert "签上没写" in "".join(w.apply(plan,words)["beats"])
    assert w.knows("player","clinic") and not w.knows("player","exam")
    assert not w.knows("tong","seen:clinic_tag") and w.witness_notes() == []
    assert w._holder("meds") == "shed"
    assert exhibit_intent(w.dm_view(),"查看药筐和邮袋上的货签。") is None


def test_hearing_a_deadline_then_reading_the_label_unlocks_different_information():
    w = new_world("tidepost")
    words = "问小余：邮袋里是什么急件？如果让它留下，最迟还有什么办法送到？"
    w.apply({"action":"ask","target":"yu","fact":"exam"},words)
    heard = w.facts_for("player")
    assert all("招考" not in row["text"] for row in heard)
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    act(w,"move",destination="shed")
    act(w,"share",target="tong",fact="testimony:six_receipts")
    assert w.knows("tong","testimony:six_receipts") and not w.knows("tong","exam")
    labels = next(key for key,rule in w.seed["rules"].items() if any(row[1]=="exam" for row in rule.get("learn",[])))
    act(w,"story_rule",rule=labels)
    assert w.knows("player","exam") and not w.knows("tong","exam")


@pytest.mark.parametrize(("place","seen"),[("wall","第二级石阶"),("office","缆环"),("shed","凉水绕到棚脚"),("pier","船身托起来")])
def test_rising_tide_has_one_world_time_and_local_signs(place,seen):
    w=new_world("tidepost")
    w.state.update(location=place,clock=999)
    words="".join(act(w,"wait",until_minute=1000)["beats"])
    assert seen in words and w.state["events"]==["flood"]
    if place!="wall":assert "车辙断在水里" not in words


def test_walking_toward_a_location_does_not_reveal_its_view_before_arrival():
    w=new_world("tidepost")
    w.state.update(location="shed",clock=998)
    result=act(w,"move",destination="wall")
    assert "脚下的水沟" in result["beats"][0]
    assert "已没在潮水里" in result["beats"][-1]
    assert w.location=="wall"


def test_going_with_the_cart_gives_an_eyewitness_receipt_and_costs_the_crossing_time():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    start=w.clock
    result=w.apply({"action":"story_rule","rule":"land","item":"meds"},"我和阿佟一起推车把药筐送到对岸。")
    assert result["outcome"]=="success" and w.clock==start+7 and w.location=="opposite"
    assert w.positions()["tong"]==w.location and w._holder("meds")=="delivered"
    assert w.state["facts"]["arrival:land/meds"]["sources"]["player"]["source"]=="在收件处亲眼看见"
    assert any("接货人点过数" in line for line in result["beats"])


def test_route_deadline_prevents_late_dispatch_and_does_not_move_cargo_or_create_receipt():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    w.state["clock"]=995
    assert act(w,"story_rule",rule="land",item="meds")["outcome"]=="blocked"
    assert not w.state.get("pending_arrivals") and not w.player_view()["receipts"]
    assert w._holder("meds")=="shed" and w.positions()["tong"]=="shed"


def test_named_box_can_be_opened_without_a_forced_transfer_or_conviction():
    from intent import inspect_contents
    w=new_world("emberlight_demo_v1")
    words="开箱验货，看清箱里装的是什么。"
    w.state.update(location="forest_edge",clock=1190)
    w._give("sunsteel_ingot","cart")
    plan=inspect_contents(w.dm_view(),words)
    assert w.apply(plan,words)["outcome"]=="blocked"
    w.state["site"]="ferry"
    assert "錾纹" in "".join(w.apply(plan,words)["beats"])
    assert w.knows("player","cart_cargo") and w._holder("sunsteel_ingot")=="cart"
    assert not w.flags.get("harlan_caught")


def test_boarding_depends_on_the_live_position_and_does_not_smuggle_the_second_parcel():
    from intent import passenger_intent
    w=new_world("tidepost")
    w.state.update(location="wall",clock=1000)
    text="回东栈桥赴乔姐五点收缆的约，我想跟船带药去对岸收件处。"
    plan=passenger_intent(w.dm_view(),text)
    assert plan=={"action":"story_rule","rule":"ask_deck","destination":"pier"}
    assert w.apply(plan,text)["outcome"]=="success" and w.location=="pier" and not w.state.get("site")
    w._give("mail","player")
    assert act(w,"story_rule",rule="board_deck")["outcome"]=="blocked"
    w.reach_landmark("deck")
    assert not w.state.get("site")
    act(w,"place",item="mail")
    act(w,"story_rule",rule="board_deck")
    off=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    act(off,"story_rule",rule="leave_deck")
    act(off,"attend")
    assert off.location=="pier" and not off.flags.get("rode_boat")
    act(w,"attend")
    assert w.location=="opposite" and w.flags["rode_boat"] and w._holder("mail")=="pier"


def test_repeat_wait_preserves_explicit_time_across_the_interruption():
    from intent import clock_wait
    w=new_world("emberlight_demo_v1")
    words="我安排好住宿，等到次日下午三点去村庄广场找米拉赴约。"
    plan=clock_wait(w.dm_view(),words)
    assert plan["until_minute"]==2340 and w.apply(plan,words)["interrupted"]
    words="等到明天15:00，在广场和米拉碰面。"
    plan=clock_wait(w.dm_view(),words)
    w.apply(plan,words)
    assert w.clock==2340 and not w.state["ending"]
    assert clock_wait(w.dm_view(),"我问米拉能不能等到明天15:00。") is None


@pytest.mark.parametrize(("name","who","origin","venue","at","words"),[
    ("emberlight_demo_v1","mira_blacksmith","forge","village_square",2340,"米拉，请你明天下午来广场告诉我昨晚的情况。"),
    ("tidepost","yu","office","pier",1000,"小余，请你今天16:40到东栈桥等我。"),
])
def test_meetings_have_a_time_place_and_real_attendance(name,who,origin,venue,at,words):
    from intent import meeting_intent
    w=new_world(name)
    if w.location!=origin:
        act(w,"move",destination=origin)
    proposal=meeting_intent(w.dm_view(),words)
    assert proposal and w.apply(proposal,words)["outcome"]=="success"
    assert w.location==origin and w.player_view()["meetings"][0]["status"]=="已约好"
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    w.state["clock"]=at-12
    absent=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    act(w,"move",destination=venue)
    result=act(w,"wait",until_minute=at+20,continue_wait=True)
    assert w.clock==at and w.location==venue and who in w.present and result["interrupted"]
    assert "招了招手" in "".join(result["beats"])
    assert w.player_view()["meetings"][0]["status"]=="已碰面"
    act(absent,"wait",until_minute=at+17)
    assert absent.player_view()["meetings"][0]["status"]=="已过约定时段"
    assert all("见到来访者" not in row["text"] for row in absent.state["memories"][who])


def test_stopping_to_uncover_cargo_keeps_it_on_cart_until_explicitly_taken():
    from intent import approach_container
    w=new_world("emberlight_demo_v1")
    w.state["clock"]=1165
    w._give("sunsteel_ingot","cart")
    uncover="我把凳子空下，循着铁轮声追进黑松林，拿静默幻象在车前岔路摆出两盏巡夜人的灯，等车停了掀开货布。"
    seize="我以幻术拦停货车，趁它停稳把箱中的日耀钢取回。"
    assert approach_container(w.dm_view(),"如果有幻术拦停货车，我能把箱中的日耀钢取回吗？") is None
    for text in (uncover,seize):
        plan=approach_container(w.dm_view(),text)
        for words,step in plan["steps"]:
            assert w.apply(step,words)["outcome"] in ("already","success")
        assert w.knows("player","cart_cargo") and not w.flags.get("harlan_caught")
        assert w._holder("sunsteel_ingot")==("cart" if text==uncover else "player")


def test_relay_of_departure_can_leave_a_request_to_collect_a_later_receipt():
    from intent import relay_receipt
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"story_rule",rule="land",item="mail")
    act(w,"move",destination="office")
    text="我告诉小余，我在帆布棚把邮袋托给阿佟走石堤了。我去给药筐锁舱，他要是回来麻烦收回单。"
    p=relay_receipt(w.dm_view(),text)
    assert "夹子" in "".join(w.apply(p,text)["beats"])
    assert w.knows("yu","receipt:land/mail/mail") and not w.knows("yu","arrival:land/mail")
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert not w.knows("player","arrival:land/mail")
    act(w,"attend")
    receipt=w.player_view()["ending"]["receipts"][0]
    assert receipt["collected_by"]=="yu" and receipt["fact"]=="arrival:land/mail"
    assert w._holder("mail")=="delivered" and not w.knows("yu",receipt["fact"])


def test_wait_for_named_departure_stays_on_deck_and_preserves_epilogue_order():
    from intent import clock_wait
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    act(w,"move",destination="pier")
    act(w,"story_rule",rule="ship_meds")
    words="我在甲板上等到开船，随乔姐过岸。"
    assert clock_wait(w.dm_view(),words) is None
    act(w,"story_rule",rule="board_deck")
    p=clock_wait(w.dm_view(),words)
    arrived = w.apply(p,words)
    assert arrived["interrupted"] and not arrived["finished"]
    assert w.clock == 1028 and w.location == "opposite"
    assert "隔天交班" not in "".join(arrived["beats"])
    act(w,"attend")
    ending=w.player_view()["ending"]["text"]
    assert "你踩上对岸石阶" in "".join(arrived["beats"])
    assert ending.index("合上交班簿") < ending.index("隔天交班")
    assert "五点，末船收缆" not in ending


def test_preparing_to_leave_picks_up_cargo_at_its_real_location_first():
    from intent import carrying_trip
    w=new_world("tidepost")
    words="趁冰还没化，我抱起冷藏药筐准备赶末船。"
    plan=carrying_trip(w.dm_view(),words)
    assert plan=={"action":"take","item":"meds"}
    assert w.apply(plan,words)["outcome"]=="blocked"
    act(w,"move",destination="shed")
    assert w.apply(plan,words)["outcome"]=="success"
    assert w.location=="shed" and w._holder("meds")=="player"


@pytest.mark.parametrize("with_guide",[False,True])
def test_ferry_roster_hearing_and_chain_of_custody_follow_actual_company(with_guide):
    w=new_world("emberlight_demo_v1")
    act(w,"watch")
    act(w,"move",destination="forest_edge")
    assert "merchant_harlan" in w.present and "ferry_carter" not in w.present
    assert act(w,"invite",target="merchant_harlan")["outcome"]=="blocked"
    if with_guide:
        act(w,"story_rule",rule="guide_ferry")
    else:
        act(w,"move",destination="forest_edge",site="ferry")
    assert set(w.present)==({"ferry_carter","scout_naia"} if with_guide else {"ferry_carter"})
    w=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    w.record_dialogue("player","劳驾把箱盖扶稳。",w.present,addressed_to="ferry_carter")
    act(w,"story_rule",rule="examine_cart_crate")
    act(w,"witness",target="scout_naia",exhibit="steel_marks")
    act(w,"story_rule",rule="recover_examined_steel")
    assert w._holder("sunsteel_ingot")=="player" and w.knows("scout_naia","handoff:steel_marks")==with_guide
    receipt = w.state["receipts"]["sunsteel_ingot"]["text"]
    assert "三道錾纹" in receipt and "日耀钢" not in receipt
    assert not w.knows("merchant_harlan","caught")
    assert not any("扶稳" in m["text"] for m in w.state["memories"]["merchant_harlan"])
    assert any("扶稳" in m["text"] for m in w.state["memories"]["ferry_carter"])
    act(w,"move",destination="forest_edge")
    assert "merchant_harlan" in w.present and "ferry_carter" not in w.present
    assert act(w,"invite",target="merchant_harlan",trip="forge")["outcome"]=="success"
    assert w.location=="forge" and "merchant_harlan" in w.present


def test_shore_visitor_cannot_overhear_speech_on_deck_but_boat_crew_can():
    w=new_world("tidepost")
    act(w,"move",destination="pier")
    w.state.setdefault("relocations",{})["yu"]="pier"
    assert set(w.present)=={"qiao","yu"}
    act(w,"story_rule",rule="board_deck")
    assert set(w.present)=={"qiao"}
    w.record_dialogue("player","留心那根松绳。",["qiao","yu"])
    assert not any("松绳" in m["text"] for m in w.state["memories"]["yu"])
    assert any("松绳" in m["text"] for m in w.state["memories"]["qiao"])
    act(w,"story_rule",rule="leave_deck")
    assert set(w.present)=={"qiao","yu"}


@pytest.mark.parametrize(("story","place","words","item"),[
    ("tidepost","shed","我把药签抄在纸上。","blank"),
    ("emberlight_demo_v1","forest_edge","把货签的字抄在纸上。","paper"),
])
def test_transcription_requires_access_to_the_original_and_a_blank_sheet(story,place,words,item):
    from intent import object_record
    w=new_world(story)
    plan=object_record(w.dm_view(),words)
    assert w.apply(plan,words)["outcome"]=="blocked" and w._holder(item)=="player"
    act(w,"move",destination=place)
    if story.startswith("ember"):
        w.state["clock"]=1200
        w._give("sunsteel_ingot","cart")
        act(w,"move",destination=place,site="ferry")
        act(w,"story_rule",rule="examine_cart_crate")
    assert w.apply(plan,words)["outcome"]=="success" and w._holder(item)=="used"
    copy=w.state["items"]["copy_"+item]
    assert copy["copied_from"]==plan["exhibit"] and copy["written"] and copy["holder"]=="player"
    assert w.apply(plan,words)["outcome"]=="blocked"
    assert w.state.get("attestations",{})=={}


def test_explicit_pickup_with_a_future_destination_stays_at_the_shelf():
    from intent import carrying_trip
    w=new_world("tidepost")
    words="取冷藏药筐，准备带往东栈桥。"
    act(w,"move",destination="shed")
    assert w.apply(carrying_trip(w.dm_view(),words),words)["outcome"]=="success"
    assert w.location=="shed" and w._holder("meds")=="player"


def test_appearance_stays_unverified_until_the_smith_identifies_the_mark_in_person():
    w=new_world("emberlight_demo_v1")
    w._give("sunsteel_ingot","player")
    assert "银亮金属" in next(i["name"] for i in w.inventory_view() if i["id"]=="sunsteel_ingot")
    act(w,"move",destination="forge")
    act(w,"witness",target="mira_blacksmith",exhibit="steel_marks")
    assert "日耀钢" in next(i["name"] for i in w.inventory_view() if i["id"]=="sunsteel_ingot")


def test_reading_the_two_labels_discovers_only_the_labels_still_within_reach():
    from intent import read_group
    w=new_world("tidepost")
    words="去帆布棚看看两张货签。"
    p=read_group(w.dm_view(),words)
    assert w.apply(p,words)["outcome"]=="success"
    assert w.knows("player","clinic") and w.knows("player","mail_address")
    assert not w.knows("player","exam")
    w=new_world("tidepost")
    w._give("mail","tong")
    w.apply(read_group(w.dm_view(),words),words)
    assert w.knows("player","clinic") and not w.knows("player","mail_address")


def test_guide_offer_at_the_chapel_leads_to_a_real_visit_without_identifying_a_culprit():
    from intent import named_guide
    w=new_world("emberlight_demo_v1")
    w.state.update(clock=1230,location="chapel")
    words="罗恩，带我去看侧门的锁吧。站在你当时的位置，指给我看搬货的是从哪一边进来的。"
    p=named_guide(w.dm_view(),words)
    assert w.apply(p,words)["outcome"]=="blocked"
    w.learn("witness","player","孩子当面讲过")
    act(w,"confront",target="accomplice_steward",evidence=["witness"])
    assert w.apply(p,words)["outcome"]=="success"
    assert w.state["site"]=="side_door" and w.present==["accomplice_steward"]
    assert not w.knows("player","confession")


def test_watching_the_scheduled_boat_leave_neither_boards_nor_advances_it_early():
    from intent import clock_wait
    w=new_world("tidepost")
    words="帮乔姐收缆，目送末船开出去。"
    assert clock_wait(w.dm_view(),words) is None
    act(w,"move",destination="pier")
    assert w.apply(clock_wait(w.dm_view(),words),words)["finished"]
    assert w.state["departed_at"] == 1020 and w.clock == 1028
    assert w.location=="pier" and not w.flags.get("rode_boat")


def test_cargo_named_before_the_lifting_verb_travels_with_player_and_is_actually_loaded():
    from intent import carrying_trip
    words="把冷藏药筐提起来，抄最近的路送到东栈桥给乔姐上船。"
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    p=carrying_trip(w.dm_view(),words)
    assert [step["action"] for _,step in p["steps"]]==["take","move","story_rule"]
    for part,step in p["steps"]:
        assert w.apply(step,part)["outcome"]=="success"
    assert w._holder("meds")=="boat" and w.location=="pier" and w.state.get("site")!="deck"


def test_reporting_a_heard_sound_and_requesting_a_patrol_are_separate_actions():
    from intent import report_observation
    w=new_world("emberlight_demo_v1")
    words="我把刚听到的铁轮声和方向告诉托马斯，请他往林边看一眼。"
    assert report_observation(w.dm_view(),words) is None
    act(w,"watch")
    p=report_observation(w.dm_view(),words)
    assert [s["action"] for _,s in p["steps"]]==["tell_observation","dispatch"]
    for part,step in p["steps"]:
        assert w.apply(step,part)["outcome"]=="success"
    fact=p["steps"][0][1]["fact"]
    assert w.knows("old_guard_tomas",fact) and w.flags["guard_due"]>w.clock
    assert not w.knows("old_guard_tomas","guard_report")


def test_a_post_worker_can_hear_the_report_without_learning_the_cause_of_the_whistle():
    from intent import report_observation
    w=new_world("tidepost")
    act(w,"wait",until_minute=996)
    words="我把听到的两声短哨告诉小余。"
    p=report_observation(w.dm_view(),words)
    assert w.apply(p,words)["outcome"]=="success" and w.knows("yu",p["fact"])
    assert not w.knows("player","signal_code")


def test_following_an_observed_departure_uses_the_known_road_before_asking():
    from intent import follow_departure
    w=new_world("emberlight_demo_v1")
    words="米拉带着灯单独进林，我跟上她，叫住她，问可要我同行。"
    assert follow_departure(w.dm_view(),words) is None
    w.state["clock"]=1439
    act(w,"wait",until_minute=1440)
    p=follow_departure(w.dm_view(),words)
    assert p=={"action":"ask","target":"mira_blacksmith","destination":"forest_edge","utterance":"可要我同行"}
    w.apply(p,words)
    assert w.clock>=1454 and w.location=="forest_edge" and "mira_blacksmith" in w.present
    hidden=new_world("emberlight_demo_v1")
    hidden.state.update(clock=1439,location="cellar")
    act(hidden,"wait",until_minute=1440)
    assert not follow_departure(hidden.dm_view(),words)


def test_the_light_at_midnight_does_not_identify_a_person_from_a_separate_site():
    w=new_world("emberlight_demo_v1")
    w.state.update(clock=1439,location="forest_edge",site="ferry")
    result=act(w,"wait",until_minute=1440)
    assert "树隙" in "".join(result["beats"]) and "米拉" not in "".join(result["beats"])
    assert "mira_blacksmith" not in w.present and not w.recent_departures()


def test_joint_question_and_followup_repair_are_answered_at_each_source():
    from intent import ask_about_group, ordered_stages, route_question
    w=new_world("tidepost")
    words="我问小余，哪一件东西迟到最麻烦？两件各是谁来接？"
    result=w.apply(ask_about_group(w.dm_view(),words),words)
    lines="".join(result["beats"])
    assert "哪件更急" in lines and "药签" in lines and "六封" in lines
    assert not w.knows("player","clinic") and not w.knows("player","exam")
    act(w,"move",destination="shed")
    one,two=ordered_stages("我帮阿佟扶正翻倒的推车，问他旧石堤能不能送邮件过河。",w.dm_view())
    assert "扶正" in one
    act(w,"story_rule",rule="repair")
    p=route_question(w.dm_view(),two)
    assert w.apply(p,two)["outcome"]=="success" and w.knows("player","path")


def test_close_of_ceremony_fulfils_a_prior_request_and_reveals_only_public_facts():
    from intent import closing_request
    w=new_world("emberlight_demo_v1")
    w.state.update(clock=1800,location="forge")
    act(w,"prepare",item="substitute_wick")
    words="我跟米拉说替代灯的事得让村长和大家知道。回广场把刻符的来龙去脉告诉奥尔德，请他当众解释钢还没找到。"
    p=closing_request(w.dm_view(),words)
    assert p["destination"]=="village_square"
    w.learn("witness","player","孩子只私下说过")
    w.apply(p,words)
    key="public_explanation"
    assert w.agreement_status(key)=="accepted"
    assert w.knows("village_head","substitute_wick_ready") and not w.knows("old_guard_tomas","substitute_wick_ready")
    act(w,"wait",until="vespers")
    assert w.agreement_status(key)=="accepted"
    result=act(w,"attend")
    if not result["finished"]:
        result=act(w,"attend")
    assert result["finished"] and w.agreement_status(key)=="settled"
    ending=w.player_view()["ending"]["text"]
    assert ending.index("奥尔德扶住桌沿")<ending.index("铜丝上的符文")
    assert w.knows("old_guard_tomas","substitute_wick_ready") and not w.knows("old_guard_tomas","witness")
    saved=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert saved.player_view()==w.player_view()
    assert not saved.closing_agreements()


@pytest.mark.parametrize("at_pier",[False,True])
def test_the_departure_announcement_uses_the_actual_hold_and_requires_attendance(at_pier):
    from intent import closing_request
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    act(w,"move",destination="pier")
    act(w,"story_rule",rule="ship_meds")
    words="乔姐，请收缆前报一声舱里装了什么。"
    w.apply(closing_request(w.dm_view(),words),words)
    if not at_pier:
        act(w,"move",destination="office")
    act(w,"attend")
    ending=w.player_view()["ending"]["text"]
    assert ("乔姐扶住舱扣" in ending)==at_pier
    assert w.agreement_status("call_load")==("settled" if at_pier else "unfulfilled")
    assert w._holder("meds")=="clinic"


def test_explicit_loading_keeps_departure_promises_separate_from_the_cargo_action():
    from intent import load_at_station, ordered_stages
    w=new_world("tidepost")
    words="我去东栈桥，亲手把冷藏药筐装上末班船，请乔姐系好唯一的舱扣。"
    first,second=ordered_stages(words,w.dm_view())
    assert first=="我去东栈桥"
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    act(w,"move",destination="pier")
    p=load_at_station(w.dm_view(),second)
    assert w.apply(p,second)["outcome"]=="success"
    assert w._holder("meds")=="boat" and not w.agreement_notes()
    assert w.negotiate({"mode":"offer","agreement":"call_load","target":"qiao"})[1]=="blocked"


def test_asking_for_a_public_explanation_does_not_automatically_transfer_other_knowledge():
    from intent import closing_request
    w=new_world("emberlight_demo_v1")
    w.state.update(clock=1800,location="forge")
    act(w,"prepare",item="substitute_wick")
    words="回广场请奥尔德当众解释失钢。"
    w.apply(closing_request(w.dm_view(),words),words)
    assert w.agreement_status("public_explanation")=="accepted"
    assert not w.knows("village_head","substitute_wick_ready")


def test_named_loading_step_does_not_spawn_the_boat_operator():
    from intent import carrying_trip
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    w.state.setdefault("relocations",{})["qiao"]="office"
    text="我把冷藏药筐提起来，再送到东栈桥装船。"
    plan=carrying_trip(w.dm_view(),text)
    for words,step in plan["steps"]:
        result=w.apply(step,words)
    assert result["outcome"]=="blocked" and w.location=="pier" and w._holder("meds")=="player"
    assert "没在船边" in "".join(result["beats"])
    assert "乔姐用橹" not in w.description()


def test_the_offer_follows_the_exact_cargo_when_accepted_by_actual_dispatch():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"agreement",agreement="wheel_cargo/mail",target="tong",mode="offer")
    assert w.agreement_status("wheel_cargo/mail")=="offered"
    assert act(w,"story_rule",rule="land",item="mail")["outcome"]=="success"
    assert w.agreement_status("wheel_cargo/mail")=="in_transit"
    assert w.agreement_status("wheel_cargo/meds") is None
    act(w,"attend")
    assert w.player_view()["ending"]["receipts"][0]["agreement"]=="wheel_cargo/mail"


def test_sitting_with_the_elder_is_an_action_and_tomorrows_viewing_is_an_agreement():
    from intent import assist_person, attend_event, closing_request
    w=new_world("emberlight_demo_v1")
    scene="我扶小栀的奶奶在最后一排坐下。"
    assert "搭在你的腕" in "".join(w.apply(assist_person(w.dm_view(),scene),scene)["beats"])
    request="找小栀问能否让我陪奶奶一起看明晚演出。"
    assert w.apply(closing_request(w.dm_view(),request),request)["outcome"]=="success"
    words="我赴明天傍晚广场的灯节，按小栀的约定，坐到奶奶旁边看纸狼谢幕。"
    p=attend_event(w.dm_view(),words)
    assert p["action"]=="attend"
    for _ in range(5):
        if w.apply(p,words)["finished"]:
            break
    assert w.agreement_status("watch_with_elder")=="settled"
    assert "奶奶那排" in w.player_view()["ending"]["text"]
    assert not w.flags.get("front_bench")


def test_load_trip_visits_the_stated_waypoint_and_applies_the_load_to_the_held_cargo():
    from intent import carrying_trip
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    words="我抱起冷藏药筐，从邮所绕到东栈桥，把青岬诊所的货签给乔姐看，请她帮我扣上货舱。"
    p=carrying_trip(w.dm_view(),words)
    assert [(part["action"],part.get("destination")) for _,part in p["steps"]]==[
        ("take",None),("move","office"),("move","pier"),("story_rule",None)]
    for clause,part in p["steps"]:
        assert w.apply(part,clause)["outcome"]=="success"
    assert w._holder("meds")=="boat" and w._holder("mail")=="shed"


def test_one_addressed_question_can_ask_for_two_distinct_known_answers():
    w=new_world("emberlight_demo_v1")
    words="去米拉铁匠铺，问点灯到底要用日耀钢做什么。如果钢找不回来，有没有办法让明晚的孩子们照样演？"
    proposal={"action":"ask","target":"mira_blacksmith","destination":"forge","fact":"ritual_custody"}
    reply="".join(w.apply(proposal,words)["beats"])
    assert "折进灯座当芯" in reply and "纸狼还可以演" in reply
    assert w.knows("player","wick_purpose") and w.knows("player","stage_independent")
    assert w.flags["wick"]=="none" and "stage_light" not in w.state["items"]
    old=w.to_dict()
    del old["facts"]["stage_independent"]
    restored=type(w).from_dict(old,w.seed,w.pc)
    assert restored.knows("mira_blacksmith","stage_independent") and not restored.knows("player","stage_independent")


def test_asking_for_what_a_person_can_see_does_not_swallow_waiting_for_departure():
    from intent import clock_wait, ordered_stages
    w=new_world("tidepost")
    act(w,"move",destination="pier")
    words="我问乔姐，阿佟走堤有一会儿了，对岸有没有打出收药的信号？我留在栈桥等末班船离岸。"
    ask,wait=ordered_stages(words,w.dm_view())
    reply=w.apply({"action":"ask","target":"qiao"},ask)
    assert "要等回单" in "".join(reply["beats"])
    assert not w.knows("player","arrival:land/meds")
    assert w.apply(clock_wait(w.dm_view(),wait),wait)["finished"]
    assert w.state["departed_at"] == 1020 and w.clock == 1028 and not w.flags.get("rode_boat")


def test_an_unverified_role_cannot_be_invented_as_the_recipient_of_a_message():
    w=new_world("emberlight_demo_v1")
    act(w,"move",destination="tavern")
    words="我对罗恩说：“我不请你填名字。我只关心明晚那盏灯能不能亮起来。你能亲自替我送个口信给领钥匙的人，请他带钢回广场吗？”"
    reply=w.apply({"action":"ask","target":"accomplice_steward","fact":"key_register"},words)
    assert "找不到人收口信" in "".join(reply["beats"])
    assert not w.state["rumors"] and not w.knows("player","confession")
    assert w._holder("sunsteel_ingot")=="cellar"


def test_firsthand_report_reaches_the_listener_before_leaving_to_fetch_a_different_package():
    from intent import ordered_stages, pickup_after_travel, relay_receipt
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"story_rule",rule="land",item="meds")
    act(w,"move",destination="office")
    words="我告诉小余药已走堤，船舱留给邮袋了，不必拆蜡封。我转身回帆布棚把整只防潮邮袋背起来。"
    report,trip=ordered_stages(words,w.dm_view())
    plan=relay_receipt(w.dm_view(),report)
    assert w.apply(plan,report)["outcome"]=="success"
    assert w.knows("yu","receipt:land/meds/meds") and not w.knows("yu","arrival:land/meds")
    for clause,step in pickup_after_travel(w.dm_view(),trip)["steps"]:
        assert w.apply(step,clause)["outcome"]=="success"
    assert w.location=="shed" and w._holder("mail")=="player"


def test_quoted_instructions_after_actual_handover_do_not_reduce_it_to_acceptance():
    from intent import fulfill_offered_commission
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"agreement",agreement="wheel_cargo/mail",target="tong",mode="offer")
    words="我把防潮邮袋从钩下提起交给阿佟：“现在走。请你送到对岸招考处，亲手拿到章。药筐归我。”"
    p=fulfill_offered_commission(w.dm_view(),words)
    assert p["item"]=="mail" and w.apply(p,words)["outcome"]=="success"
    assert w._holder("mail")=="tong" and w._holder("meds")=="shed"
    assert w.agreement_status("wheel_cargo/mail")=="in_transit"


def test_custody_request_keeps_the_seal_and_requires_separate_permission_to_repack():
    from intent import addressed_handover
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="mail")
    words="回潮尺邮所，把防潮邮袋交给小余保管，告诉他石脊已经断路，请他留下误点记录。"
    p=addressed_handover(w.dm_view(),words)
    assert w.apply(p,words)["outcome"]=="success"
    assert w.location=="office" and w._holder("mail")=="yu"
    assert w.apply({"action":"story_rule","rule":"wrap"},words)["outcome"]=="blocked"
    assert "packet" not in w.state["items"]
    assert w.apply({"action":"story_rule","rule":"wrap"},"我和小余一起把六张回执重新包进蜡布薄信套。")["outcome"]=="success"
    assert w._holder("mail")=="repacked" and w._holder("packet")=="player"


def test_already_being_at_the_named_stop_does_not_cost_the_last_minute_to_load():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="meds")
    act(w,"move",destination="pier")
    act(w,"wait",until_minute=1016)
    result=act(w,"move",destination="pier")
    assert w.clock==1016 and result["beats"]==["你就在东栈桥。"]
    assert act(w,"story_rule",rule="ship_meds")["finished"] and w._holder("meds")=="clinic"


@pytest.mark.parametrize(("words","commits"),[
 ("小余，我不让你把邮袋改包。",False),
 ("小余，可不可以改包邮袋？",False),
 ("我告诉小余，千万别现在把邮袋改包。",False),
 ("假如船没来，我们拆封邮袋。",False),
 ("把六封信从旧袋抽出来，装进小余拿的薄信套封好。",True),
 ("换小号蜡布套吧，小余，你拆开它，我把六封信重新封好。",True),
])
def test_the_model_cannot_turn_discussion_or_a_negation_into_repacking(words,commits):
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="mail")
    act(w,"move",destination="office")
    w.apply({"action":"story_rule","rule":"keep_mail_sealed"},"我把防潮邮袋交给小余保管。")
    result=w.apply({"action":"story_rule","rule":"wrap"},words)
    assert (result["outcome"]=="success")==commits
    assert w._holder("mail")==("repacked" if commits else "yu")


def test_pick_up_before_returning_follows_the_players_addressed_order():
    from intent import carrying_trip
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    words="我拎起防潮邮袋回潮尺邮所，给小余看邮签，请他盖末班邮戳。"
    p=carrying_trip(w.dm_view(),words)
    assert p["steps"][0][1]=={"action":"take","item":"mail"}
    assert p["steps"][1][1]=={"action":"move","destination":"office"}
    for clause,step in p["steps"][:2]:
        assert w.apply(step,clause)["outcome"]=="success"
    assert w.location=="office" and w._holder("mail")=="player" and "packet" not in w.state["items"]


def test_carter_can_answer_for_his_payment_without_identifying_the_payer_or_becoming_a_guide():
    from intent import object_record, show_inscription_copy
    w=new_world("emberlight_demo_v1")
    w.state.update(clock=1200,location="forest_edge",site="ferry")
    w._give("sunsteel_ingot","cart")
    w.learn("caught","player","旧版当面截车")
    player="我不指控赶车的人。我拿抄录纸拓下货签，问他是谁付的车钱，愿不愿同我去给米拉说清楚。"
    plan=object_record(w.dm_view(),player)
    assert [p["action"] for _,p in plan["steps"]]==["transcribe","ask"]
    for words,step in plan["steps"]:
        outcome=w.apply(step,words)
    record=w.state["items"]["copy_paper"]
    assert record["copied_from"]=="steel_marks" and record["method"]=="rub"
    assert record["copied_where"]=="黑松林 · 渡口"
    assert "伙计没把名字" in "".join(outcome["beats"])
    assert "得留车边" in "".join(outcome["beats"])
    assert not w.knows("player","payment") and not w.knows("player","confession")
    assert not w.state.get("escorts")
    act(w,"move",destination="forge")
    words="我把货签拓片给米拉看。"
    assert w.apply(show_inscription_copy(w.dm_view(),words),words)["outcome"]=="success"
    assert w.knows("mira_blacksmith","copy:copy_paper") and not w.knows("mira_blacksmith","caught")
    assert w._holder("copy_paper")=="player" and not w.witness_notes()


def test_original_not_in_reach_in_the_same_region_or_during_a_quote():
    from intent import object_record, show_inscription_copy
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    q={"action":"transcribe","exhibit":"clinic_tag"}
    assert w.apply(q,"我只是问能不能抄下药签。")["outcome"]=="blocked"
    assert w._holder("blank")=="player"
    w._give("meds","tong")
    assert w.apply(q,"我照抄药签。")["outcome"]=="blocked"
    assert w._holder("blank")=="player"
    w._give("meds","shed")
    words="我拿出纸拓下药签。"
    result=w.apply(object_record(w.dm_view(),words),words)
    assert result["outcome"]=="blocked" and "墨写" in "".join(result["beats"])
    assert w._holder("blank")=="player"
    words="我把药签抄在纸上。"
    w.apply(object_record(w.dm_view(),words),words)
    words="把药签抄条给阿佟看。"
    assert w.apply(show_inscription_copy(w.dm_view(),words),words)["outcome"]=="success"
    assert w.knows("tong","copy:copy_blank") and not w.knows("tong","arrival:land/meds")
    assert not w.witness_notes()


def test_one_unknown_topic_does_not_consume_the_couriers_answer_to_the_other_question():
    w=new_world("tidepost")
    act(w,"move",destination="shed")
    words="阿佟，邮袋是谁的，药筐送给谁？"
    answer="".join(w.apply({"action":"ask","target":"tong"},words)["beats"])
    assert "青岬诊所" in answer and "封皮里头的人名" in answer
    assert not w.knows("player","exam")


@pytest.mark.parametrize(("story","copy_words","show_words","workplace","reader","dimension"),[
    ("emberlight_demo_v1","我拓下货签。","我请米拉核对货签拓片。","forge","mira_blacksmith","罗谢货栈"),
    ("tidepost","我抄下邮签。","我请小余核对邮签抄条。","office","yu","青岬招考处"),
])
def test_copy_only_yields_a_comparison_when_checked_against_an_actual_record(story,copy_words,show_words,workplace,reader,dimension):
    from agents.dm_agent import DMAgent
    w=new_world(story)
    item="paper" if workplace=="forge" else "blank"
    if workplace=="forge":
        w.state.update(location="forest_edge",site="ferry",clock=1190)
        w._give("sunsteel_ingot","cart")
    else:
        act(w,"move",destination="shed")
    p=DMAgent.explicit_intent(w.dm_view(),copy_words)
    assert w.apply(p,copy_words)["outcome"]=="success"
    p=DMAgent.explicit_intent(w.dm_view(),show_words)
    assert w.apply(p,show_words)["outcome"]=="blocked"
    act(w,"move",destination=workplace)
    assert w.apply(p,show_words)["outcome"]=="success"
    result="compared:copy_"+item+"/"+reader
    assert dimension in w.state["facts"][result]["text"]
    assert w.knows("player",result)
    assert not w.knows("player","payment")
    assert "arrival:land/mail" not in w.state["facts"]


@pytest.mark.parametrize("holding",[False,True])
def test_outbound_stamp_and_local_question_do_not_create_a_receiving_stamp(holding):
    from intent import request_at_counter
    w=new_world("tidepost")
    if holding:
        act(w,"move",destination="shed")
        act(w,"take",item="mail")
        act(w,"move",destination="office")
    text="小余，给邮袋盖上寄件戳。对岸收件戳该找谁盖？我会把袋子亲手交给乔姐。"
    plan=request_at_counter(w.dm_view(),text)
    assert [p["action"] for _,p in plan["steps"]]==["story_rule","ask"]
    first,second=[w.apply(p,words) for words,p in plan["steps"]]
    assert (first["outcome"]=="success")==holding
    assert "收件窗口" in "".join(second["beats"])
    assert w.knows("player","receiving_stamp")
    assert "issued:stamp_mail_outbound/mail" in w.state["facts"] or not holding
    assert "packet" not in w.state["items"] and "arrival:land/mail" not in w.state["facts"]
    assert w._holder("mail")==("player" if holding else "shed")


@pytest.mark.parametrize(("story", "place", "words", "paper"), [
    ("emberlight_demo_v1", "forest_edge", "我用空白抄录纸拓下罗谢货签，原签留给车夫。", "paper"),
    ("tidepost", "shed", "我抄下药签，原签留在原处。", "blank"),
])
def test_keeping_an_original_does_not_transfer_the_new_copy(story, place, words, paper):
    from intent import object_record

    w = new_world(story)
    if place == "forest_edge":
        w.state.update(location=place, site="ferry", clock=1190)
        w._give("sunsteel_ingot", "cart")
    else:
        act(w, "move", destination=place)
    plan = object_record(w.dm_view(), words)
    assert plan["action"] == "transcribe"
    outcome = w.apply(plan, words)
    assert "原件留在原处" in "".join(outcome["beats"])
    assert w._holder("copy_" + paper) == "player"


@pytest.mark.parametrize("repaired", [False, True])
def test_accepting_and_testing_the_wheel_never_dispatches_freight(repaired):
    from agents.dm_agent import DMAgent
    from intent import agreement_intent, ordered_stages

    w = new_world("tidepost")
    act(w, "move", destination="shed")
    if repaired:
        act(w, "story_rule", rule="repair")
    accord = {"action": "agreement", "agreement": "wheel_cargo/meds", "target": "tong"}
    w.apply({**accord, "mode": "offer"}, "药筐能托你走石堤吗？")
    words = "成交，药筐托你走石堤。我扶正车轮，把轮销打回去，试着推车看轮子还晃不晃。"
    accept, work = ordered_stages(words, w.dm_view())
    w.apply({**accord, "mode": "accept"}, accept)
    settlement = {**accord, "mode": "settle"}
    assert agreement_intent(settlement, w.dm_view(), work) is None
    assert w.negotiate(settlement, work)[1] == "blocked"
    repair = DMAgent.explicit_intent(w.dm_view(), work)
    assert repair["rule"] == "repair"
    assert w.apply(repair, work)["outcome"] == ("already" if repaired else "success")
    assert w.agreement_status("wheel_cargo/meds") == "accepted"
    assert w._holder("meds") == w._holder("mail") == "shed"
    assert not w.state.get("pending_arrivals")
    delivery = "我把冷藏药筐交给阿佟，请他现在出发。"
    assert w.apply(DMAgent.explicit_intent(w.dm_view(), delivery), delivery)["outcome"] == "success"
    assert w.agreement_status("wheel_cargo/meds") == "in_transit"


def test_looking_under_the_cart_and_asking_about_the_route_does_not_repair_it():
    from agents.dm_agent import DMAgent

    w = new_world("tidepost")
    act(w, "move", destination="shed")
    words = "我蹲下帮阿佟看车，问他：“要是把药筐送上船，你这车能送邮袋到青岬吗？还缺什么？”"
    plan = DMAgent.explicit_intent(w.dm_view(), words)
    (observation, look), (question, ask) = plan["steps"]
    assert look["rule"] == "repair_inspect"
    assert ask["action"] == "ask" and ask["target"] == "tong"
    assert "轮销露出半截" in "".join(w.apply(look, observation)["beats"])
    w.apply(ask, question)
    assert not w.flags.get("cart") and w._holder("meds") == w._holder("mail") == "shed"


def test_reading_two_labels_then_asking_about_transport_keeps_both_steps():
    from agents.dm_agent import DMAgent
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    words = "翻开两张货签看收件地。我问阿佟：“这车沿旧石堤能把哪一件按时送到？”"
    plan = DMAgent.explicit_intent(w.dm_view(),words)
    (first, read), (second, ask) = plan["steps"]
    labels = "".join(w.apply(read,first)["beats"])
    assert "青岬诊所" in labels and "青岬招考处" in labels
    assert "轮销" in "".join(w.apply(ask,second)["beats"])
    act(w,"story_rule",rule="repair")
    reply = "".join(w.apply(ask,second)["beats"])
    assert "石脊" in reply and "轮销" not in reply


@pytest.mark.parametrize("words",[
    "去帆布棚找药筐，看货签上写着谁的名字、何时送到。",
    "去帆布棚找阿佟，亲眼看看药筐的收货地址。",
])
def test_arriving_to_read_the_named_cargo_does_not_inspect_its_neighbor(words):
    from agents.dm_agent import DMAgent
    w = new_world("tidepost")
    plan = DMAgent.explicit_intent(w.dm_view(),words)
    assert plan == {"action":"read_exhibit","exhibit":"clinic_tag","destination":"shed"}
    assert "青岬诊所" in "".join(w.apply(plan,words)["beats"])
    assert w.location == "shed" and w.knows("player","clinic")
    assert not w.knows("player","mail_address") and not w.knows("player","exam")
    assert w._holder("meds") == w._holder("mail") == "shed"
    w = new_world("tidepost")
    w._give("meds","tong")
    assert w.apply(plan,words)["outcome"] == "blocked"
    assert not w.knows("player","clinic")


def test_counter_field_and_a_dispatch_report_are_kept_separate():
    from intent import request_at_counter
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    act(w,"story_rule",rule="land",item="meds")
    act(w,"take",item="mail")
    act(w,"move",destination="office")
    words = "让小余在寄件栏盖戳，告诉她药筐已交阿佟走旧石堤，邮袋由我送去东栈桥。"
    steps = request_at_counter(w.dm_view(),words)["steps"]
    assert [p["action"] for _,p in steps] == ["story_rule","relay_receipt"]
    for clause,part in steps:
        assert w.apply(part,clause)["outcome"] == "success"
    assert w.knows("yu","receipt:land/meds/meds") and not w.knows("yu","arrival:land/meds")
    assert w.knows("player","issued:stamp_mail_outbound/mail")
    assert w.location == "office" and w._holder("mail") == "player"


@pytest.mark.parametrize("words",[
    "请小余不要在寄件栏盖戳。", "请小余不盖寄件戳。", "请小余在寄件栏盖收件戳。",
])
def test_counter_refuses_a_different_or_negated_stamp(words):
    from intent import request_at_counter
    w = new_world("tidepost")
    w._give("mail","player")
    assert request_at_counter(w.dm_view(),words) is None
    result = w.apply({"action":"story_rule","rule":"stamp_mail_outbound","target":"yu"},words)
    assert result["outcome"] == "blocked"
    assert "issued:stamp_mail_outbound/mail" not in w.state["facts"]


def test_accept_then_lift_then_deliver_records_both_custody_changes():
    from agents.dm_agent import DMAgent
    from intent import ordered_stages
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    agreement = {"action":"agreement","agreement":"wheel_cargo/mail","target":"tong"}
    w.apply({**agreement,"mode":"offer"},"你愿意运邮袋吗？")
    declaration = "成交！我提起棚里的防潮邮袋，亲手递给阿佟。"
    accept, job = ordered_stages(declaration,w.dm_view())
    w.apply({**agreement,"mode":"accept"},accept)
    lift, dispatch = DMAgent.explicit_intent(w.dm_view(),job)["steps"]
    assert w.apply(lift[1],lift[0])["outcome"] == "success"
    assert w.apply(dispatch[1],dispatch[0])["outcome"] == "blocked"
    assert w._holder("mail") == "player"
    act(w,"story_rule",rule="repair")
    assert w.apply(dispatch[1],dispatch[0])["outcome"] == "success"
    assert [(t["from"],t["to"]) for t in w.state["items"]["mail"]["transfers"]] == [("shed","player"),("player","tong")]


def test_inspection_then_movement_uses_the_observed_location_first():
    from intent import ordered_stages, passenger_intent
    w = new_world("tidepost")
    assert ordered_stages("我看小余手上沾了什么，然后去帆布棚。",w.dm_view()) == ["我看小余手上沾了什么","去帆布棚。"]
    w.state.update(location="wall",clock=1006)
    trip, request = ordered_stages("我折返东栈桥，请乔姐准我跟船过岸，好亲自确认收件章。",w.dm_view())
    assert trip == "我折返东栈桥"
    act(w,"move",destination="pier")
    assert passenger_intent(w.dm_view(),request)["rule"] == "ask_deck"
