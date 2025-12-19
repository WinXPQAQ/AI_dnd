#!/usr/bin/env python3
"""轻量级 Flask Web 入口，用于在浏览器中驱动 GameEngine。"""
from __future__ import annotations

import json
import os
import re
import secrets
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from flask import Flask, Response, jsonify, make_response, request, session

from game_engine import GameEngine

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_STORY_ID = os.environ.get("STORY_ID", "emberlight_demo_v1")
# backend/app/../data/stories -> backend/data/stories
STORY_DIR = Path(os.environ.get("STORY_PATH") or (BASE_DIR.parent / "data" / "stories" / DEFAULT_STORY_ID)).resolve()
if not STORY_DIR.exists():
    raise FileNotFoundError(f"故事目录不存在：{STORY_DIR}")

ARCHIVE_PATTERN = re.compile(r"^\d{8}_\d{6}(?:_.+)?$")
TIME_FORMAT = "%Y%m%d_%H%M%S"
TIME_PREFIX_LEN = len("YYYYMMDD_HHMMSS")
SESSION_META_FILENAME = "session_meta.json"

# Serve static files from React build output (frontend/dist)
# In development, this might not be used if we run React separately.
static_dir = (BASE_DIR.parent.parent / "frontend" / "dist").resolve()
app = Flask(__name__, static_folder=str(static_dir), static_url_path="")

# Session configuration
app.secret_key = os.environ.get("FLASK_SECRET_KEY", secrets.token_hex(32))

# Session-based engine storage: each user gets their own GameEngine
_engines_lock = threading.Lock()
_engines: Dict[str, GameEngine] = {}


def _sanitize_session_name(name: str) -> str:
    slug = re.sub(r"[^0-9a-zA-Z_-]+", "_", name.strip())
    slug = slug.strip("_")
    return slug or "session"


def _generate_new_conversation_id(custom_name: str) -> str:
    slug = _sanitize_session_name(custom_name)[:48]
    time_id = datetime.utcnow().strftime(TIME_FORMAT)
    candidate = f"{time_id}_{slug}"
    counter = 1
    while (STORY_DIR / candidate).exists():
        candidate = f"{time_id}_{slug}_{counter}"
        counter += 1
    return candidate


def _parse_created_at(identifier: str) -> Optional[datetime]:
    prefix = identifier[:TIME_PREFIX_LEN]
    try:
        return datetime.strptime(prefix, TIME_FORMAT)
    except ValueError:
        return None


def _read_session_meta(archive_dir: Path) -> Optional[Dict[str, Any]]:
    meta_path = archive_dir / SESSION_META_FILENAME
    if not meta_path.exists():
        return None
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return None
    return data if isinstance(data, dict) else None


def _write_session_meta(archive_dir: Path, display_name: str, created_at: Optional[datetime] = None) -> None:
    meta_path = archive_dir / SESSION_META_FILENAME
    archive_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "name": display_name,
        "created_at": (created_at or datetime.utcnow()).isoformat()
    }
    try:
        meta_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def _derive_display_name(identifier: str, meta: Optional[Dict[str, Any]]) -> str:
    if meta and isinstance(meta.get("name"), str) and meta["name"].strip():
        return meta["name"].strip()
    remainder = identifier[TIME_PREFIX_LEN:]
    remainder = remainder.lstrip("_")
    return remainder or identifier


def _derive_created_at(meta: Optional[Dict[str, Any]], identifier: str, archive_dir: Path) -> datetime:
    if meta and isinstance(meta.get("created_at"), str):
        try:
            return datetime.fromisoformat(meta["created_at"])
        except ValueError:
            pass
    parsed = _parse_created_at(identifier)
    if parsed:
        return parsed
    stat = archive_dir.stat()
    return datetime.fromtimestamp(stat.st_mtime)


def _list_archives() -> List[Dict[str, Any]]:
    archives: List[Dict[str, Any]] = []
    if not STORY_DIR.exists():
        return archives
    for entry in STORY_DIR.iterdir():
        if not entry.is_dir():
            continue
        identifier = entry.name
        if not ARCHIVE_PATTERN.match(identifier):
            continue
        meta = _read_session_meta(entry)
        created_at = _derive_created_at(meta, identifier, entry)
        archives.append(
            {
                "id": identifier,
                "name": _derive_display_name(identifier, meta),
                "created_at": created_at.isoformat(),
                "created_at_display": created_at.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )
    archives.sort(key=lambda item: item["created_at"], reverse=True)
    return archives


def _validate_dialogue_id(dialogue_id: str) -> str:
    candidate = (dialogue_id or "").strip()
    if not candidate:
        raise ValueError("dialogue_id 不能为空")
    if not ARCHIVE_PATTERN.match(candidate):
        raise ValueError("非法的 dialogue_id")
    target = (STORY_DIR / candidate).resolve()
    if not target.exists() or not target.is_dir():
        raise ValueError("指定的档案不存在")
    if STORY_DIR not in target.parents and target != STORY_DIR:
        raise ValueError("访问越界")
    return candidate


def _get_user_session_id() -> Optional[str]:
    """Get the current user's game session ID from Flask session."""
    return session.get("game_session_id")


def _set_user_session_id(sid: str) -> None:
    """Set the current user's game session ID in Flask session."""
    session["game_session_id"] = sid


def _create_engine(dialogue_id: Optional[str] = None) -> GameEngine:
    return GameEngine(str(STORY_DIR), conversation_id=dialogue_id)


def _get_user_engine() -> Optional[GameEngine]:
    """Get the GameEngine for the current user, if it exists."""
    sid = _get_user_session_id()
    if sid and sid in _engines:
        return _engines[sid]
    return None


def _create_user_engine(dialogue_id: Optional[str] = None, *, session_label: Optional[str] = None) -> tuple[GameEngine, dict]:
    """Create a new GameEngine for the current user and return engine + payload."""
    engine = _create_engine(dialogue_id)
    if session_label:
        _write_session_meta(engine.conversation_root, session_label)
    opening = engine.play_opening_scene() or ""
    
    # Store in session
    _set_user_session_id(engine.session_id)
    _engines[engine.session_id] = engine
    
    payload = {
        "opening": opening,
        "session_id": engine.session_id,
        "turn_counter": engine.turn_counter,
        "player_name": engine.player_display_name,
        "world_view": engine.get_world_view(),
    }
    return engine, payload


@app.route("/")
def index() -> str:
    return app.send_static_file("index.html")


def _corsify(response):
    response.headers["Access-Control-Allow-Origin"] = request.headers.get("Origin", "*")
    response.headers["Access-Control-Allow-Headers"] = "Content-Type"
    response.headers["Access-Control-Allow-Methods"] = "GET,POST,OPTIONS"
    response.headers["Access-Control-Allow-Credentials"] = "true"
    return response


def _preflight_response():
    return _corsify(make_response(("", 204)))


@app.after_request
def _apply_cors(response):
    if request.path.startswith("/api/"):
        return _corsify(response)
    return response


@app.route("/api/session", methods=["GET", "OPTIONS"])
def session_state():
    if request.method == "OPTIONS":
        return _preflight_response()
    with _engines_lock:
        engine = _get_user_engine()
        if engine is None:
            payload = {
                "initialized": False,
                "world_view": None,
                "turn_counter": 0,
                "session_id": None,
                "player_name": None,
            }
        else:
            payload = {
                "initialized": True,
                "world_view": engine.get_world_view(),
                "turn_counter": engine.turn_counter,
                "session_id": engine.session_id,
                "player_name": engine.player_display_name,
            }
    return jsonify(payload)


@app.route("/api/session/start", methods=["POST", "OPTIONS"])
def start_session():
    if request.method == "OPTIONS":
        return _preflight_response()
    payload_json = request.get_json(silent=True) or {}
    requested_dialogue = (payload_json.get("dialogue_id") or "").strip()
    session_name = (payload_json.get("session_name") or "").strip()
    dialogue_id: Optional[str] = None
    session_label: Optional[str] = None
    if session_name:
        dialogue_id = _generate_new_conversation_id(session_name)
        session_label = session_name
    elif requested_dialogue:
        try:
            dialogue_id = _validate_dialogue_id(requested_dialogue)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    with _engines_lock:
        _, payload = _create_user_engine(dialogue_id, session_label=session_label)
    return jsonify({"message": "session started", **payload})


@app.route("/api/reset", methods=["POST", "OPTIONS"])
def reset_session():
    if request.method == "OPTIONS":
        return _preflight_response()
    payload_json = request.get_json(silent=True) or {}
    requested_dialogue = (payload_json.get("dialogue_id") or "").strip()
    session_name = (payload_json.get("session_name") or "").strip()
    dialogue_id: Optional[str] = None
    session_label: Optional[str] = None
    if session_name:
        dialogue_id = _generate_new_conversation_id(session_name)
        session_label = session_name
    elif requested_dialogue:
        try:
            dialogue_id = _validate_dialogue_id(requested_dialogue)
        except ValueError as exc:
            return jsonify({"error": str(exc)}), 400
    with _engines_lock:
        # Remove old engine if exists
        old_sid = _get_user_session_id()
        if old_sid and old_sid in _engines:
            del _engines[old_sid]
        _, payload = _create_user_engine(dialogue_id, session_label=session_label)
    return jsonify(payload)


@app.route("/api/session/history", methods=["GET", "OPTIONS"])
def session_history():
    if request.method == "OPTIONS":
        return _preflight_response()
    with _engines_lock:
        engine = _get_user_engine()
        if engine is None:
            return jsonify({"session_id": None, "entries": [], "turn_counter": 0, "player_name": None})
        entries = engine.get_transcript_entries()
        payload = {
            "session_id": engine.session_id,
            "entries": entries,
            "turn_counter": engine.turn_counter,
            "player_name": engine.player_display_name,
        }
    return jsonify(payload)


@app.route("/api/session/archives", methods=["GET", "OPTIONS"])
def session_archives():
    if request.method == "OPTIONS":
        return _preflight_response()
    archives = _list_archives()
    return jsonify({"archives": archives})


@app.route("/api/turn", methods=["POST", "OPTIONS"])
def process_turn():
    if request.method == "OPTIONS":
        return _preflight_response()
    data = request.get_json(silent=True) or {}
    player_text = (data.get("player_text") or "").strip()
    if not player_text:
        return jsonify({"error": "player_text 不能为空"}), 400

    with _engines_lock:
        engine = _get_user_engine()
        if engine is None:
            return jsonify({"error": "会话尚未开始，请先启动剧本"}), 400
        try:
            result = engine.process_turn(player_text)
            result["turn_counter"] = engine.turn_counter
            result["session_id"] = engine.session_id
            result["player_name"] = engine.player_display_name
        except Exception as exc:  # pragma: no cover - 调试信息
            app.logger.exception("GameEngine 处理失败")
            return jsonify({"error": str(exc)}), 500

    return jsonify(result)


@app.route("/api/turn/stream", methods=["POST", "OPTIONS"])
def process_turn_stream():
    """
    流式处理回合，使用 Server-Sent Events (SSE) 实时推送响应。
    """
    if request.method == "OPTIONS":
        return _preflight_response()
    
    data = request.get_json(silent=True) or {}
    player_text = (data.get("player_text") or "").strip()
    if not player_text:
        return jsonify({"error": "player_text 不能为空"}), 400

    # 获取 engine 实例 (最小化锁范围)，必须在请求上下文中进行
    engine_instance = None
    with _engines_lock:
        engine_instance = _get_user_engine()

    def generate(engine):
        if engine is None:
            yield f"data: {json.dumps({'type': 'error', 'message': '会话尚未开始，请刷新页面重试'})}\n\n"
            return
        
        try:
            # 发送开始状态
            yield f"data: {json.dumps({'type': 'status', 'message': 'processing'})}\n\n"

            # 执行完整回合
            result = engine.process_turn(player_text)

            narration_text = (result.get("narration") or "").strip()
            if narration_text:
                yield f"data: {json.dumps({'type': 'narration', 'text': narration_text})}\n\n"

            for line in result.get("npc_lines", []):
                if not line:
                    continue
                payload = {
                    "type": "npc_line",
                    "npc_id": line.get("npc_id"),
                    "name": line.get("speaker"),
                    "text": line.get("text"),
                }
                yield f"data: {json.dumps(payload)}\n\n"

            # 发送完成事件
            complete_data = {
                "type": "complete",
                "turn_counter": engine.turn_counter,
                "session_id": engine.session_id,
                "world_view": engine.get_world_view()
            }
            yield f"data: {json.dumps(complete_data)}\n\n"

        except Exception as exc:
            app.logger.exception("GameEngine 处理失败")
            yield f"data: {json.dumps({'type': 'error', 'message': str(exc)})}\n\n"

    response = Response(generate(engine_instance), mimetype="text/event-stream")
    response.headers["Cache-Control"] = "no-cache"
    response.headers["X-Accel-Buffering"] = "no"
    return _corsify(response)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
