from unittest.mock import Mock

import pytest

import llm_client
from agent_conf import AgentLLMRegistry
from llm_client import AdventureError


@pytest.fixture(autouse=True)
def clean_model_environment(monkeypatch):
    for variable in (
        "DEEPSEEK_BASE_URL", "DEEPSEEK_API_KEY", "DEEPSEEK_MODEL", "LLM_BASE_URL",
        "LLM_API_KEY", "LLM_MODEL_DEFAULT", "LLM_PROVIDER", "LLM_TIMEOUT",
    ):
        monkeypatch.delenv(variable, raising=False)
    for role in ("DM", "NPC_SPEAK", "NARRATOR"):
        for suffix in ("BASE_URL", "API_KEY", "MODEL_NAME", "PROVIDER"):
            monkeypatch.delenv(f"{role}_{suffix}", raising=False)


def test_roles_use_their_own_credentials_and_provider_options(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-dm-key")
    monkeypatch.setenv("DM_MODEL_NAME", "dm-model")
    monkeypatch.setenv("NPC_SPEAK_BASE_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("NPC_SPEAK_MODEL_NAME", "gemma4:e2b")
    monkeypatch.setenv("NARRATOR_BASE_URL", "https://compatible.example/v1")
    monkeypatch.setenv("NARRATOR_API_KEY", "test-narrator-key")
    monkeypatch.setenv("NARRATOR_MODEL_NAME", "story-model")
    constructor = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)
    registry = AgentLLMRegistry()

    dm, dm_model = registry.get_agent_runtime("dm_agent")
    npc, npc_model = registry.get_agent_runtime("npc_speak")
    narrator, narrator_model = registry.get_agent_runtime("narrator")

    assert [(call.kwargs["base_url"], call.kwargs["api_key"]) for call in constructor.call_args_list] == [
        ("https://api.deepseek.com", "test-dm-key"),
        ("http://127.0.0.1:11434/v1", "local"),
        ("https://compatible.example/v1", "test-narrator-key"),
    ]
    assert dm._options(dm_model, {}) == {
        "model": "dm-model", "extra_body": {"thinking": {"type": "disabled"}},
    }
    assert npc._options(npc_model, {}) == {
        "model": "gemma4:e2b", "extra_body": {"reasoning_effort": "none"},
    }
    assert narrator._options(narrator_model, {}) == {"model": "story-model"}
    assert registry.get_agent_runtime("npc_speak") == (npc, npc_model)
    assert constructor.call_count == 3


def test_distinct_endpoint_needs_its_own_model_and_credentials(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-private-key")
    monkeypatch.setenv("NPC_SPEAK_BASE_URL", "https://compatible.example/v1")
    constructor = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)

    with pytest.raises(AdventureError, match="缺少模型名称"):
        AgentLLMRegistry().get_agent_runtime("npc_speak")
    monkeypatch.setenv("NPC_SPEAK_MODEL_NAME", "npc-model")
    with pytest.raises(AdventureError, match="缺少密钥"):
        AgentLLMRegistry().get_agent_runtime("npc_speak")
    constructor.assert_not_called()


def test_shared_local_endpoint_and_model_reuse_a_client(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://localhost:8001/v1")
    monkeypatch.setenv("LLM_MODEL_DEFAULT", "local-model")
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    constructor = Mock()
    monkeypatch.setattr(llm_client, "OpenAI", constructor)
    registry = AgentLLMRegistry()

    dm, model = registry.get_agent_runtime("dm_agent")

    assert model == "local-model"
    assert dm._options(model, {})["extra_body"] == {"reasoning_effort": "none"}
    assert registry.get_agent_runtime("npc_speak") == (dm, model)
    assert registry.get_agent_runtime("narrator") == (dm, model)
    constructor.assert_called_once()


def test_injected_client_is_used_for_all_roles(monkeypatch):
    monkeypatch.setenv("DM_MODEL_NAME", "test-dm")
    monkeypatch.setenv("NPC_SPEAK_MODEL_NAME", "test-npc")
    monkeypatch.setenv("NARRATOR_MODEL_NAME", "test-narrator")
    model_client = Mock()
    registry = AgentLLMRegistry(model_client)

    assert registry.get_agent_runtime("dm_agent") == (model_client, "test-dm")
    assert registry.get_agent_runtime("npc_speak") == (model_client, "test-npc")
    assert registry.get_agent_runtime("narrator") == (model_client, "test-narrator")
