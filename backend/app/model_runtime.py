"""Browser-scoped model routes and connection checks."""
import os
import re
from dataclasses import dataclass, replace
from threading import Lock
from time import monotonic
from types import MappingProxyType
from typing import Mapping
from urllib.parse import urlsplit, urlunsplit
from uuid import uuid4

from flask import Blueprint, current_app, jsonify, request, session

from agent_conf import AgentLLMRegistry
from config import LLMConfig, get_llm_config, get_role_llm_config, llm_provider
from llm_client import AdventureError, LLMClient


models_api = Blueprint("models", __name__)
_ROLES = {
    "dm": ("DM", "dm_agent", 0.1, 450),
    "narrator": ("NARRATOR", "narrator", 0.55, 220),
    "npc": ("NPC_SPEAK", "npc_speak", 0.65, 215),
}
_PRESETS = (
    {"id": "ollama_gemma3_27b", "label": "本地 Ollama · Gemma 3 27B", "base_url": "http://127.0.0.1:11434/v1", "model": "gemma3:27b"},
    {"id": "ollama_gemma3_12b", "label": "本地 Ollama · Gemma 3 12B", "base_url": "http://127.0.0.1:11434/v1", "model": "gemma3:12b"},
    {"id": "vllm_gemma3_27b", "label": "本地 vLLM · Gemma 3 27B", "base_url": "http://127.0.0.1:8000/v1", "model": "google/gemma-3-27b-it"},
    {"id": "deepseek_chat", "label": "DeepSeek API (对比基准)", "base_url": "https://api.deepseek.com", "model": "deepseek-chat"},
)
_LOCAL_URLS = {
    f"http://{host}:{port}/v1"
    for host in ("localhost", "127.0.0.1", "[::1]")
    for port in (8000, 11434)
}


def _text(value, label, limit, *, empty=False):
    if not isinstance(value, str):
        raise ValueError(f"{label}格式无效。")
    value = value.strip()
    if len(value) > limit or (not value and not empty) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(f"{label}格式无效。")
    return value


def _endpoint(value):
    value = _text(value, "模型端点", 512)
    try:
        parts = urlsplit(value)
        port = parts.port
    except ValueError:
        raise ValueError("模型端点须为 HTTP(S) 基础地址。") from None
    if (
        parts.scheme not in {"http", "https"}
        or not re.fullmatch(r"(?:[a-zA-Z0-9.-]+|\[[0-9a-fA-F:]+\])(?::[0-9]+)?", parts.netloc)
        or not re.fullmatch(r"[a-zA-Z0-9._~/-]*", parts.path)
        or set(parts.path.split("/")).intersection({".", ".."})
        or "?" in value or "#" in value
        or port == 0
    ):
        raise ValueError("模型端点须为 HTTP(S) 基础地址。")
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


@dataclass(frozen=True)
class RuntimeConfig:
    narrator_mode: str
    roles: Mapping[str, LLMConfig]
    allowed_urls: frozenset
    configured: bool = False

    @classmethod
    def defaults(cls):
        shared = get_llm_config()
        routes = {role: get_role_llm_config(prefix, shared) for role, (prefix, _, _, _) in _ROLES.items()}
        allowed = {route.base_url for route in routes.values()}
        allowed.update(os.environ.get("AIDND_MODEL_ALLOWED_URLS", "").split(","))
        allowed.update({shared.base_url, "https://api.deepseek.com", "https://api.deepseek.com/v1"})
        return cls("template", MappingProxyType(routes), frozenset({
            _endpoint(url) for url in allowed if url.strip()
        } | _LOCAL_URLS))

    def endpoint(self, value):
        endpoint = _endpoint(value)
        if endpoint not in self.allowed_urls:
            raise ValueError("模型端点未列入服务端的允许列表。")
        return endpoint

    def with_override(self, payload):
        if not isinstance(payload, dict) or set(payload) - {"narrator_mode", "roles"}:
            raise ValueError("模型配置格式无效。")
        mode = payload.get("narrator_mode", self.narrator_mode)
        if mode not in ("template", "llm"):
            raise ValueError("旁白模式无效。")
        patches = payload.get("roles", {})
        if not isinstance(patches, dict) or set(patches) - set(_ROLES):
            raise ValueError("模型角色无效。")
        roles = dict(self.roles)
        for name, patch in patches.items():
            roles[name] = self._patch_role(roles[name], patch)
        return replace(self, narrator_mode=mode, roles=MappingProxyType(roles), configured=True)

    def _patch_role(self, route, patch):
        fields = {"base_url", "api_key", "model", "provider", "temperature", "max_tokens"}
        if not isinstance(patch, dict) or set(patch) - fields:
            raise ValueError("角色模型配置无效。")
        endpoint = self.endpoint(patch.get("base_url", route.base_url))
        same_endpoint = endpoint == _endpoint(route.base_url)
        model = patch.get("model", route.model_default if same_endpoint else None)
        model = _text(model, "模型名称", 256)
        provider = patch.get("provider", route.provider if same_endpoint else None)
        if provider not in (None, "openai_compat", "openai", "deepseek", "ollama"):
            raise ValueError("模型服务类型无效。")
        if provider == "openai_compat":
            provider = None
        key = patch.get("api_key", route.api_key if same_endpoint else None)
        if key is not None:
            key = _text(key, "密钥", 4096, empty=True) or None
        temperature = patch.get("temperature", route.temperature)
        if temperature is not None and (type(temperature) not in (float, int) or not 0 <= temperature <= 2):
            raise ValueError("模型温度须介于 0 和 2。")
        max_tokens = patch.get("max_tokens", route.max_tokens)
        if max_tokens is not None and (type(max_tokens) is not int or not 1 <= max_tokens <= 8192):
            raise ValueError("模型输出上限须介于 1 和 8192。")
        return replace(route, base_url=endpoint, model_default=model, api_key=key,
                       provider=llm_provider(endpoint, provider), temperature=temperature,
                       max_tokens=max_tokens, allow_keyless=True)

    def registry(self, base_registry):
        if not self.configured:
            return base_registry
        routes = {_ROLES[name][1]: route for name, route in self.roles.items()}
        return AgentLLMRegistry(base_registry.client, routes=routes)

    def public_dict(self):
        roles = {}
        for name, route in self.roles.items():
            _, _, temperature, max_tokens = _ROLES[name]
            roles[name] = {
                "provider": "openai_compat",
                "base_url": _endpoint(route.base_url),
                "model": route.model_default,
                "temperature": route.temperature if route.temperature is not None else temperature,
                "max_tokens": route.max_tokens if route.max_tokens is not None else max_tokens,
                "has_api_key": bool(route.api_key),
            }
        return {"narrator_mode": self.narrator_mode, "roles": roles, "presets": _PRESETS}

    def probe_route(self, payload):
        if not isinstance(payload, dict) or set(payload) - {"base_url", "model", "api_key"}:
            raise ValueError("连通性测试参数无效。")
        endpoint = self.endpoint(payload.get("base_url"))
        model = _text(payload.get("model"), "模型名称", 256)
        key = _text(payload.get("api_key", ""), "密钥", 4096, empty=True)
        providers = [route for route in self.roles.values() if _endpoint(route.base_url) == endpoint]
        matching_models = [route for route in providers if route.model_default == model]
        if not key:
            keys = {route.api_key for route in (matching_models or providers) if route.api_key}
            if len(keys) == 1:
                key = keys.pop()
        kinds = {route.provider for route in (matching_models or providers)}
        provider = llm_provider(endpoint, next(iter(kinds)) if len(kinds) == 1 else None)
        return LLMConfig(endpoint, key or None, model, 6, provider, allow_keyless=True)


class _RuntimeStore:
    def __init__(self):
        self.settings = {}
        self.lock = Lock()


def _store():
    return current_app.extensions.setdefault("aidnd_model_routes", _RuntimeStore())


def current_runtime():
    store = _store()
    with store.lock:
        current = store.settings.get(session.get("model_runtime_id"))
    return current if current is not None else RuntimeConfig.defaults()


@models_api.after_request
def _private_response(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@models_api.route("/api/models/config", methods=["GET", "POST"])
def model_config():
    try:
        if request.method == "GET":
            return jsonify(current_runtime().public_dict())
        store = _store()
        with store.lock:
            identifier = session.get("model_runtime_id")
            baseline = store.settings.get(identifier) or RuntimeConfig.defaults()
            updated = baseline.with_override(request.get_json(silent=True))
            if identifier is None:
                identifier = uuid4().hex
                session["model_runtime_id"] = identifier
            store.settings[identifier] = updated
        return jsonify(updated.public_dict())
    except ValueError as exc:
        return jsonify(error=str(exc)), 400


@models_api.post("/api/models/probe")
def probe_model():
    try:
        route = current_runtime().probe_route(request.get_json(silent=True))
        started = monotonic()
        client = LLMClient(config=route, max_retries=0, direct_transport=True)
        try:
            reply = client.call([{"role": "user", "content": "请只回复：收到。"}], max_tokens=24, temperature=0)
            elapsed = round((monotonic() - started) * 1000)
            models = client.list_models()
        finally:
            client.close()
        return jsonify(ok=True, latency_ms=elapsed, available_models=models[:50], reply_preview=reply.strip()[:200])
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc))
    except AdventureError as exc:
        return jsonify(ok=False, error=str(exc))
