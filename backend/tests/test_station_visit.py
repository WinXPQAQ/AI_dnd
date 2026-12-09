import json
from copy import deepcopy

import pytest

from game_engine import GameEngine
from test_engine_turns import ScriptedModel
from test_witness_dialogue import open_story


WORDS = "我告诉乔姐药筐已经托阿佟过堤。用钥匙打开方舱扣，把邮袋装进去扣稳。我能搭你的船亲自去递六封回执吗？"


@pytest.mark.parametrize("constraint",["ready","occupied","missing","no_key","away","absent"])
def test_report_load_then_ask_keeps_each_partial_outcome(tmp_path,constraint):
    game,model=open_story(tmp_path,"tidepost")
    w=game.world_state
    w.state.update(location="office" if constraint=="away" else "pier",clock=1000)
    if constraint!="missing":
        w._give("mail","player")
    if constraint=="occupied":
        w._give("meds","boat")
        w.flags["booked"]="meds"
    if constraint=="no_key":
        w._give("key","office")
    if constraint=="absent":
        w.state["relocations"]={"qiao":"office"}
    game._store(w,game.get_transcript_entries(),0)
    original=deepcopy(w.state["items"])
    text=game.process_turn(WORDS)["narration"]
    w=game.world_state
    rows=w.state["turn_log"]
    assert not model.plans and not w.state.get("site") and not w.flags.get("rode_boat")
    assert not w.knows("qiao","arrival:land/meds")
    if constraint in ("away","absent"):
        assert rows[0]["outcome"]=="blocked" and w.state["items"]==original
        assert not w.state["memories"]["qiao"]
    else:
        assert [row["intent"].get("rule") or row["intent"]["action"] for row in rows]==["relay_receipt","ship_mail","ask_deck"]
        assert rows[0]["outcome"]==rows[-1]["outcome"]=="success"
        assert rows[0]["intent"]["fact"]=="receipt:land/meds/meds"
        assert "说" in text and ("踏板" in text or "甲板" in text)
        if constraint=="ready":
            assert w._holder("mail")=="boat" and w.clock==1007
            assert rows[1]["outcome"]=="success" and w.state["items"]["mail"]["transfers"][-1]["at"]==1002
        else:
            assert rows[1]["outcome"]=="blocked" and w.state["items"]==original


def test_an_independent_manifest_names_its_operator_cargo_hold_and_loading_rule(tmp_path):
    seed={
        "world_meta":{"campaign_id":"estuary_books","title":"书坊渡","opening":{"scene_text":"木格盖着帆布。"}},
        "scenario":{"start":990,"deadline":1100,"phases":[{"at":990,"name":"开渡"}],
                    "location":"jetty","appointment":{},"events":[]},
        "locations":{"jetty":{"name":"书坊渡口","connections":[]}},
        "npcs":{"keeper":{"name":"闻笙","location":"jetty"},"runner":{"name":"孟川","location":"jetty"}},
        "special_items":{"folio":{"name":"蓝皮账册","aliases":["账册"],"holder":"player","portable":True},
                         "linen":{"name":"帆布","holder":"runner"}},
        "cargo_holds":{"hold_b":{"name":"木格","terms":["木格"]}},
        "passenger_service":{"origin":"jetty","operator":"keeper","ask":"consult_ferry","board":"embark","leave":"step_off"},
        "rules":{
            "linen_run":{"intent":"托孟川带帆布","speaker":"runner","accept_items":["linen"],
                         "report_items":{"linen":["帆布"]},"report_verbs":["运走"]},
            "stow_folio":{"intent":"把账册装入木格","station_operator":"keeper","minutes":2,
                          "delivery_verbs":["送进木格"],"transfer":{"folio":"hold_b"},
                          "requires":[{"if":{"with":"keeper"},"otherwise":"渡工不在。"},
                                      {"if":{"holder":["folio","player"]},"otherwise":"手上没有账册。"}],
                          "text":"闻笙把蓝皮账册压在木格底。"},
            "consult_ferry":{"intent":"问能否乘渡艇","speaker":"keeper","minutes":1,
                             "requires":[{"if":{"with":"keeper"},"otherwise":"渡工不在。"}],
                             "text":"我给你留船头的位置。","repeatable":True}
        }
    }
    (tmp_path/"story_seed.json").write_text(json.dumps(seed,ensure_ascii=False))
    (tmp_path/"pc_passenger.json").write_text(json.dumps({"name":"记账人"},ensure_ascii=False))
    model=ScriptedModel()
    game=GameEngine(str(tmp_path),llm=model)
    text="我转告闻笙帆布已交给孟川运走。掀开木格，把账册放进去。我可以搭你的船吗？"
    reply=game.process_turn(text)["narration"]
    w=game.world_state
    assert w._holder("folio")=="hold_b" and not w.state.get("site")
    assert "木格底" in reply and "留船头" in reply and model.plans==0
    assert [r["intent"].get("rule") or r["intent"]["target"] for r in w.state["turn_log"]]==["keeper","stow_folio","consult_ferry"]
