from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

import llm_client
import model_runtime
from agent_conf import AgentLLMRegistry


OLLAMA = "http://127.0.0.1:11434/v1"
DEEPSEEK = "https://api.deepseek.com"
AUTH = {"X-Debug-Token": "test-debug-token"}


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("AIDND_DEBUG_TOKEN", AUTH["X-Debug-Token"])
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-dm-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", DEEPSEEK)
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    for family in ("OLLAMA", "VLLM"):
        for suffix in ("BASE_URL", "API_KEY"):
            monkeypatch.delenv(f"AIDND_{family}_{suffix}", raising=False)
    for role in ("DM", "NARRATOR", "NPC_SPEAK"):
        for suffix in ("BASE_URL", "API_KEY", "PROVIDER", "MODEL_NAME"):
            monkeypatch.delenv(f"{role}_{suffix}", raising=False)
    app = Flask(__name__)
    app.secret_key = "test-session-secret"
    app.register_blueprint(model_runtime.models_api)
    return app


def test_debug_auth_legacy_fallback_and_disabled_routes(app, monkeypatch):
    browser = app.test_client()
    assert browser.get("/api/models/config").status_code == 404
    assert browser.post("/api/models/config", json={}).status_code == 404
    assert browser.get("/api/dev/models").status_code == 401
    assert browser.post("/api/models/probe", json={"preset_id": "deepseek_chat"}).status_code == 401
    wrong = {"X-Debug-Token": "wrong"}
    assert browser.get("/api/models/config", headers=wrong).status_code == 401
    assert browser.get("/api/dev/models", headers=wrong).status_code == 401
    assert browser.get("/api/models/config", headers=AUTH).json["roles"]["dm"]["preset_id"] == "deepseek_chat"
    monkeypatch.delenv("AIDND_DEBUG_TOKEN")
    assert browser.get("/api/dev/models", headers=AUTH).status_code == 404
    assert browser.post("/api/models/probe", headers=AUTH, json={"preset_id": "deepseek_chat"}).status_code == 404


def test_runtime_presets_are_private_and_keep_credentials_at_their_endpoint(app, monkeypatch):
    monkeypatch.setenv("NPC_SPEAK_BASE_URL", "http://127.0.0.1:11998/v1")
    monkeypatch.setenv("NPC_SPEAK_PROVIDER", "ollama")
    monkeypatch.setenv("NPC_SPEAK_MODEL_NAME", "gemma3:27b")
    browser = app.test_client()
    original = browser.get("/api/dev/models", headers=AUTH).json
    assert original["roles"]["npc"]["preset_id"] == "server_npc"
    response = browser.post("/api/dev/models", headers=AUTH, json={
        "narrator_mode": "llm",
        "roles": {"dm": {"preset_id": "server_npc"}, "npc": {"preset_id": "deepseek_chat"}},
    })
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    body = response.get_data(as_text=True)
    assert all(hidden not in body for hidden in ("test-dm-key", "base_url", "127.0.0.1", "api.deepseek.com"))
    assert response.json["roles"]["dm"] == {"preset_id": "server_npc", "model": "gemma3:27b"}
    assert all(preset["id"] == preset["preset_id"] for preset in response.json["presets"])
    with browser.session_transaction() as cookie:
        assert list(cookie) == ["model_runtime_id"]
        runtime_id = cookie["model_runtime_id"]
    runtime = app.extensions["aidnd_model_routes"].settings[runtime_id]
    assert runtime.configured and runtime.narrator_mode == "llm"
    constructor = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)
    registry = runtime.registry(AgentLLMRegistry())
    dm, model = registry.get_agent_runtime("dm_agent")
    assert dm._options(model, {}) == {"model": "gemma3:27b", "extra_body": {"reasoning_effort": "none"}}
    assert constructor.call_args.kwargs["base_url"] == "http://127.0.0.1:11998/v1"
    assert constructor.call_args.kwargs["api_key"] == "local"
    registry.get_agent_runtime("npc_speak")
    assert constructor.call_args.kwargs["api_key"] == "test-dm-key"
    assert app.test_client().get("/api/dev/models", headers=AUTH).json == original


def test_replay_model_override_is_preset_only_and_leaves_session_snapshot_unchanged(app):
    browser = app.test_client()
    browser.post("/api/dev/models", headers=AUTH, json={"narrator_mode": "template"})
    with browser.session_transaction() as cookie:
        runtime_id = cookie["model_runtime_id"]
    runtime = app.extensions["aidnd_model_routes"].settings[runtime_id]
    changed = runtime.with_override({"narrator_mode": "llm", "roles": {
        "narrator": {"preset_id": "ollama_gemma4_e2b"},
    }})
    scripted = Mock()
    assert changed.registry(AgentLLMRegistry(scripted)).get_agent_runtime("narrator") == (scripted, "gemma4:e2b")
    assert browser.get("/api/dev/models", headers=AUTH).json["roles"]["narrator"]["model"] == "deepseek-chat"
    assert runtime.narrator_mode == "template"
    with pytest.raises(ValueError, match="预设 ID"):
        runtime.with_override({"roles": {"dm": {"api_key": "supplied"}}})


def test_gemma4_26b_replay_uses_the_managed_ollama_endpoint(app, monkeypatch):
    endpoint = "http://gemma-box:11111/v1"
    monkeypatch.setenv("AIDND_OLLAMA_BASE_URL", endpoint)
    browser = app.test_client()
    original = browser.get("/api/dev/models", headers=AUTH)
    catalog = original.json
    preset = next(item for item in catalog["presets"] if item["preset_id"] == "ollama_gemma4_26b")
    assert preset["model"] == "gemma4:26b" and endpoint not in original.get_data(as_text=True)

    runtime = model_runtime.RuntimeConfig.defaults()
    changed = runtime.with_override({"roles": {"npc": {"preset_id": "ollama_gemma4_26b"}}})
    assert changed.roles["npc"].base_url == endpoint
    assert changed.roles["npc"].model_default == "gemma4:26b"
    assert changed.roles["dm"] == runtime.roles["dm"]
    assert browser.get("/api/dev/models", headers=AUTH).json == catalog


def test_hybrid_profile_applies_both_managed_routes_to_one_browser(app, monkeypatch):
    endpoint = "http://gemma-box:11111/v1"
    monkeypatch.setenv("AIDND_OLLAMA_BASE_URL", endpoint)
    browser = app.test_client()
    url = "/api/dev/models"
    original = browser.get(url, headers=AUTH).json
    profile_id = "ollama_gemma_hybrid"
    bindings = {
        "dm": {"preset_id": "ollama_gemma3_27b", "model": "gemma3:27b"},
        "npc": {"preset_id": "ollama_gemma4_26b", "model": "gemma4:26b"},
    }
    profile = next(entry for entry in original["profiles"] if entry["id"] == profile_id)
    assert profile["roles"] == bindings
    initial = browser.post(url, headers=AUTH, json={"narrator_mode": "llm"}).json

    for invalid in (None, [], "unknown"):
        assert browser.post(url, headers=AUTH, json={"profile_id": invalid}).status_code == 400
    assert browser.post(url, headers=AUTH, json={"profile_id": profile_id, "roles": {}}).status_code == 400
    assert browser.get(url, headers=AUTH).json == initial

    updated = browser.post(url, headers=AUTH, json={"profile_id": profile_id})
    assert updated.status_code == 200
    assert updated.json["roles"] == {**bindings, "narrator": initial["roles"]["narrator"]}
    assert updated.json["narrator_mode"] == "llm"
    assert browser.get(url, headers=AUTH).json == updated.json
    assert app.test_client().get(url, headers=AUTH).json == original
    legacy = browser.get("/api/models/config", headers=AUTH).json
    assert legacy["profiles"] == original["profiles"]
    assert legacy["roles"]["npc"]["base_url"] == "preset:ollama_gemma4_26b"
    assert endpoint not in updated.get_data(as_text=True)

    with browser.session_transaction() as cookie:
        runtime_id = cookie["model_runtime_id"]
    runtime = app.extensions["aidnd_model_routes"].settings[runtime_id]
    registry = runtime.registry(AgentLLMRegistry())
    monkeypatch.setattr(llm_client, "OpenAI", Mock())
    for agent, role in (("dm_agent", "dm"), ("npc_speak", "npc")):
        client, model = registry.get_agent_runtime(agent)
        assert client.base_url == endpoint and client.provider == "ollama"
        assert client._options(model, {}) == {
            "model": bindings[role]["model"], "extra_body": {"reasoning_effort": "none"},
        }


def test_probe_and_config_reject_raw_routes_and_keep_paid_probe_behind_auth(app, monkeypatch):
    lan = "http://gemma-box:11111/v1"
    monkeypatch.setenv("AIDND_OLLAMA_BASE_URL", lan)
    observer = Mock()
    monkeypatch.setattr(model_runtime, "LLMClient", observer)
    observer.return_value.call.return_value = "收到。"
    observer.return_value.list_models.return_value = ["gemma3:27b"]
    browser = app.test_client()

    assert browser.post("/api/models/probe", json={"preset_id": "deepseek_chat"}).status_code == 401
    for raw in ({"base_url": lan, "model": "gemma3:27b"}, {"preset_id": "deepseek_chat", "api_key": "raw"}):
        assert browser.post("/api/models/probe", json=raw, headers=AUTH).status_code == 400
        assert browser.post("/api/dev/models", json={"roles": {"dm": raw}}, headers=AUTH).status_code == 400
    observer.assert_not_called()

    response = browser.post("/api/models/probe", json={"preset_id": "ollama_gemma3_27b"}, headers=AUTH)
    assert response.json["ok"] is True and response.json["reply_preview"] == "收到。"
    route = observer.call_args.kwargs["config"]
    assert route.base_url == lan and route.api_key is None and route.allow_keyless and route.provider == "ollama"
    assert observer.call_args.kwargs["direct_transport"] is True
    observer.return_value.close.assert_called_once()
    browser.post("/api/models/probe", json={"preset_id": "deepseek_chat"}, headers=AUTH)
    assert observer.call_args.kwargs["config"].api_key == "test-dm-key"


def test_legacy_panel_round_trips_references_without_connecting_to_caller_addresses(app, monkeypatch):
    endpoint = "http://gemma-box:11998/v1"
    monkeypatch.setenv("AIDND_OLLAMA_BASE_URL", endpoint)
    observer = Mock()
    monkeypatch.setattr(model_runtime, "LLMClient", observer)
    observer.return_value.call.return_value = "收到。"
    observer.return_value.list_models.return_value = []
    browser = app.test_client()

    initial = browser.get("/api/models/config", headers=AUTH).json
    preset = next(item for item in initial["presets"] if item["id"] == "ollama_gemma4_e2b")
    selection = {"base_url": preset["base_url"], "model": preset["model"]}
    updated = browser.post("/api/models/config", headers=AUTH, json={"roles": {"npc": selection}})
    assert updated.json["roles"]["npc"]["provider"] == "ollama"
    assert updated.json["roles"]["npc"]["base_url"] == "preset:ollama_gemma4_e2b"
    assert endpoint not in updated.get_data(as_text=True)
    for invalid in ({**selection, "base_url": endpoint}, {**selection, "model": "other"}, {**selection, "api_key": "raw"}):
        assert browser.post("/api/models/config", headers=AUTH, json={"roles": {"npc": invalid}}).status_code == 400
        assert browser.post("/api/models/probe", headers=AUTH, json=invalid).status_code == 400
    observer.assert_not_called()

    assert browser.post("/api/models/probe", headers=AUTH, json=selection).json["ok"]
    assert observer.call_args.kwargs["config"].base_url == endpoint
    assert observer.call_args.kwargs["config"].provider == "ollama"


def test_probe_rate_limit_is_shared_across_browsers(app, monkeypatch):
    monkeypatch.setattr(model_runtime, "_PROBE_LIMIT", 1)
    observer = Mock()
    monkeypatch.setattr(model_runtime, "LLMClient", observer)
    observer.return_value.call.return_value = "收到。"
    observer.return_value.list_models.return_value = []
    payload = {"preset_id": "deepseek_chat"}
    assert app.test_client().post("/api/models/probe", json=payload, headers=AUTH).json["ok"]
    second = app.test_client().post("/api/models/probe", json=payload, headers=AUTH)
    assert second.status_code == 429 and int(second.headers["Retry-After"]) > 0
    observer.assert_called_once()


def test_runtime_store_evicts_least_recently_used_browser(app, monkeypatch):
    monkeypatch.setattr(model_runtime, "_SESSION_LIMIT", 2)
    one, two, three = [app.test_client() for _ in range(3)]
    for browser in (one, two):
        browser.post("/api/dev/models", headers=AUTH, json={"narrator_mode": "llm"})
    assert one.get("/api/dev/models", headers=AUTH).json["narrator_mode"] == "llm"
    three.post("/api/dev/models", headers=AUTH, json={"narrator_mode": "llm"})
    assert two.get("/api/dev/models", headers=AUTH).json["narrator_mode"] == "template"
    assert one.get("/api/dev/models", headers=AUTH).json["narrator_mode"] == "llm"
    assert len(app.extensions["aidnd_model_routes"].settings) == 2


def test_compatible_provider_retries_only_rejected_json_parameter(app, monkeypatch):
    constructor = Mock()
    transport = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)
    monkeypatch.setattr(llm_client, "DefaultHttpxClient", transport)
    route = model_runtime.RuntimeConfig.defaults().probe_route({"preset_id": "ollama_gemma3_27b"})
    assert route.base_url == OLLAMA
    client = llm_client.LLMClient(config=route, direct_transport=True)
    reply = SimpleNamespace(choices=[SimpleNamespace(
        finish_reason="stop", message=SimpleNamespace(content='{"action":"look"}'),
    )])
    request = constructor.return_value.chat.completions.create
    response = Mock(status_code=400, headers={}, request=Mock(headers={}), history=[], next_request=None)
    request.side_effect = [llm_client.BadRequestError(
        "Unsupported response_format", response=response, body={"param": "response_format"},
    ), reply]
    assert client.call([], response_format={"type": "json_object"}) == '{"action":"look"}'
    transport.assert_called_once_with(follow_redirects=False, trust_env=False)
    assert "response_format" in request.call_args_list[0].kwargs
    assert "response_format" not in request.call_args_list[1].kwargs
    assert request.call_args_list[1].kwargs["extra_body"] == {"reasoning_effort": "none"}

    request.reset_mock()
    request.side_effect = llm_client.BadRequestError("Invalid model", response=response, body={})
    with pytest.raises(llm_client.AdventureError):
        client.call([], response_format={"type": "json_object"})
    request.assert_called_once()
