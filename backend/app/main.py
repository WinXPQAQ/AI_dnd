"""AIDND 故事与存档的本机游戏服务。"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, jsonify, request, session
from itsdangerous import BadSignature

from debug_auth import require_debug
from debug_trace import director_trace, trace_with_model_windows
from game_engine import AdventureError, GameEngine, TurnConflict
from model_runtime import current_runtime, models_api

BASE_DIR = Path(__file__).resolve().parent
STORY_LIBRARY = BASE_DIR.parent / "data" / "stories"
STORY_ID_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]*")
STORY_DIR = Path(os.environ.get("STORY_PATH") or (
    STORY_LIBRARY / os.environ.get("STORY_ID", "emberlight_demo_v1")
)).resolve()
STATIC_DIR = BASE_DIR.parent.parent / "frontend" / "dist"
ARCHIVE_PATTERN = re.compile(r"\d{8}_\d{6}(?:_[\w-]+)?")
TIME_FORMAT = "%Y%m%d_%H%M%S"
META_NAME = "session_meta.json"

if not STORY_DIR.is_dir():
    raise FileNotFoundError(f"故事目录不存在：{STORY_DIR}")


@dataclass(frozen=True)
class Story:
    id: str
    path: Path
    engine: str
    reader: dict
    summary: str
    character_presets: tuple[dict, ...] = ()
    companion_presets: tuple[dict, ...] = ()

    @classmethod
    def load(cls, path: Path) -> Story:
        data = json.loads((path / "story_seed.json").read_text(encoding="utf-8"))
        meta = data["world_meta"]
        reader = {"title": meta["title"], **meta.get("reader", {})}
        engine = data.get("engine", "scenario_world" if "scenario" in data else "emberlight")
        raw_presets = (data.get("dnd5e") or {}).get("character_presets") or {}
        presets: list[dict] = []
        if isinstance(raw_presets, dict):
            for pid, preset in raw_presets.items():
                if isinstance(preset, dict):
                    presets.append({
                        "id": str(preset.get("id") or pid),
                        "name": str(preset.get("name") or pid),
                        "class_name": str(preset.get("class_name") or ""),
                        "summary": str(preset.get("summary") or ""),
                    })
        raw_companions = (data.get("dnd5e") or {}).get("companion_presets") or {}
        companions: list[dict] = []
        if isinstance(raw_companions, dict):
            for cid, comp in raw_companions.items():
                if isinstance(comp, dict):
                    companions.append({
                        "id": str(comp.get("id") or cid),
                        "name": str(comp.get("name") or cid),
                        "class_name": str(comp.get("class_name") or ""),
                        "role_label": str(comp.get("role_label") or ""),
                        "summary": str(comp.get("summary") or ""),
                    })
        return cls(meta["campaign_id"], path, engine,
                   reader, meta.get("summary") or reader.get("premise", ""),
                   tuple(presets), tuple(companions))

    def public_info(self) -> dict:
        info: dict = {"id": self.id, "title": self.reader["title"], "engine": self.engine, "summary": self.summary}
        theme = self.reader.get("theme")
        if isinstance(theme, str) and theme.strip():
            info["theme"] = theme
        if self.character_presets:
            info["character_presets"] = [dict(p) for p in self.character_presets]
        if self.companion_presets:
            info["companion_presets"] = [dict(p) for p in self.companion_presets]
        return info


def _story_catalog() -> tuple[Story, dict[str, Story]]:
    default = Story.load(STORY_DIR)
    stories = {default.id: default}
    if STORY_LIBRARY.is_dir():
        library = STORY_LIBRARY.resolve()
        for path in sorted(library.iterdir()):
            if not STORY_ID_PATTERN.fullmatch(path.name) or path.is_symlink() or path.resolve() == default.path:
                continue
            try:
                story = Story.load(path)
            except (KeyError, OSError, TypeError, ValueError):
                continue
            if story.id == path.name:
                stories.setdefault(story.id, story)
    return default, stories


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
app.register_blueprint(models_api)
# Cookies share a host across ports. A different archive library needs its own bookmark.
default_library = STORY_LIBRARY / "emberlight_demo_v1"
if STORY_DIR != default_library:
    stamp = hashlib.sha256(os.fsencode(STORY_DIR)).hexdigest()[:16]
    app.config["SESSION_COOKIE_NAME"] = "adventure_" + stamp
_engines: dict[str | tuple[Path, str], GameEngine] = {}
_engines_lock = threading.Lock()


def _valid_archive(story: Story, identifier: str) -> bool:
    if not ARCHIVE_PATTERN.fullmatch(identifier):
        return False
    path = story.path / identifier
    return not path.is_symlink() and path.is_dir() and path.resolve().parent == story.path


@app.before_request
def restore_previous_bookmark():
    if (app.config["SESSION_COOKIE_NAME"] == "session" or session.get("game_session_id")
            or not request.path.startswith("/api/")):
        return
    previous = request.cookies.get("session")
    if previous:
        try:
            data = app.session_interface.get_signing_serializer(app).loads(
                previous, max_age=int(app.permanent_session_lifetime.total_seconds()))
        except BadSignature:
            return
        bookmark = data.get("game_session_id") if isinstance(data, dict) else None
        if not isinstance(bookmark, str):
            return
        default, stories = _story_catalog()
        story = stories.get(data.get("game_story_id", default.id))
        if story and _valid_archive(story, bookmark):
            session["game_session_id"] = bookmark
            session["game_story_id"] = story.id
            session.permanent = True


def _new_archive(story: Story, label: str) -> str:
    stamp = datetime.now(timezone.utc).strftime(TIME_FORMAT)
    slug = re.sub(r"[^\w-]+", "_", label).strip("_")[:48] or "session"
    while True:
        identifier = f"{stamp}_{slug}_{secrets.token_hex(3)}"
        folder = story.path / identifier
        try:
            folder.mkdir()
            break
        except FileExistsError:
            continue
    metadata = {"name": label or story.reader["title"], "created_at": datetime.now(timezone.utc).isoformat()}
    (folder / META_NAME).write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")
    return identifier


def _list_archives(story: Story) -> list:
    archives = []
    for folder in story.path.iterdir():
        if not _valid_archive(story, folder.name):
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
            "story_id": story.id,
            "name": meta.get("name") or folder.name[16:] or story.reader["title"],
            "created_at": created.astimezone(timezone.utc).isoformat(),
            "created_at_display": created.astimezone().strftime("%Y-%m-%d %H:%M"),
        })
    return archives


def _engine(story: Story, identifier: str, *, class_id: str | None = None,
            companion_id: str | None = None) -> GameEngine:
    key = identifier if story.path == STORY_DIR else (story.path, identifier)
    with _engines_lock:
        if key not in _engines:
            if story.engine == "dnd5e":
                from dnd5e.engine import Dnd5eEngine
                _engines[key] = Dnd5eEngine(
                    str(story.path),
                    conversation_id=identifier,
                    action_secret=app.secret_key,
                    class_id=class_id,
                    companion_id=companion_id,
                )
            else:
                _engines[key] = GameEngine(str(story.path), conversation_id=identifier, action_secret=app.secret_key)
        return _engines[key]


def _selected_game() -> tuple[Story, GameEngine | None]:
    default, stories = _story_catalog()
    identifier = session.get("game_session_id", "")
    story = stories.get(session.get("game_story_id", default.id))
    if not story or not isinstance(identifier, str) or not _valid_archive(story, identifier):
        return default, None
    return story, _engine(story, identifier)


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
                "Access-Control-Allow-Headers": "Content-Type, X-Debug-Token",
                "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
            })
            response.vary.add("Origin")
    return response


@app.route("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/session")
def session_state():
    story, engine = _selected_game()
    return jsonify(**(engine.session_payload() if engine else _empty_session()), story_id=story.id, reader=story.reader)


@app.get("/api/stories")
def story_list():
    default, stories = _story_catalog()
    if os.getenv("AIDND_ALL_STORIES", "").lower() not in {"1", "true", "yes"}:
        flagship = {f"{name}_dnd5e" for name in (
            "ruin_cellar", "ashen_crypt", "ember_forge", "frost_watch", "sunken_belfry"
        )}
        featured = {key: story for key, story in stories.items()
                    if key in flagship and story.engine == "dnd5e"}
        # Standalone legacy story libraries have no flagship module.
        if featured:
            stories = featured
            default = featured.get(default.id) or featured.get("ruin_cellar_dnd5e") or next(iter(featured.values()))
    return jsonify(current_story_id=default.id, stories=[story.public_info() for story in stories.values()])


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
    default, stories = _story_catalog()
    story_id = data.get("story_id")
    if story_id is not None and (not isinstance(story_id, str) or story_id not in stories):
        return jsonify(error="找不到这个剧本。"), 400
    story = stories[story_id] if story_id is not None else default
    class_id = data.get("class_id")
    if class_id is not None:
        if not isinstance(class_id, str) or not class_id.strip():
            return jsonify(error="职业预设参数无效。"), 400
        class_id = class_id.strip()
        valid_preset_ids = {p["id"] for p in story.character_presets}
        if valid_preset_ids and class_id not in valid_preset_ids:
            return jsonify(error="找不到这个职业预设。"), 400
    if identifier and not label:
        if story_id is None:
            matches = [candidate for candidate in stories.values() if _valid_archive(candidate, identifier)]
            if len(matches) != 1:
                return jsonify(error="请选择对应剧本的存档。" if matches else "找不到这个存档。"), 400
            story = matches[0]
        elif not _valid_archive(story, identifier):
            return jsonify(error="找不到这个存档。"), 400
        engine = _engine(story, identifier)
    else:
        companion_id = data.get("companion_id")
        if companion_id is not None:
            if story.engine != "dnd5e" or not story.companion_presets:
                return jsonify(error="当前剧本不支持选择同行战友。"), 400
            if not isinstance(companion_id, str) or not companion_id.strip():
                return jsonify(error="战友预设参数无效。"), 400
            companion_id = companion_id.strip()
            valid_companion_ids = {p["id"] for p in story.companion_presets}
            if companion_id not in valid_companion_ids:
                return jsonify(error="找不到这个战友预设。"), 400
        archive_label = label
        if not archive_label and (class_id or companion_id) and story.character_presets:
            preset = next((p for p in story.character_presets if p["id"] == (class_id or "wizard")), None)
            comp = next((c for c in story.companion_presets if c["id"] == companion_id), None) if companion_id else None
            if preset and (preset["id"] != "wizard" or comp):
                suffix = f"+{comp['name']}" if comp else ""
                archive_label = f"{story.reader['title']} · {preset['class_name']}{preset['name']}{suffix}"
        identifier = _new_archive(story, archive_label)
        engine = _engine(story, identifier, class_id=class_id, companion_id=companion_id)
    opening = engine.play_opening_scene() or ""
    payload = engine.session_payload()
    session["game_session_id"] = identifier
    session["game_story_id"] = story.id
    session.permanent = True
    return jsonify(**payload, opening=opening, story_id=story.id, reader=story.reader)


@app.get("/api/session/history")
def session_history():
    _, engine = _selected_game()
    payload = engine.session_payload() if engine else _empty_session()
    return jsonify({k: payload[k] for k in ("session_id", "entries", "turn_counter", "player_name")})


@app.get("/api/session/archives")
def session_archives():
    _, stories = _story_catalog()
    archives = [archive for story in stories.values() for archive in _list_archives(story)]
    return jsonify(archives=sorted(archives, key=lambda item: item["created_at"], reverse=True))


def _include_trace_details() -> bool:
    return os.environ.get("AIDND_TRACE_DETAILS") == "1"


@app.get("/api/session/traces")
@require_debug
def session_traces():
    _, engine = _selected_game()
    if engine is None:
        return jsonify(session_id=None, traces=[])
    traces = engine.history_traces(include_details=_include_trace_details())
    return jsonify(session_id=engine.session_id, traces=[trace_with_model_windows(trace) for trace in traces])


@app.get("/api/dev/sessions/<session_id>/turns/<int:turn_counter>/trace")
@require_debug
def turn_trace(session_id, turn_counter):
    _, engine = _selected_game()
    if engine is not None and engine.session_id == session_id:
        trace = next((row for row in engine.history_traces(include_details=True) if row["turn"] == turn_counter), None)
        if trace is not None:
            return jsonify(director_trace(session_id, trace))
    return jsonify(error="当前存档没有这个回合的调试记录。"), 404


@app.post("/api/turn/replay")
@require_debug
def replay_turn():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or type(data.get("turn")) is not int or data["turn"] < 1:
        return jsonify(error="请选择要重放的历史回合。"), 400
    text = data.get("player_text")
    if "player_text" in data and (not isinstance(text, str) or not text.strip()):
        return jsonify(error="重放行动不能为空。"), 400
    overrides = data.get("override_config", {})
    if not isinstance(overrides, dict):
        return jsonify(error="重放模型配置格式无效。"), 400
    if data.get("session_id", session.get("game_session_id")) != session.get("game_session_id"):
        return _known_error(TurnConflict("另一个页面已切换存档。请重新选择要重放的冒险。"))
    _, engine = _selected_game()
    if engine is None:
        return jsonify(error="请先开始冒险或选择存档。"), 400
    try:
        runtime = current_runtime().with_override(overrides)
        payload = engine.replay_turn(data["turn"], player_text=text.strip() if text else None,
                                     runtime=runtime if runtime.configured else None,
                                     include_details=_include_trace_details())
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    payload["trace"] = trace_with_model_windows(payload["trace"])
    return jsonify(payload)


def _turn_input():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("请输入想说的话或想做的事。")
    text = data.get("player_text")
    action = data.get("action_id")
    uses_action = "action_id" in data
    if uses_action and ("player_text" in data or not isinstance(action, str) or not action.strip() or len(action) > 128):
        raise ValueError("请选择单个快捷行动，或输入一条行动。")
    if not uses_action and not isinstance(text, str):
        raise ValueError("请输入想说的话或想做的事。")
    turn = data.get("expected_turn")
    if turn is not None and (type(turn) is not int or turn < 0):
        raise ValueError("回合编号无效。")
    key = data.get("request_id")
    if key is not None and (not isinstance(key, str) or not 0 < len(key) <= 128):
        raise ValueError("回合请求标记无效。")
    bookmark = data.get("session_id")
    if uses_action and (not isinstance(bookmark, str) or not bookmark or turn is None or key is None or not key.strip()):
        raise ValueError("快捷行动缺少存档、回合或请求标记。")
    if bookmark is not None and bookmark != session.get("game_session_id"):
        raise TurnConflict("另一个页面已切换存档。请重新选择要续读的冒险。")
    options = {"expected_turn": turn, "request_id": key}
    if uses_action:
        options["action_id"] = action
    return None if uses_action else text.strip(), options


def _sse(event: dict) -> str:
    return "data: " + json.dumps(event, ensure_ascii=False, separators=(",", ":")) + "\n\n"


def _player_turn(event):
    return {key: value for key, value in event.items() if key != "trace"}


@app.post("/api/turn")
@app.post("/api/turn/stream")
def process_turn():
    try:
        text, options = _turn_input()
    except TurnConflict as exc:
        return _known_error(exc)
    except ValueError as exc:
        return jsonify(error=str(exc)), 400
    _, engine = _selected_game()
    if engine is None:
        return jsonify(error="请先开始冒险或选择存档。"), 400
    runtime = current_runtime()
    if runtime.configured:
        options["runtime"] = runtime
    if request.path == "/api/turn":
        return jsonify(_player_turn(engine.process_turn(text, **options)))

    def generate():
        yield _sse({"type": "status", "message": "processing"})
        try:
            with closing(engine.stream_turn(text, **options)) as events:
                for event in events:
                    if event["type"] != "trace":
                        yield _sse(_player_turn(event))
        except Exception as exc:
            message, status = _client_error(exc)
            yield _sse({"type": "error", "message": message, "status": status})

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


if __name__ == "__main__":
    app.run(host=os.getenv("HOST", "127.0.0.1"), port=int(os.getenv("PORT", "5087")), threaded=True)
