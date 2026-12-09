import json
from pathlib import Path

from agents.dm_agent import DMAgent
from world_state import WorldState


STORY = Path(__file__).resolve().parents[1] / "data/stories/emberlight_demo_v1"
REQUEST = "让他们戴上纸狼头，排一次专给奶奶看的谢幕。"
RULE = {"action":"story_rule","rule":"rehearse_the_bow","target":"kids_troupe"}


def new_world():
    seed = json.loads((STORY / "story_seed.json").read_text())
    pc = json.loads(next(STORY.glob("pc_*.json")).read_text())
    return WorldState.new(seed,pc)


def test_rehearsal_depends_on_the_actors_and_the_actual_prop():
    w = new_world()
    plan = DMAgent.explicit_intent(w.dm_view(),REQUEST)
    assert plan == RULE
    assert w.apply(plan,REQUEST)["outcome"] == "blocked"
    assert not w.knows("grandmother","wolf_bow_seen")
    w.apply({"action":"story_rule","destination":"forge","rule":"work_stage_light"},"和米拉一起做一盏薄铜戏灯。")
    w.apply({"action":"story_rule","destination":"village_square","rule":"hand_stage_light"},"我把薄铜戏灯交给小栀。")
    assert not w.knows("grandmother","wolf_bow_seen")
    assert not any("没戴狼头我也认得" in line for line in w.epilogues())
    result = w.apply(plan,REQUEST)
    assert result["outcome"] == "success" and "这一下才是给我鞠躬" in "".join(result["beats"])
    assert w._holder("stage_light") == "kids_troupe"
    restored = WorldState.from_dict(w.to_dict(),w.seed,w.pc)
    fact = restored.state["facts"]["wolf_bow_seen"]
    assert set(fact["sources"]) == {"player","grandmother","kids_troupe"}
    assert "当面" in fact["sources"]["player"]["source"] and restored.state["relationships"]["grandmother"]["helped"]
    for who in ("kids_troupe","grandmother"):
        assert any("给我鞠躬" in m["text"] for m in restored.state["memories"][who])
    assert any("没戴狼头我也认得" in line for line in restored.epilogues())


def test_rehearsal_cannot_assign_a_distant_or_unrequested_witness():
    w = new_world()
    w.state["items"]["stage_light"] = {"name":"薄铜戏灯","holder":"kids_troupe"}
    w.seed["npcs"]["grandmother"]["schedule"] = [{"at":"forge"}]
    assert "奶奶还没来" in "".join(w.apply(RULE,REQUEST)["beats"])
    assert not w.knows("player","wolf_bow_seen") and not w.state["memories"]["grandmother"]
    w.seed["npcs"]["grandmother"]["schedule"] = [{"at":"village_square"}]
    for text in ("我把薄铜戏灯交给小栀。","让米拉戴上纸狼头，排一次专给奶奶看的谢幕。",
                 "让他们明天戴上纸狼头，排一次专给奶奶看的谢幕。","请小栀告诉奶奶，我会演谢幕。"):
        assert DMAgent.explicit_intent(w.dm_view(),text) != RULE
        assert w.apply(RULE,text)["outcome"] == "blocked"
    assert not w.knows("grandmother","wolf_bow_seen")


def test_reflector_trial_and_rehearsal_are_separate_observations():
    w = new_world()
    loan = "我蹲下来把铜徽借给演狼的孩子，问他要不要现在试试，让我和奶奶看看最后一排能不能看见。"
    from intent import loan_with_trial
    part, plan = loan_with_trial(w.dm_view(),loan)["steps"][0]
    assert "闪了两下" in "".join(w.apply(plan,part)["beats"])
    assert not w.knows("grandmother","wolf_bow_seen") and w._holder("badge") == "kids_troupe"
    text = "请小栀给奶奶演一次谢幕。"
    assert "这个躬我收着了" in "".join(w.apply(DMAgent.explicit_intent(w.dm_view(),text),text)["beats"])
    assert w.knows("grandmother","wolf_bow_seen") and w._holder("badge") == "kids_troupe"
