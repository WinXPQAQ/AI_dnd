"""对同一历史回合做模型 A/B 重放，在 stdout 输出 JSON。first_text_ms 沿用模型 trace 的定义。"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from http.client import HTTPException
from http.cookiejar import CookieJar
from pathlib import Path
from statistics import median
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ComparisonError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def api_requester(base, token):
    target = urlsplit(base)
    if (target.scheme not in {"http", "https"} or not target.hostname or target.username is not None
            or target.query or target.fragment):
        raise ComparisonError("请指定可信的 AIDND HTTP(S) 地址。")
    browser = build_opener(ProxyHandler({}), HTTPCookieProcessor(CookieJar()), NoRedirect())

    def request(path, data=None, *, debug=False):
        message = Request(base.rstrip("/") + path, data=None if data is None else json.dumps(data).encode())
        if data is not None:
            message.add_header("Content-Type", "application/json")
        if debug:
            message.add_unredirected_header("X-Debug-Token", token)
        try:
            with browser.open(message, timeout=180) as response:
                result = json.load(response)
        except HTTPError as exc:
            exc.close()
            messages = {
                400: "请核对存档 ID、回合前置快照和预设。",
                401: "请检查调试凭证。",
                404: "请检查后端是否启用了调试接口。",
                409: "请重新选定存档后重试。",
            }
            error = messages.get(exc.code, "请检查联调服务。")
            raise ComparisonError(f"{path} 返回 HTTP {exc.code}。{error}") from None
        except (OSError, HTTPException):
            raise ComparisonError(f"{path} 连接中断或超时。") from None
        except ValueError:
            raise ComparisonError(f"{path} 没有返回有效 JSON。") from None
        if not isinstance(result, dict):
            raise ComparisonError(f"{path} 没有返回预期的 JSON 对象。")
        return result

    return request


def role_calls(trace, role):
    if role == "npc":
        calls = trace["npcs"]
    elif role == "dm" and trace["dm"].get("intent_source") == "rule":
        calls = []
    else:
        calls = [trace[role]]
    return [
        {"model": call["model"], "actor_id": call.get("npc_id"), "latency_ms": call.get("latency_ms"),
         "first_text_ms": call.get("first_text_ms"), "guardrail": call.get("guardrail", {}).get("status"),
         "intent_source": call.get("intent_source"),
         "render_status": ("generated" if call.get("output_text") else "fallback") if role == "narrator" else None}
        for call in calls if call.get("model")
    ]


def compare(request, args):
    archive = args.archive.strip()
    if not archive:
        raise ComparisonError("请指定一个已有存档 ID。")
    settings = request("/api/dev/models", debug=True)
    models = {preset["preset_id"]: preset["model"] for preset in settings["presets"]}
    variants = (("A", args.preset_a), ("B", args.preset_b))
    if any(preset not in models for _, preset in variants):
        raise ComparisonError("请选择 GET /api/dev/models 中列出的服务端预设 ID。")

    opened = request("/api/session/start", {"dialogue_id": archive})
    saved = request("/api/session")
    if opened["session_id"] != archive or saved["session_id"] != archive or saved["turn_counter"] < args.turn:
        raise ComparisonError("指定存档中没有该历史回合。")
    mode = args.narrator_mode
    if mode is None and args.role == "narrator":
        mode = "llm"
    results = []
    try:
        for index in range(args.repeat):
            order = variants if index % 2 == 0 else reversed(variants)
            for variant, preset in order:
                overrides = {"roles": {args.role: {"preset_id": preset}}}
                if mode is not None:
                    overrides["narrator_mode"] = mode
                payload = {"session_id": archive, "turn": args.turn, "override_config": overrides}
                started = time.monotonic()
                replay = request("/api/turn/replay", payload, debug=True)
                wall_ms = round((time.monotonic() - started) * 1000)
                if replay.get("dry_run") is not True or replay.get("turn") != args.turn:
                    raise ComparisonError("服务没有确认该回合以干跑方式执行。")
                calls = role_calls(replay["trace"], args.role)
                status = "called" if calls else "not_called"
                if any(call["model"] != models[preset] for call in calls):
                    status = "model_mismatch"
                results.append({"sample": index + 1, "variant": variant, "preset_id": preset,
                                "wall_ms": wall_ms, "role_status": status, "model_calls": calls,
                                "entries": [{"kind": row["kind"], "speaker": row.get("speaker"), "text": row["text"]}
                                            for row in replay["entries"] if row["kind"] in {"dm", "npc"}]})
    finally:
        if request("/api/session") != saved or request("/api/dev/models", debug=True) != settings:
            raise ComparisonError("评测期间存档或模型配置发生变化，请在独立存档中重试。")
    return {
        "session_id": archive, "turn": args.turn, "role": args.role,
        "narrator_mode": mode or settings["narrator_mode"],
        "archive_unchanged": True, "model_settings_unchanged": True,
        "median_wall_ms": {name: median(row["wall_ms"] for row in results if row["variant"] == name)
                           for name, _ in variants},
        "samples": results,
    }


def positive(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("请使用正整数。")
    return number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:5087", help="可信的 AIDND 服务地址")
    parser.add_argument("--archive", required=True, help="已有、包含已提交回合的存档 ID")
    parser.add_argument("--turn", type=positive, required=True, help="待重放的历史回合")
    parser.add_argument("--preset-a", required=True, help="A 组服务端预设 ID")
    parser.add_argument("--preset-b", required=True, help="B 组服务端预设 ID")
    parser.add_argument("--role", choices=("npc", "dm", "narrator"), default="npc", help="唯一替换预设的角色")
    parser.add_argument("--repeat", type=positive, default=1, help="每组重放次数，按 AB、BA 交替")
    parser.add_argument("--narrator-mode", choices=("template", "llm"),
                        help="两组共用的旁白模式，比较旁白时默认使用 llm")
    parser.add_argument("--token-file", type=Path, help="调试凭证文件，省略时读取 AIDND_DEBUG_TOKEN")
    args = parser.parse_args()
    try:
        try:
            token = args.token_file.read_text(encoding="utf-8") if args.token_file else os.getenv("AIDND_DEBUG_TOKEN", "")
        except (OSError, UnicodeError):
            raise ComparisonError("无法读取指定的调试凭证文件。") from None
        token = token.strip()
        if not token or not token.isascii() or any(ord(ch) < 33 or ord(ch) > 126 for ch in token):
            raise ComparisonError("请通过文件或 AIDND_DEBUG_TOKEN 提供有效调试凭证。")
        result = compare(api_requester(args.base, token), args)
    except ComparisonError as exc:
        print(exc, file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError):
        print("无法读取联调服务的配置、存档或重放回执。", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if all(sample["role_status"] == "called" for sample in result["samples"]) else 2


if __name__ == "__main__":
    sys.exit(main())
