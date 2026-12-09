"""Exercise the independent story through its normal player API."""
import argparse
from pathlib import Path

from playtest import Run


def carry(run, item):
    run.play("我到帆布棚，拿起" + item + "，带在自己手上。")
    assert any(i["name"] == item for i in run.view["inventory"]), run.view["inventory"]


def load_boat(run, item):
    run.play("我去东栈桥，亲手把" + item + "装上末班船，请乔姐系好唯一的舱扣。")


def finish(run):
    for _ in range(3):
        if run.view["finished"]:
            break
        run.play(run.view["appointment"]["action"])
    assert run.view["finished"]
    saved = run.request("/api/session/start",{"dialogue_id":run.archive})
    assert saved["world_view"] == run.view and saved["turn_counter"] == run.turn
    run.record({"type":"restored","session":saved})


def play(route,run):
    if route in ("分送","药走石堤"):
        run.play("去帆布棚，帮阿佟修推车，扶稳车架，和他一起把轮销打回去。")
        run.play("问阿佟，哪条路能让手推车过堤？")
        assert any(f["id"] == "path" for f in run.view["clues"])
        cargo,by_boat=("药筐","防潮邮袋") if route=="药走石堤" else ("邮袋","冷藏药筐")
        run.play("请阿佟现在用旧推车运"+cargo+"，贴旧堤外墙的石脊走。")
        assert all(n["id"]!="tong" for n in run.view["npcs"]), "推车人没有随自己经手的货离场"
        carry(run,by_boat)
        load_boat(run,by_boat)
    elif route == "保药":
        carry(run,"冷藏药筐")
        load_boat(run,"冷藏药筐")
    elif route == "封套":
        carry(run,"防潮邮袋")
        run.play("我回潮尺邮所，把邮袋放在小余面前，和他一起把六张回执重新包进蜡布薄信套。")
        assert any(i["id"] == "packet" for i in run.view["inventory"])
        run.play("我去东栈桥，把薄信套递给乔姐，让她放在船衣里带到对岸。")
        carry(run,"冷藏药筐")
        load_boat(run,"冷藏药筐")
    else:
        carry(run,"防潮邮袋")
        load_boat(run,"防潮邮袋")
    finish(run)
    ending = run.view["ending"]
    expect = {"保药":("冰还没化完","失效"),"寄信":("六枚今夜的戳","没等着药"),
              "封套":("冰还没化完","船衣"),"分送":("冰还没化完","邮袋走的是堤"),"药走石堤":("六枚今夜的戳","药筐走的是堤")}
    title,detail = expect[route]
    assert ending["title"] == title and detail in ending["text"],ending


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route",choices=("保药","寄信","封套","分送","药走石堤"))
    parser.add_argument("--base",required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    with args.output.open("x",encoding="utf-8") as log:
        play(args.route,Run(args.base,log,"邮路 "+args.route))
