"""Browser-scoped selection from server-managed model presets."""
import os
from collections import OrderedDict, deque
from dataclasses import dataclass, replace
from threading import Lock
from time import monotonic
from types import MappingProxyType
from typing import Mapping
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request, session

from agent_conf import AgentLLMRegistry
from config import LLMConfig, get_llm_config, get_role_llm_config
from debug_auth import require_debug
from llm_client import AdventureError, LLMClient


models_api = Blueprint("models", __name__)
_ROLES = {
    "dm": ("DM", "dm_agent", "导演"),
    "narrator": ("NARRATOR", "narrator", "旁白"),
    "npc": ("NPC_SPEAK", "npc_speak", "NPC"),
}
_SESSION_LIMIT = 256
_PROBE_LIMIT = 8
_PROBE_WINDOW_SECONDS = 60
_PROBE_CONCURRENCY = 2
_LEGACY_PRESET_PREFIX = "preset:"
_ROUTING_PROFILES = {
    "ollama_gemma_hybrid": {
        "label": "Ollama · 导演 Gemma 3 27B / NPC Gemma 4 26B",
        "roles": {"dm": "ollama_gemma3_27b", "npc": "ollama_gemma4_26b"},
    },
}


@dataclass(frozen=True)
class ModelPreset:
    label: str
    route: LLMConfig


def _local_model_presets(shared, routes):
    family_defaults = {
        "ollama": "http://127.0.0.1:11434/v1",
        "vllm": "http://127.0.0.1:8000/v1",
    }
    local_families = {
        family: os.getenv(f"AIDND_{family.upper()}_BASE_URL") or endpoint
        for family, endpoint in family_defaults.items()
    }
    presets = {}
    for preset_id, label, family, model in (
        ("ollama_gemma3_27b", "Ollama · Gemma 3 27B", "ollama", "gemma3:27b"),
        ("ollama_gemma3_12b", "Ollama · Gemma 3 12B", "ollama", "gemma3:12b"),
        ("ollama_gemma4_26b", "Ollama · Gemma 4 26B", "ollama", "gemma4:26b"),
        ("ollama_gemma4_e2b", "Ollama · Gemma 4 E2B", "ollama", "gemma4:e2b"),
        ("vllm_gemma3_27b", "vLLM · Gemma 3 27B", "vllm", "google/gemma-3-27b-it"),
    ):
        endpoint = local_families[family]
        provider = "ollama" if family == "ollama" else "openai"
        key = os.getenv(f"AIDND_{family.upper()}_API_KEY") or _same_endpoint_key(routes, endpoint, provider)
        presets[preset_id] = ModelPreset(label, LLMConfig(endpoint, key, model, shared.timeout,
                                                         provider, allow_keyless=True))
    return presets


def _same_endpoint_key(routes, endpoint, provider):
    keys = {route.api_key for route in routes if route.api_key and route.provider == provider
            and route.base_url.rstrip("/") == endpoint.rstrip("/")}
    return keys.pop() if len(keys) == 1 else None


def _matches_route(preset, route):
    candidate = preset.route
    return (candidate.base_url.rstrip("/"), candidate.api_key, candidate.model_default, candidate.provider) == (
        route.base_url.rstrip("/"), route.api_key, route.model_default, route.provider,
    )


@dataclass(frozen=True)
class RuntimeConfig:
    narrator_mode: str
    roles: Mapping[str, LLMConfig]
    bindings: Mapping[str, str]
    presets: Mapping[str, ModelPreset]
    configured: bool = False

    @classmethod
    def defaults(cls):
        shared = get_llm_config()
        roles = {role: get_role_llm_config(prefix, shared) for role, (prefix, _, _) in _ROLES.items()}
        routes = [shared, *roles.values()]
        presets = _local_model_presets(shared, routes)
        deepseek_key = os.getenv("DEEPSEEK_API_KEY")
        if deepseek_key:
            endpoint = os.getenv("DEEPSEEK_BASE_URL") or "https://api.deepseek.com"
            presets["deepseek_chat"] = ModelPreset(
                "DeepSeek · 对比基准", LLMConfig(endpoint, deepseek_key, "deepseek-chat", shared.timeout, "deepseek"),
            )
        bindings = {}
        for role, route in roles.items():
            preset_id = next((key for key, value in presets.items() if _matches_route(value, route)), None)
            if preset_id is None and route.model_default:
                preset_id = f"server_{role}"
                presets[preset_id] = ModelPreset(f"服务端 · {_ROLES[role][2]}", route)
            bindings[role] = preset_id or ""
        return cls("template", MappingProxyType(roles), MappingProxyType(bindings), MappingProxyType(presets))

    def with_override(self, payload, *, legacy=False):
        if not isinstance(payload, dict) or set(payload) - {"narrator_mode", "roles", "profile_id"}:
            raise ValueError("模型配置格式无效。")
        mode = payload.get("narrator_mode", self.narrator_mode)
        if mode not in ("template", "llm"):
            raise ValueError("旁白模式无效。")
        patches = payload.get("roles", {})
        if not isinstance(patches, dict) or set(patches) - set(_ROLES):
            raise ValueError("模型角色无效。")
        if "profile_id" in payload:
            profile_id = payload["profile_id"]
            if not isinstance(profile_id, str) or profile_id not in _ROUTING_PROFILES:
                raise ValueError("找不到这项服务端分角色模型预设。")
            if "roles" in payload:
                raise ValueError("请选择分角色模型预设或逐个设置模型。")
            patches = {role: {"preset_id": preset_id}
                       for role, preset_id in _ROUTING_PROFILES[profile_id]["roles"].items()}
        roles = dict(self.roles)
        bindings = dict(self.bindings)
        for name, patch in patches.items():
            preset_id = self._selection(patch, legacy=legacy)
            roles[name] = self._preset(preset_id).route
            bindings[name] = preset_id
        return replace(self, narrator_mode=mode, roles=MappingProxyType(roles),
                       bindings=MappingProxyType(bindings), configured=True)

    def registry(self, base_registry):
        if not self.configured:
            return base_registry
        routes = {_ROLES[name][1]: route for name, route in self.roles.items()}
        if "npc_speak" in base_registry.routes and self.roles["npc"] == get_role_llm_config("NPC_SPEAK", base_registry.shared):
            routes["npc_speak"] = base_registry.routes["npc_speak"]
        return AgentLLMRegistry(base_registry.client, routes=routes)

    def public_dict(self):
        return {
            "narrator_mode": self.narrator_mode,
            "roles": {name: {"preset_id": self.bindings[name], "model": route.model_default}
                      for name, route in self.roles.items()},
            "presets": [{"id": key, "preset_id": key, "label": value.label, "model": value.route.model_default}
                        for key, value in self.presets.items()],
            "profiles": [
                {
                    "id": profile_id,
                    "label": profile["label"],
                    "roles": {role: {"preset_id": preset_id, "model": self.presets[preset_id].route.model_default}
                              for role, preset_id in profile["roles"].items()},
                }
                for profile_id, profile in _ROUTING_PROFILES.items()
            ],
        }

    def legacy_dict(self):
        """Supply the older model panel with references in its address fields."""
        response = self.public_dict()
        defaults = {"dm": (0.1, 450), "npc": (0.65, 215), "narrator": (0.55, 220)}
        for entry in response["presets"]:
            entry["base_url"] = _LEGACY_PRESET_PREFIX + entry["preset_id"]
        for name, entry in response["roles"].items():
            route = self.roles[name]
            temperature, max_tokens = defaults[name]
            entry.update(
                base_url=_LEGACY_PRESET_PREFIX + entry["preset_id"] if entry["preset_id"] else "",
                provider=route.provider, has_api_key=bool(route.api_key),
                temperature=route.temperature if route.temperature is not None else temperature,
                max_tokens=route.max_tokens if route.max_tokens is not None else max_tokens,
            )
        return response

    def _selection(self, payload, *, legacy):
        if legacy and isinstance(payload, dict) and set(payload) == {"base_url", "model"}:
            reference = payload["base_url"]
            if isinstance(reference, str) and reference.startswith(_LEGACY_PRESET_PREFIX):
                preset_id = _preset_selection({"preset_id": reference[len(_LEGACY_PRESET_PREFIX):]})
                if self._preset(preset_id).route.model_default == payload["model"]:
                    return preset_id
        return _preset_selection(payload)

    def _preset(self, preset_id):
        if preset_id not in self.presets:
            raise ValueError("找不到这项服务端模型预设。")
        return self.presets[preset_id]

    def probe_route(self, payload):
        preset = self._preset(self._selection(payload, legacy=True))
        return replace(preset.route, timeout=6, temperature=None, max_tokens=None)


def _preset_selection(payload):
    if not isinstance(payload, dict) or set(payload) != {"preset_id"}:
        raise ValueError("模型路由只接收服务端预设 ID。")
    preset_id = payload["preset_id"]
    if not isinstance(preset_id, str) or not 1 <= len(preset_id) <= 120:
        raise ValueError("模型预设 ID 无效。")
    return preset_id


class _RuntimeStore:
    def __init__(self):
        self.settings = OrderedDict()
        self.lock = Lock()
        self.probe_times = deque()
        self.active_probes = 0

    def lookup(self, identifier):
        current = self.settings.get(identifier)
        if current is not None:
            self.settings.move_to_end(identifier)
        return current

    def save(self, identifier, runtime):
        self.settings[identifier] = runtime
        self.settings.move_to_end(identifier)
        if len(self.settings) > _SESSION_LIMIT:
            self.settings.popitem(last=False)

    def start_probe(self):
        with self.lock:
            now = monotonic()
            while self.probe_times and self.probe_times[0] <= now - _PROBE_WINDOW_SECONDS:
                self.probe_times.popleft()
            if self.active_probes >= _PROBE_CONCURRENCY:
                return 1
            if len(self.probe_times) >= _PROBE_LIMIT:
                return int(self.probe_times[0] + _PROBE_WINDOW_SECONDS - now) + 1
            self.probe_times.append(now)
            self.active_probes += 1
            return None

    def finish_probe(self):
        with self.lock:
            self.active_probes -= 1


def _store():
    return current_app.extensions.setdefault("aidnd_model_routes", _RuntimeStore())


def current_runtime():
    store = _store()
    with store.lock:
        current = store.lookup(session.get("model_runtime_id"))
    return current if current is not None else RuntimeConfig.defaults()


@models_api.after_request
def _private_response(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@models_api.route("/api/dev/models", methods=["GET", "POST"])
@require_debug
def dev_models():
    return _model_config()


@models_api.route("/api/models/config", methods=["GET", "POST"])
@require_debug(hide_missing=True)
def model_config():
    return _model_config(legacy=True)


def _model_config(*, legacy=False):
    project = RuntimeConfig.legacy_dict if legacy else RuntimeConfig.public_dict
    if request.method == "GET":
        return jsonify(project(current_runtime()))
    payload = request.get_json(silent=True)
    store = _store()
    try:
        with store.lock:
            identifier = session.get("model_runtime_id")
            baseline = store.lookup(identifier) or RuntimeConfig.defaults()
            updated = baseline.with_override(payload, legacy=legacy)
            if identifier is None:
                identifier = uuid4().hex
                session["model_runtime_id"] = identifier
            store.save(identifier, updated)
        return jsonify(project(updated))
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@models_api.post("/api/models/probe")
@require_debug
def probe_model():
    try:
        route = current_runtime().probe_route(request.get_json(silent=True))
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    store = _store()
    retry_in = store.start_probe()
    if retry_in is not None:
        return jsonify(ok=False, error="模型探测过于频繁，请稍后重试。"), 429, {"Retry-After": str(retry_in)}
    started = monotonic()
    try:
        client = LLMClient(config=route, max_retries=0, direct_transport=True)
        try:
            reply = client.call([{"role": "user", "content": "请只回复：收到。"}], max_tokens=24, temperature=0)
            elapsed = round((monotonic() - started) * 1000)
            models = client.list_models()
        finally:
            client.close()
        return jsonify(ok=True, latency_ms=elapsed, available_models=models[:50], reply_preview=reply.strip()[:200])
    except AdventureError as exc:
        return jsonify(ok=False, error=str(exc))
    finally:
        store.finish_probe()


def dnd_registry(client=None):
    """The D&D voice defaults are independent of the open theatre's shared model."""
    shared = get_llm_config()
    dm = get_role_llm_config("DM", shared)
    npc = get_role_llm_config("NPC_SPEAK", shared)
    if os.getenv("NPC_SPEAK_BASE_URL") and not os.getenv("NPC_SPEAK_MODEL_NAME"):
        npc = replace(npc, model_default="gemma3:27b")
    if not os.getenv("NPC_SPEAK_BASE_URL"):
        npc = LLMConfig(os.getenv("AIDND_OLLAMA_BASE_URL") or "http://127.0.0.1:11434/v1",
                        os.getenv("NPC_SPEAK_API_KEY") or os.getenv("AIDND_OLLAMA_API_KEY"),
                        os.getenv("NPC_SPEAK_MODEL_NAME") or "gemma3:27b",
                        npc.timeout, "ollama", allow_keyless=True)
    return AgentLLMRegistry(client, routes={
        "dm_agent": replace(dm, timeout=float(os.getenv("DM_TIMEOUT") or min(15, dm.timeout))),
        "npc_speak": replace(npc, timeout=float(os.getenv("NPC_SPEAK_TIMEOUT") or min(6, npc.timeout))),
    })
