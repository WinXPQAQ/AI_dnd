from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from flask import Flask

import llm_client
import model_runtime
from agent_conf import AgentLLMRegistry


OLLAMA = "http://127.0.0.1:11434/v1"
DEEPSEEK = "https://api.deepseek.com"


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-dm-key")
    monkeypatch.setenv("DEEPSEEK_BASE_URL", DEEPSEEK)
    monkeypatch.setenv("DEEPSEEK_MODEL", "deepseek-chat")
    monkeypatch.delenv("AIDND_MODEL_ALLOWED_URLS", raising=False)
    for role in ("DM", "NARRATOR", "NPC_SPEAK"):
        for suffix in ("BASE_URL", "API_KEY", "PROVIDER", "MODEL_NAME"):
            monkeypatch.delenv(f"{role}_{suffix}", raising=False)
    app = Flask(__name__)
    app.secret_key = "test-session-secret"
    app.register_blueprint(model_runtime.models_api)
    return app


def test_runtime_patch_is_private_and_preserves_key_only_at_same_endpoint(app, monkeypatch):
    browser = app.test_client()
    original = browser.get("/api/models/config").json
    assert original["roles"]["dm"]["has_api_key"] is True
    assert original["narrator_mode"] == "template"
    response = browser.post("/api/models/config", json={
        "narrator_mode": "llm",
        "roles": {
            "npc": {"base_url": OLLAMA, "model": "gemma3:27b", "temperature": 0.4, "max_tokens": 130},
            "dm": {"temperature": 0.25},
        },
    })
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert "test-dm-key" not in response.get_data(as_text=True)
    assert response.json["roles"]["npc"]["has_api_key"] is False
    assert response.json["roles"]["dm"]["has_api_key"] is True
    with browser.session_transaction() as cookie:
        assert list(cookie) == ["model_runtime_id"]
        runtime_id = cookie["model_runtime_id"]
    runtime = app.extensions["aidnd_model_routes"].settings[runtime_id]
    assert runtime.configured and runtime.narrator_mode == "llm"
    constructor = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)
    registry = runtime.registry(AgentLLMRegistry())
    npc, model = registry.get_agent_runtime("npc_speak")
    assert model == "gemma3:27b"
    assert npc._options(model, {"temperature": 0.65, "max_tokens": 215}) == {
        "model": "gemma3:27b", "temperature": 0.4, "max_tokens": 130,
        "extra_body": {"reasoning_effort": "none"},
    }
    assert constructor.call_args.kwargs["api_key"] == "local"
    registry.get_agent_runtime("dm_agent")
    assert constructor.call_args.kwargs["api_key"] == "test-dm-key"
    assert app.test_client().get("/api/models/config").json == original


def test_replay_model_override_leaves_session_snapshot_unchanged(app):
    browser = app.test_client()
    browser.post("/api/models/config", json={"narrator_mode": "template"})
    with browser.session_transaction() as cookie:
        runtime_id = cookie["model_runtime_id"]
    runtime = app.extensions["aidnd_model_routes"].settings[runtime_id]
    changed = runtime.with_override({"narrator_mode": "llm", "roles": {
        "narrator": {"base_url": OLLAMA, "model": "new-model"},
    }})
    scripted = Mock()
    assert changed.registry(AgentLLMRegistry(scripted)).get_agent_runtime("narrator") == (scripted, "new-model")
    assert browser.get("/api/models/config").json["roles"]["narrator"]["model"] == "deepseek-chat"
    assert runtime.narrator_mode == "template"


def test_probe_uses_only_allowed_urls_and_same_endpoint_credential(app, monkeypatch):
    lan = "http://gemma-box:8000/v1"
    monkeypatch.setenv("AIDND_MODEL_ALLOWED_URLS", lan)
    observer = Mock()
    monkeypatch.setattr(model_runtime, "LLMClient", observer)
    observer.return_value.call.return_value = "收到。"
    observer.return_value.list_models.return_value = ["gemma3:27b"]
    browser = app.test_client()

    response = browser.post("/api/models/probe", json={"base_url": lan, "model": "gemma3:27b", "api_key": ""})
    assert response.json["ok"] is True and response.json["reply_preview"] == "收到。"
    route = observer.call_args.kwargs["config"]
    assert route.base_url == lan and route.api_key is None and route.allow_keyless
    assert observer.call_args.kwargs["direct_transport"] is True
    observer.return_value.close.assert_called_once()
    browser.post("/api/models/probe", json={"base_url": DEEPSEEK, "model": "deepseek-chat"})
    assert observer.call_args.kwargs["config"].api_key == "test-dm-key"

    observer.reset_mock()
    rejected_probe = browser.post("/api/models/probe", json={"base_url": "http://other-box:8000/v1", "model": "local"})
    rejected_patch = browser.post("/api/models/config", json={"roles": {
        "dm": {"base_url": "http://other-box:8000/v1", "model": "local"},
    }})
    assert rejected_probe.json["ok"] is False and rejected_patch.status_code == 400
    assert browser.get("/api/models/config").json["roles"]["dm"]["base_url"] == DEEPSEEK
    observer.assert_not_called()


def test_compatible_provider_retries_only_rejected_json_parameter(app, monkeypatch):
    constructor = Mock()
    transport = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)
    monkeypatch.setattr(llm_client, "DefaultHttpxClient", transport)
    route = model_runtime.RuntimeConfig.defaults().probe_route({"base_url": OLLAMA, "model": "gemma3:27b"})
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
