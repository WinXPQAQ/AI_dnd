from copy import deepcopy

from agents.dm_agent import DMAgent
from test_scenario_framework import act, new_world


def split_delivery():
    w = new_world("tidepost")
    act(w, "move", destination="shed")
    act(w, "story_rule", rule="repair")
    assert act(w, "story_rule", rule="land", item="mail")["outcome"] == "success"
    act(w, "take", item="meds")
    act(w, "move", destination="pier")
    act(w, "story_rule", rule="ship_meds")
    act(w, "story_rule", rule="board_deck")
    return w


def test_landing_player_can_check_only_the_cargo_handled_by_the_present_witness():
    w = split_delivery()
    original = "留在船上，帮乔姐稳住药筐，等到十七点随船过岸。"
    from agents.dm_agent import DMAgent
    wait = DMAgent.explicit_intent(w.dm_view(),original)
    assert wait["action"] == "wait" and wait["until_minute"] == 1020 and wait["required_site"] == "deck"
    ashore = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    ashore.state.pop("site")
    assert ashore.apply(wait,original)["outcome"] == "blocked" and ashore.clock == w.clock
    arrived = w.apply(wait,original)
    assert arrived["interrupted"] and not arrived["finished"]
    assert "甲板在脚下" in arrived["beats"][0] and "缆桩旁" not in arrived["beats"][0]
    before = w.player_view()
    assert before["minute"] == 1028 and before["location"]["id"] == "opposite"
    assert before["ending"] is None and "次日" not in "".join(arrived["beats"])
    assert w.state["items"]["meds"]["transfers"][-1]["at"] == 1028
    assert not w.knows("player","arrival:boat/meds")
    assert not w.knows("player","arrival:land/mail")
    w = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert w.player_view() == before

    # A forged model recommendation cannot disclose the register or move the reader.
    forged = {"action":"inspect_receipts","item":"meds","destination":"pier"}
    assert w.apply(forged,"我打算以后去看交班簿。")["outcome"] == "blocked"
    assert not w.knows("player","arrival:boat/meds") and w.location == "opposite"
    no = "我问乔姐，邮袋收到了没？"
    assert w.apply(forged,no)["outcome"] == "unconfirmed"
    assert not w.knows("player","arrival:land/mail")
    check = "我在窗口翻开交班簿，查看药筐的收件章。"
    assert w.apply(DMAgent.explicit_intent(w.dm_view(),check),check)["outcome"] == "success"
    assert w.knows("player","arrival:boat/meds") and not w.knows("player","arrival:land/mail")
    assert "交班簿" in w.state["facts"]["arrival:boat/meds"]["sources"]["player"]["source"]
    ask = "我问阿佟，他运的邮袋签收了吗？"
    assert w.apply(DMAgent.explicit_intent(w.dm_view(),ask),ask)["outcome"] == "success"
    assert "阿佟" in w.state["facts"]["arrival:land/mail"]["sources"]["player"]["source"]
    words = w.player_view()["appointment"]["action"]
    assert w.apply(DMAgent.explicit_intent(w.dm_view(),words),words)["finished"]
    assert w.clock == 1040 and "次日" in w.player_view()["ending"]["text"]
    assert type(w).from_dict(w.to_dict(),w.seed,w.pc).player_view() == w.player_view()


def test_previously_arrived_player_can_check_an_earlier_hand_delivery_but_not_send_late_mail():
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"take",item="mail")
    act(w,"move",destination="opposite")
    at = w.clock
    act(w,"story_rule",rule="hand_receipts")
    act(w,"wait",until_minute=1020)
    assert w.clock == 1028 and not w.flags.get("rode_boat")
    words = "我翻交班簿核对邮袋的签收记录。"
    result = w.apply(DMAgent.explicit_intent(w.dm_view(),words),words)
    assert result["outcome"] == "success" and f"{at//60:02d}:{at%60:02d}" in "".join(result["beats"])
    assert not w.state["ending"]
    w2 = new_world("tidepost")
    w2.state.update(location="opposite",clock=1018)
    w2._give("mail","player")
    act(w2,"wait",until_minute=1020)
    assert act(w2,"story_rule",rule="hand_receipts")["outcome"] == "blocked"
    assert w2._holder("mail") == "player"
    assert w2.apply(DMAgent.explicit_intent(w2.dm_view(),words),words)["outcome"] == "unconfirmed"
    for _ in range(6):
        if w2.state["ending"]:
            break
        act(w2,"inspect")
    assert w2.state["ending"] and w2.clock == 1040


def test_remote_freight_transfer_and_legacy_receipt_point_to_the_real_destination():
    w = split_delivery()
    act(w,"wait",until_minute=1020)
    old = w.to_dict()
    for key in ("arrival:land/mail","arrival:boat/meds"):
        item = w.state["arrival_receipts"][key]["item"]
        row = w.state["items"][item]["transfers"][-1]
        assert row["place"]=="opposite" and row["site"] is None
        assert not w.knows("player",key)
        old["items"][item]["transfers"][-1].update(place="pier",site="deck")
    restored = type(w).from_dict(old,w.seed,w.pc)
    assert restored.to_dict()==w.to_dict()
    assert old["items"]["meds"]["transfers"][-1]["place"]=="pier"


def test_old_finished_session_stays_finished_and_does_not_acquire_a_new_receipt():
    old = new_world("tidepost")
    del old.seed["scenario"]["follow_through"]
    old.state.update(location="pier",clock=1016)
    old._give("meds","player")
    act(old,"story_rule",rule="ship_meds")
    assert old.clock == 1020 and old.state["ending"]
    snapshot = deepcopy(old.to_dict())
    updated = new_world("tidepost")
    restored = type(old).from_dict(snapshot,updated.seed,old.pc)
    assert restored.to_dict() == snapshot
    assert not restored.dm_view()["receipt_desk"]
    assert "arrival:boat/meds" not in restored.state["facts"]


def test_natural_close_uses_the_second_story_appointment_on_the_receiving_bank():
    from agents.dm_agent import DMAgent
    w = split_delivery()
    words = "我把手边的交班簿合上。"
    assert DMAgent.explicit_intent(w.dm_view(),words) is None
    w.apply({"action":"wait","until_minute":1020},"等到开船。")
    close = DMAgent.explicit_intent(w.dm_view(),words)
    assert close == {"action":"attend","destination":"opposite"}
    assert w.apply(close,words)["finished"] and w.clock == 1040


def test_receiving_bank_clock_distinguishes_a_scheduled_departure_from_an_arrival():
    w = split_delivery()
    w.state.update(clock=1018, location="opposite")
    before = w.npc_view("qiao")
    assert before["current_time"] == 1018 and "16:58" in before["current_time_label"]
    assert before["current_location"] == "东栈桥" and "current_stage" not in before

    w.state["clock"] = 1020
    cutoff = w.npc_view("qiao")
    assert "17:00 已过" in cutoff["current_stage"] and "靠岸" not in cutoff["current_stage"]
    w.state["clock"] -= 2
    act(w, "wait", until_minute=1020)
    w.apply({"action": "inspect_receipts"}, "核对桌上的交班簿。")
    act(w, "talk", target="qiao")
    arrival = w.npc_view("qiao")
    assert arrival["current_time"] == 1032 and "17:12" in arrival["current_time_label"]
    assert arrival["current_location"] == "对岸收件处" and "已经在对岸收件处靠岸" in arrival["current_stage"]
    assert "靠岸" not in w.npc_view("yu")["current_stage"]


def test_waiting_for_the_clerk_to_close_finishes_without_deliveries():
    w = new_world("tidepost")
    w.state.update(location="opposite", clock=1018)
    words = "等值班员收簿结束今晚班次"
    assert DMAgent.explicit_intent(w.dm_view(), words) is None
    act(w, "wait", until_minute=1020)
    for hypothetical in ("我不等值班员收簿结束今晚班次。", "等值班员收簿结束今晚班次吗？"):
        assert DMAgent.explicit_intent(w.dm_view(), hypothetical) is None
    assert not w._appointment().get("reviewed")
    result = w.apply({"action": "inspect_receipts"}, "核对桌上的交班簿。")
    assert result["outcome"] == "unconfirmed"
    assert w._appointment()["reviewed"]
    close = DMAgent.explicit_intent(w.dm_view(), words)
    assert close == {"action": "attend", "destination": "opposite"}
    assert w.apply(close, words)["finished"] and w.player_view()["ending"]["title"] == "空舱过潮门"


def test_named_waypoint_does_not_bypass_a_closed_tidal_passage():
    from intent import via_route
    w = new_world("tidepost")
    w.state["clock"] = 1001
    words = "我取道旧石堤去对岸收件处。"
    steps = via_route(w.dm_view(),words)["steps"]
    for clause,action in steps:
        result = w.apply(action,clause)
    assert result["outcome"]=="blocked" and w.location=="wall"
    assert "第二级台阶" in "".join(result["beats"])
    assert via_route(w.dm_view(),"问阿佟能否取道旧石堤去对岸收件处？") is None
