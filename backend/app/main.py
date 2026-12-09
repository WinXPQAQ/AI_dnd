"""《灰烬灯节前夜》的本机游戏服务。"""
from __future__ import annotations

import json
import hashlib
import os
import re
import secrets
import tempfile
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, request, session
from itsdangerous import BadSignature

from game_engine import AdventureError, GameEngine, TurnConflict

BASE_DIR = Path(__file__).resolve().parent
STORY_DIR = Path(os.environ.get("STORY_PATH") or (
    BASE_DIR.parent / "data" / "stories" / os.environ.get("STORY_ID", "emberlight_demo_v1")
)).resolve()
STATIC_DIR = BASE_DIR.parent.parent / "frontend" / "dist"
ARCHIVE_PATTERN = re.compile(r"\d{8}_\d{6}(?:_[\w-]+)?")
TIME_FORMAT = "%Y%m%d_%H%M%S"
META_NAME = "session_meta.json"

if not STORY_DIR.is_dir():
    raise FileNotFoundError(f"故事目录不存在：{STORY_DIR}")


def _session_secret() -> bytes:
    configured = os.environ.get("FLASK_SECRET_KEY")
    if configured:
        return configured.encode()
    path = STORY_DIR / ".session-key"
    if not path.exists():
        # 与同一存档目录的其他服务进程共用密钥，重启后仍能续读。
        with tempfile.NamedTemporaryFile(dir=STORY_DIR) as pending:
            pending.write(secrets.token_bytes(32))
            pending.flush()
            try:
                os.link(pending.name, path)
            except FileExistsError:
                pass
    return path.read_bytes()


app = Flask(__name__, static_folder=str(STATIC_DIR), static_url_path="")
app.secret_key = _session_secret()
# Cookies share a host across ports. A different archive library needs its own bookmark.
default_library = BASE_DIR.parent / "data" / "stories" / "emberlight_demo_v1"
if STORY_DIR != default_library:
    stamp = hashlib.sha256(os.fsencode(STORY_DIR)).hexdigest()[:16]
    app.config["SESSION_COOKIE_NAME"] = "adventure_" + stamp
_engines: dict[str, GameEngine] = {}
_engines_lock = threading.Lock()


def _valid_archive(identifier: str) -> bool:
    return bool(ARCHIVE_PATTERN.fullmatch(identifier)) and (
        (STORY_DIR / identifier).resolve().parent == STORY_DIR
        and (STORY_DIR / identifier).is_dir()
    )


@app.before_request
def restore_previous_bookmark():
    if app.config["SESSION_COOKIE_NAME"] == "session" or session or not request.path.startswith("/api/"):
        return
    previous = request.cookies.get("session")
    if previous:
        try:
            data = app.session_interface.get_signing_serializer(app).loads(
                previous, max_age=int(app.permanent_session_lifetime.total_seconds()))
        except BadSignature:
            return
        bookmark = data.get("game_session_id") if isinstance(data, dict) else None
        if isinstance(bookmark,str) and _valid_archive(bookmark):
            session["game_session_id"] = bookmark
            session.permanent = True


def _reader():
    meta = json.loads((STORY_DIR / "story_seed.json").read_text(encoding="utf-8"))["world_meta"]
    return {"title":meta["title"], **meta.get("reader",{})}


def _new_archive(label: str) -> str:
    stamp = datetime.now(timezone.utc).strftime(TIME_FORMAT)
    slug = re.sub(r"[^\w-]+", "_", label).strip("_")[:48] or "session"
    while True:
        identifier = f"{stamp}_{slug}_{secrets.token_hex(3)}"
        folder = STORY_DIR / identifier
        try:
            folder.mkdir()
            break
        except FileExistsError:
            continue
    metadata = {"name": label or _reader()["title"], "created_at": datetime.now(timezone.utc).isoformat()}
    (folder / META_NAME).write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    return identifier


def _list_archives() -> list:
    archives = []
    for folder in STORY_DIR.iterdir():
        if not _valid_archive(folder.name):
            continue
        try:
            meta = json.loads((folder / META_NAME).read_text(encoding="utf-8"))
            if not isinstance(meta, dict):
                meta = {}
        except (OSError, ValueError):
            meta = {}
        try:
            created = datetime.fromisoformat(meta.get("created_at", ""))
        except (TypeError, ValueError):
            try:
                created = datetime.strptime(folder.name[:15], TIME_FORMAT)
            except ValueError:
                created = datetime.fromtimestamp(folder.stat().st_mtime, timezone.utc)
        # 旧版 created_at 以 UTC 写入，不带 offset。
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        archives.append({
            "id": folder.name,
            "name": meta.get("name") or folder.name[16:] or _reader()["title"],
            "created_at": created.astimezone(timezone.utc).isoformat(),
            "created_at_display": created.astimezone().strftime("%Y-%m-%d %H:%M"),
        })
    return sorted(archives, key=lambda item: item["created_at"], reverse=True)


def _engine(identifier: str) -> GameEngine:
    with _engines_lock:
        if identifier not in _engines:
            _engines[identifier] = GameEngine(str(STORY_DIR), conversation_id=identifier)
        return _engines[identifier]


def _selected_engine():
    identifier = session.get("game_session_id", "")
    if not isinstance(identifier, str) or not _valid_archive(identifier):
        return None
    return _engine(identifier)


def _empty_session() -> dict:
    return {"initialized": False, "world_view": None, "turn_counter": 0,
            "session_id": None, "player_name": None, "entries": []}


def _client_error(exc: Exception) -> tuple:
    if isinstance(exc, TurnConflict):
        return str(exc), 409
    if isinstance(exc, AdventureError):
        return str(exc), 503
    app.logger.error("游戏请求失败 (%s)", type(exc).__name__)
    return "这一步没能完成。请重新读取存档后再试。", 500


@app.errorhandler(AdventureError)
@app.errorhandler(TurnConflict)
def _known_error(exc):
    message, status = _client_error(exc)
    return jsonify(error=message), status


@app.after_request
def local_development_origin(response):
    # The built reader is same-origin. A separately served local reader may
    # also use the Flask API with its archive cookie.
    origin = request.headers.get("Origin")
    if request.path.startswith("/api/") and origin:
        try:
            parsed = urlsplit(origin)
            loopback = parsed.scheme in ("http", "https") and parsed.hostname in ("localhost", "127.0.0.1", "::1")
        except ValueError:
            loopback = False
        if loopback:
            response.headers.update({
                "Access-Control-Allow-Origin": origin, "Access-Control-Allow-Credentials": "true",
                "Access-Control-Allow-Headers": "Content-Type", "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
            })
            response.vary.add("Origin")
    return response


@app.route("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/session")
def session_state():
    engine = _selected_engine()
    return jsonify(**(engine.session_payload() if engine else _empty_session()), reader=_reader())


@app.post("/api/session/start")
@app.post("/api/reset")
def start_session():
    data = request.get_json(silent=True)
    if data is not None and not isinstance(data, dict):
        return jsonify(error="存档请求格式无效。"), 400
    data = data or {}
    identifier, label = data.get("dialogue_id", ""), data.get("session_name", "")
    if not isinstance(identifier, str) or not isinstance(label, str):
        return jsonify(error="存档名称无效。"), 400
    identifier, label = identifier.strip(), label.strip()
    if identifier and not label:
        if not _valid_archive(identifier):
            return jsonify(error="找不到这个存档。"), 400
    else:
        identifier = _new_archive(label)
    engine = _engine(identifier)
    opening = engine.play_opening_scene() or ""
    payload = engine.session_payload()
    session["game_session_id"] = identifier
    session.permanent = True
    return jsonify(**payload, opening=opening, reader=_reader())


@app.get("/api/session/history")
def session_history():
    engine = _selected_engine()
    payload = engine.session_payload() if engine else _empty_session()
    return jsonify({k: payload[k] for k in ("session_id", "entries", "turn_counter", "player_name")})


@app.get("/api/session/archives")
def session_archives():
    return jsonify(archives=_list_archives())


def _turn_input():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("请输入想说的话或想做的事。")
    text = data.get("player_text")
    if not isinstance(text, str) or not text.strip():
        raise ValueError("请输入想说的话或想做的事。")
    turn = data.get("expected_turn")
    if turn is not None and (type(turn) is not int or turn < 0):
        raise ValueError("回合编号无效。")
    key = data.get("request_id")
    if key is not None and (not isinstance(key, str) or not 0 < len(key) <= 128):
        raise ValueError("回合请求标记无效。")
    bookmark = data.get("session_id")
    if bookmark is not None and bookmark != session.get("game_session_id"):
        raise TurnConflict("另一个页面已切换存档。请重新选择要续读的冒险。")
    return text.strip(), {"expected_turn": turn, "request_id": key}


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n\n"


@app.post("/api/turn")
@app.post("/api/turn/stream")
def process_turn():
    try:
        text, options = _turn_input()
    except TurnConflict as exc:
        return _known_error(exc)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    engine = _selected_engine()
    if engine is None:
        return jsonify(error="请先开始冒险或选择存档。"), 400
    if request.path == "/api/turn":
        return jsonify(engine.process_turn(text, **options))

    def generate():
        yield _sse({"type": "status", "message": "processing"})
        try:
            with closing(engine.stream_turn(text, **options)) as events:
                for event in events:
                    yield _sse(event)
        except Exception as exc:
            message, status = _client_error(exc)
            yield _sse({"type": "error", "message": message, "status": status})

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5087")), threaded=True)
