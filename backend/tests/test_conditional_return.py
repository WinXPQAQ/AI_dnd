from copy import deepcopy

import pytest

from test_exhibit_review import place_steel
from test_witness_dialogue import open_story


WORDS = "带着三道錾纹的金属赶到米拉铁匠铺，请她当面辨认；确认无误就交还给她。"
STEEL = "sunsteel_ingot"
MIRA = "mira_blacksmith"
CONFIRMATION = "confirmed:steel_marks/"+MIRA


def test_the_owner_reexamines_the_original_then_accepts_it_once(tmp_path):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    place_steel(game,"forest_edge",1187)
    reply=game.process_turn(WORDS)
    w=game.world_state
    assert model.plans==0 and "我打的" in reply["narration"] and "炉钳" in reply["narration"]
    last=w.state["items"][STEEL]["transfers"][-1]
    assert (last["from"],last["to"],last["place"])==("player",MIRA,"forge")
    assert last["at"]==w.flags["steel_returned_at"]==w.state["attestations"]["steel_marks"][MIRA]["at"]==1206
    assert w.knows(MIRA,CONFIRMATION) and w.knows("player",CONFIRMATION)
    assert not w.knows("merchant_harlan",CONFIRMATION) and w.flags["wick"]=="none"
    item=deepcopy(w.state["items"][STEEL])
    game.process_turn(WORDS)
    assert game.world_state.state["items"][STEEL]==item and game.world_state.flags["steel_returned_at"]==1206


@pytest.mark.parametrize("constraint",["lost","not_arrived","absent","ambiguous","other_recipient","show_only"])
def test_an_earlier_identification_cannot_trigger_an_unauthorized_return(tmp_path,constraint):
    game,model=open_story(tmp_path,"emberlight_demo_v1")
    # The player and the expert knew its identity before the attempted transaction.
    place_steel(game,"forge",1120)
    game.process_turn("请米拉验一下这块钢。")
    w=game.world_state
    assert w.knows("player",CONFIRMATION)
    words=WORDS
    if constraint=="lost":
        w._give(STEEL,"cart")
        w.state["location"]="forest_edge"
    if constraint=="not_arrived":
        w.state.update(location="village_square",clock=1138)
    if constraint=="absent":
        w.state.update(location="forest_edge",clock=1187)
        words="请米拉当面辨认这块钢，确认无误就交还给她。"
    if constraint=="ambiguous":
        words="请米拉和奈娅当面辨认这块钢，确认无误就交还给她。"
    if constraint=="other_recipient":
        words="请米拉当面辨认这块钢，确认无误就交还给罗恩。"
    if constraint=="show_only":
        w.state.update(location="forest_edge",clock=1187)
        words="带着三道錾纹的金属赶到米拉铁匠铺，请她当面辨认；我只展示，不松手。"
    before=deepcopy(w.state["items"][STEEL])
    game._store(w,game.get_transcript_entries(),1)
    result=game.process_turn(words)
    w=game.world_state
    assert model.plans==0 and w.state["items"][STEEL]==before
    assert "steel_returned_at" not in w.flags and w.flags["wick"]=="none"
    if constraint=="not_arrived":
        assert w.location!="forge" and w.state["turn_log"][-1]["interrupted"]
    if constraint=="lost":
        assert w.location=="forest_edge" and "手里没有" in result["narration"]
    if constraint=="show_only":
        assert w.location=="forge" and w.state["turn_log"][-1]["intent"]["inspection"]=="show"
    if constraint in ("ambiguous","other_recipient"):
        assert "请谁" in result["narration"]


@pytest.mark.parametrize("expert",[True,False])
def test_a_seal_reader_only_accepts_the_original_if_qualified_to_authenticate_it(tmp_path,expert):
    game,model=open_story(tmp_path,"tidepost")
    seed=game.seed
    seed["locations"]["office"]["name"]="闻笙印坊"
    seed["npcs"]["yu"].update(name="闻笙",aliases=[])
    reviewer={"yes":"闻笙确认手里的陶俑为窑藏原件。","confirmation":"是窑藏原件。"} if expert else {"yes":"我能认出底足的青釉。"}
    seed["exhibits"]={"glaze":{"item":"meds","mentions":["陶俑"],"label":"陶俑底釉","finding":"底足是青釉。",
                        "visible":[{"holder":["meds","player"]}],"witnesses":{"yu":reviewer}}}
    w=game.world_state
    w.state.update(location="shed")
    w.state["items"]["meds"].update(name="青釉陶俑",aliases=["陶俑"])
    w._give("meds","player")
    game._store(w,game.get_transcript_entries(),0)
    words="捧着青釉陶俑前往闻笙印坊，请她亲自鉴定；如果确认是原件，再归还给她。"
    result=game.process_turn(words)
    w=game.world_state
    assert model.plans==0 and w.location=="office" and w.knows("yu","seen:glaze")
    if expert:
        assert w._holder("meds")=="yu" and w.knows("player","confirmed:glaze/yu")
        assert w.state["items"]["meds"]["transfers"][-1]["at"]==w.state["attestations"]["glaze"]["yu"]["at"]
    else:
        assert w._holder("meds")=="player" and not w.knows("player","confirmed:glaze/yu")
        assert "青釉" in result["narration"] and "还在你手里" in result["narration"]
