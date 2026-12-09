import pytest

from intent import carrying_trip, clock_wait
from test_engine_turns import adventure
from test_scenario_framework import act, new_world


@pytest.mark.parametrize("words",[
    "在村庄广场等到次日下午四点，去看纸狼的孩子们彩排。",
    "等到明天 16:00。",
])
def test_next_day_wait_resumes_the_same_instant_after_an_interruption(adventure,words):
    game,model = adventure
    world = game.world_state
    world.state.update(clock=1259,location="village_square")
    game._store(world,game.get_transcript_entries(),0)
    model.proposal={"action":"wait","until":"rehearsal"}
    first = game.process_turn(words)
    world=game.world_state
    assert 1259<world.clock<=2400
    if world.clock<2400:
        assert world.flags.get("wait_window")==2400
        if "去看" in words:
            assert "没开始" in first["narration"]
        game.process_turn("等到明天 16:00。" if world.clock<1440 else "等到今天 16:00。")
    assert game.world_state.clock==2400
    now = game.process_turn("等到今天 16:00。")
    assert "这个时刻已经到了" in now["narration"] and game.world_state.clock==2400


def test_time_and_place_are_evaluated_on_the_current_day():
    w=new_world("tidepost")
    assert clock_wait(w.dm_view(),"在潮尺邮所等到今天 16:30。")["until_minute"]==990
    assert clock_wait(w.dm_view(),"在旧石堤等到今天 16:30。") is None
    act(w,"move",destination="shed")
    for key,label in [("meds","冷藏药筐"),("mail","防潮邮袋")]:
        copy=type(w).from_dict(w.to_dict(),w.seed,w.pc)
        words="我提起"+label+"，准备带到东栈桥上船。"
        p=carrying_trip(copy.dm_view(),words)
        assert p=={"action":"take","item":key}
        copy.apply(p,words)
        assert copy.location=="shed" and copy._holder(key)=="player"


def test_relative_wait_uses_elapsed_minutes_in_both_adventures(adventure):
    game,_ = adventure
    world = game.world_state
    world.state.update(clock=1259,location="village_square")
    words = "在广场等候十八小时。"
    assert clock_wait(world.dm_view(),words)["until_minute"]==2339
    post = new_world("tidepost")
    clock = post.clock
    for words,elapsed in [("我休息一小时半。",90),("等两分钟。",2),("等候1小时15分钟",75)]:
        assert clock_wait(post.dm_view(),words)["until_minute"]==clock+elapsed
    assert clock_wait(post.dm_view(),"我问能不能等两分钟？") is None
    assert post.apply(clock_wait(post.dm_view(),"等零分钟。"),"等零分钟。")["outcome"]=="blocked"
    assert post.clock==clock


def test_bare_spoken_hour_waits_until_the_next_occurrence(adventure):
    game,_ = adventure
    w = game.world_state
    w.state.update(clock=2490,location="village_square")
    text = "我等到六点，帮奶奶留在最后一排看小栀纸狼眼睛闪起来。"
    wait,follow = clock_wait(w.dm_view(),text)["steps"]
    assert wait[1]["until_minute"]==2520 and follow[0].startswith("帮奶奶")
    game._store(w,game.get_transcript_entries(),0)
    result = game.process_turn(text)
    assert game.world_state.clock==2520 and "在她身边坐下" in result["narration"]
    assert not result["world_view"]["finished"] and "赶不上" not in result["narration"]
    assert clock_wait(w.dm_view(),"等到今天上午六点。")["until_minute"]==1800
    assert clock_wait(w.dm_view(),"等到06:00。")["until_minute"]==1800
    post = new_world("tidepost")
    assert clock_wait(post.dm_view(),"等到五点。")["until_minute"]==1020


def test_waiting_in_the_square_does_not_place_remote_transfers_at_the_square(adventure):
    import emberlight as e
    game,_ = adventure
    w = game.world_state
    w._advance(e.GONE,allow_interrupt=False)
    stock = w.state["items"][e.STEEL]
    assert [(r["place"],r["site"]) for r in stock["transfers"]]==[(e.CELLAR,None),(e.FOREST,"ferry")]
    assert w.location==e.SQUARE and w._holder(e.STEEL)=="outside"


def test_shore_assistance_happens_at_departure_and_keeps_the_player_ashore():
    w=new_world("tidepost")
    w.state.update(clock=1017,location="pier")
    w._give("meds","boat")
    words="我帮乔姐解开缆绳，留在岸上目送她出发，同时留心对岸是否有阿佟的消息。"
    plan=clock_wait(w.dm_view(),words)
    assert plan["until_minute"]==1020 and plan["shore_help"]=="qiao"
    aboard=type(w).from_dict(w.to_dict(),w.seed,w.pc)
    aboard.state["site"]="deck"
    assert aboard.apply(plan,words)["outcome"]=="blocked" and "departure_help" not in aboard.state
    result=w.apply(plan,words)
    assert result["finished"] and w.location=="pier" and not w.flags.get("rode_boat")
    assert w.state["departure_help"]["qiao"]=={"at":1020,"place":"pier"}
    assert any("抛还" in m["text"] for m in w.state["memories"]["qiao"])
    assert not w.knows("player","arrival:land/mail")
