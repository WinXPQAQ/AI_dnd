from unittest.mock import Mock

import pytest
from flask import Flask

import llm_client
import model_runtime
from agent_conf import AgentLLMRegistry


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
