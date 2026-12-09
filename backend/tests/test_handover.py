from copy import deepcopy

import pytest

from agents.dm_agent import DMAgent
from intent import addressed_handover
from test_scenario_framework import act, new_world


CONSIGN = "我答应换车，把冷藏药筐放上推车，正式交给阿佟由石堤送药。"


def test_recipient_remembers_receiving_before_departing():
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    before = w.clock
    proposal = DMAgent.explicit_intent(w.dm_view(),CONSIGN)
    assert proposal == {"action":"story_rule","rule":"land","item":"meds","target":"tong"}
    assert w.apply(proposal,CONSIGN)["outcome"] == "success"
    assert w._holder("mail") == "shed" and w.positions()["tong"] == "in_transit"
    key = "receipt:land/meds/meds"
    fact = w.state["facts"][key]
    assert set(fact["sources"]) == {"player","tong"}
    assert fact["handover"] == {"previous_holder":"shed","recipient":"tong","place":"shed","at":before}
    assert w.state["memories"]["tong"][-1]["at"] == before
    assert "药筐捆紧" in w.state["memories"]["tong"][-1]["text"]
    assert not w.knows("player","arrival:land/meds")
    restored = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    assert restored.state["facts"][key] == fact


def test_delivery_address_does_not_move_the_sender():
    w = new_world("tidepost")
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    words = "我把防潮邮袋交给阿佟，让他把邮袋送到对岸收件处。"
    plan = addressed_handover(w.dm_view(),words)
    assert plan["item"]=="mail" and "destination" not in plan
    w.apply(plan,words)
    assert w.location == "shed" and w._holder("mail") == "tong"


@pytest.mark.parametrize("words",[
    "我刚才告诉小余，我把冷藏药筐交给阿佟走石堤。",
    "如果把冷藏药筐交给阿佟走石堤，会发生什么？",
    "我可以把冷藏药筐交给阿佟走石堤吗？",
    "我不把冷藏药筐交给阿佟走石堤。",
    "请小余把冷藏药筐交给阿佟走石堤。",
])
def test_reporting_and_asking_are_not_player_handoffs(words):
    w = new_world("tidepost")
    assert addressed_handover(w.dm_view(),words) is None
    act(w,"move",destination="shed")
    act(w,"story_rule",rule="repair")
    # Recheck at the ledger even if a model proposes a physical action.
    assert w.apply({"action":"story_rule","rule":"land","item":"meds"},words)["outcome"]=="blocked"
    assert w._holder("meds") == "shed" and "meds" not in w.state.get("receipts",{})


def test_new_story_handover_preserves_origin_and_only_present_witnesses():
    w = new_world("tidepost")
    seed = deepcopy(w.seed)
    seed["npcs"]["yu"]["name"] = "闻笙"
    seed["special_items"]["blank"]["name"] = "旧车票"
    seed["rules"]["return_ticket"] = {
        "minutes":1,"text":"闻笙接过车票。","already":"闻笙已将车票放好。",
        "handover":{"item":"blank","to":"yu"},"transfer":{"blank":"yu"},
        "witnesses":["yu","qiao"],"receipt":"旧车票交到了闻笙手里。"}
    w = type(w).new(seed,w.pc)
    words = "我把旧车票给闻笙。"
    plan = addressed_handover(w.dm_view(),words)
    assert plan == {"action":"story_rule","rule":"return_ticket"}
    absent = type(w).from_dict(w.to_dict(),w.seed,w.pc)
    act(absent,"move",destination="shed")
    assert absent.apply(plan,words)["outcome"] == "blocked" and absent._holder("blank")=="player"
    w._give("blank","tong")
    assert w.apply(plan,words)["outcome"] == "blocked" and w._holder("blank")=="tong"
    w._give("blank","player")
    assert w.apply(plan,words)["outcome"] == "success" and w._holder("blank")=="yu"
    assert w.knows("yu","receipt:return_ticket/blank") and not w.knows("qiao","receipt:return_ticket/blank")
