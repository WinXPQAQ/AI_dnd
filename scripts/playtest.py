"""Replay the three acceptance routes over the live game's public HTTP/SSE API."""
from __future__ import annotations

import argparse
import json
import time
from http.cookiejar import CookieJar
from pathlib import Path
from urllib.request import build_opener, HTTPCookieProcessor, Request
from uuid import uuid4


class Run:
    def __init__(self, base: str, log, name: str):
        self.http = build_opener(HTTPCookieProcessor(CookieJar()))
        self.base = base.rstrip("/")
        self.log = log
        start = self.request("/api/session/start", {"session_name": name})
        self.archive = start["session_id"]
        self.view = start["world_view"]
        self.turn = start["turn_counter"]
        self.record({"type": "opening", **start})

    def request(self, path: str, body=None):
        req = Request(self.base + path, headers={"Content-Type": "application/json"})
        if body is not None:
            req.data = json.dumps(body, ensure_ascii=False).encode()
        with self.http.open(req, timeout=180) as response:
            return json.load(response)

    def record(self, row: dict):
        self.log.write(json.dumps(row, ensure_ascii=False) + "\n")
        self.log.flush()

    def play(self, text: str):
        if self.view["finished"]:
            raise RuntimeError("行动出现在结局之后")
        payload = {"player_text": text, "expected_turn": self.turn, "session_id": self.archive, "request_id": uuid4().hex}
        req = Request(self.base + "/api/turn/stream", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"})
        start = time.monotonic()
        first = None
        delta_count = 0
        complete = None
        print(f"  {self.turn + 1:02d} {text}", flush=True)
        with self.http.open(req, timeout=180) as response:
            for raw in response:
                if not raw.startswith(b"data:"):
                    continue
                event = json.loads(raw[5:])
                if event["type"] in ("npc_chunk", "narration_chunk"):
                    delta_count += 1
                if first is None and event["type"] in ("npc_chunk", "narration_chunk", "narration", "npc_line"):
                    first = round(time.monotonic() - start, 2)
                if event["type"] == "complete":
                    complete = event
                elif event["type"] == "error":
                    self.record({"type": "error", "action": text, "event": event})
                    raise RuntimeError(event["message"])
        if complete is None or complete["turn_counter"] != self.turn + 1:
            raise RuntimeError("回合没有提交")
        self.view = complete["world_view"]
        self.turn = complete["turn_counter"]
        seconds = round(time.monotonic() - start, 2)
        self.record({"type": "turn", "action": text, "seconds": seconds,
                     "first_text_seconds": first, "delta_count": delta_count, "result": complete})
        print(f"     {self.view['time']} · {self.view['location']['name']} · {delta_count} chunks / {seconds}s", flush=True)

    def until(self, condition, action: str, limit=10):
        for _ in range(limit):
            if condition(self.view):
                return
            self.play(action)
        if not condition(self.view):
            raise AssertionError("未能抵达目标阶段：" + action)

    def finish(self):
        self.until(lambda w: w["finished"], "我去广场参加今晚的点灯仪式。等钟声落了，就在场看看这盏灯究竟能不能点起来。")
        saved = self.request("/api/session/start", {"dialogue_id": self.archive})
        assert saved["world_view"] == self.view and saved["turn_counter"] == self.turn
        assert sum(row["kind"] == "player" for row in saved["entries"]) == self.turn
        self.record({"type": "restored", "session": saved})
        print("  终局", self.view["ending"]["title"], flush=True)


def route_a(run: Run):
    run.play("我去铁匠铺找米拉，看看那只锁头有没有撬过的印子。")
    run.play("我向米拉保证，只要她肯让我对账，账上的人名我一个也不会往外传。")
    run.play("我只抄下那一行预付款，原账随她收起来。")
    assert any(item["id"] == "ledger_copy" for item in run.view["inventory"]), "抄账未实际取得抄条"
    assert all(item["id"] != "ember_ritual_ledger" for item in run.view["inventory"]), "抄条变成了原账"
    run.play("我回到广场，坐下帮孩子们排戏。轮到纸狼上场时，我想看看它怎么走路。")
    run.until(lambda w: any(c["id"] == "witness" for c in w["clues"]),
              "我留在台下，帮他们把整场戏看完。", 4)
    run.play("我去礼拜堂地窖找找，孩子提起的蓝绳在那儿有没有留下痕迹。")
    run.play("我回礼拜堂找管钥匙的人，把蓝绳和那笔空着货名的付款摆给他看。我想听他亲口说，昨晚给谁开过门。")
    clues = {clue["id"] for clue in run.view["clues"]}
    assert {"witness", "payment", "tunnel", "confession"} <= clues, f"调查尚未取得证词：{clues}"
    run.finish()


def route_b(run: Run):
    run.play("我留在广场坐到台前，先看孩子们排戏。")
    run.until(lambda w: w["minute"] >= 19*60+25,
              "我帮他们托着纸狼的下巴，陪他们往下排。", 4)
    run.play("我把凳子空下，循着铁轮声追进黑松林，拿静默幻象在车前岔路摆出两盏巡夜人的灯，等车停了掀开货布。")
    if not any(item["id"] == "sunsteel_ingot" for item in run.view["inventory"]):
        run.play("我以幻术拦停货车，趁它停稳把箱中的日耀钢取回。")
    assert any(item["id"] == "sunsteel_ingot" for item in run.view["inventory"]), "截车取钢后手里没有日耀钢"
    run.play("我带找到的钢锭赶回米拉的铺子，交还给她，请她趁炉子热把灯芯锻出来。")
    run.finish()
    assert run.view["ending"]["title"] == "三道錾痕", "取回真钢没有反映在仪式上"


def route_c(run: Run):
    run.play("我去酒馆要一张铺盖，歇到天亮。")
    run.until(lambda w: w["phase"] == "次日白昼",
              "我听着外头的动静，继续在酒馆留到天亮。今晚让运货的人过去。")
    run.play("我去广场，把没能找回钢的事原原本本告诉村民。要是有人怪罪，我留下来听。")
    run.play("我去铁匠铺找米拉，请她绕一根铜芯，我用学院的光亮术替它续光，今晚先用代灯。")
    run.finish()
    assert "铜" in run.view["ending"]["text"], "替代灯芯没有反映在仪式上"


def reunion(run: Run, past: str):
    if past != "陌生":
        run.play("我去铁匠铺，向米拉许诺：账里的款项和名字都只在咱俩之间。")
        run.play("我抄下那笔预付款，原件请米拉收好。")
        if past == "失约":
            run.play("我走到广场，把抄条举起来，当着村民念出那笔预付款的商号和金额。")
    run.play("我去黑松林边的路口。")
    run.until(lambda w: w["phase"] == "午夜" and any(n["id"] == "mira_blacksmith" for n in w["npcs"]),
              "我留在林边，等到午夜。", 8)
    run.play("米拉，我能替你提一会儿灯吗？")
    holds_lamp = any(i["id"] in ("mira_lantern","spare_lantern") for i in run.view["inventory"])
    assert holds_lamp == (past == "守诺"), f"米拉交灯结果与前情不符：{past}"
    saved = run.request("/api/session/start", {"dialogue_id": run.archive})
    assert saved["world_view"] == run.view and not saved["opening"]
    scene = "\n".join(row["text"] for row in saved["entries"] if row["kind"] == "dm")
    expected = {"守诺": "第二盏灯", "陌生": "先问来人的姓名", "失约": "不肯把挂钥匙"}
    assert expected[past] in scene, f"没有出现预期的见面情形：{past}"
    run.record({"type": "restored", "session": saved})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("route", choices=("A", "B", "C", "守诺", "失约", "陌生"))
    parser.add_argument("--base", default="http://127.0.0.1:5087")
    parser.add_argument("--output", type=Path, required=True, help="每回合完整公开数据，写入新 JSONL")
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as log:
        run = Run(args.base, log, "试玩 " + args.route)
        routes = {"A": route_a, "B": route_b, "C": route_c}
        if args.route in routes:
            routes[args.route](run)
        else:
            reunion(run, args.route)


if __name__ == "__main__":
    main()
