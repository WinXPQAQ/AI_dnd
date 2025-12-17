from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

from config import get_llm_config
from llm_client import LLMClient


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    base_url: str
    default_api_key_env: str


@dataclass(frozen=True)
class ModelGroupConfig:
    key: str
    model: str
    provider: str
    api_key_env: Optional[str] = None


_config = get_llm_config()

PROVIDERS: Dict[str, ProviderConfig] = {
    "sophnet": ProviderConfig(
        name="sophnet",
        base_url=os.getenv("SOPHNET_BASE_URL", _config.base_url),
        default_api_key_env=os.getenv("SOPHNET_API_KEY_ENV", "SOPHNET_API_KEY"),
    ),
    "volce": ProviderConfig(
        name="volce",
        base_url=os.getenv("VOLCEENGINE_BASE_URL", getattr(_config, "volce_base_url", "https://ark.cn-beijing.volces.com/api/v3")),
        default_api_key_env=os.getenv("VOLCEENGINE_API_KEY_ENV", "VOLCEENGINE_API_KEY"),
    ),
}

MODEL_GROUPS: Dict[str, ModelGroupConfig] = {
    "dm_default": ModelGroupConfig(
        key="dm_default",
        model=os.getenv("DM_MODEL_NAME", "DeepSeek-V3.2"),
        provider=os.getenv("DM_MODEL_PROVIDER", "volce"),
        api_key_env=os.getenv("DM_MODEL_API_KEY_ENV"),
    ),
    "npc_speak_default": ModelGroupConfig(
        key="npc_speak_default",
        model=os.getenv("NPC_SPEAK_MODEL_NAME", "DeepSeek-V3.2"),
        provider=os.getenv("NPC_SPEAK_MODEL_PROVIDER", "volce"),
        api_key_env=os.getenv("NPC_SPEAK_MODEL_API_KEY_ENV"),
    ),
    "npc_willing_default": ModelGroupConfig(
        key="npc_willing_default",
        model=os.getenv("NPC_WILLING_MODEL_NAME", "DeepSeek-V3.2-Fast"),
        provider=os.getenv("NPC_WILLING_MODEL_PROVIDER", "sophnet"),
        api_key_env=os.getenv("NPC_WILLING_MODEL_API_KEY_ENV"),
    ),
    "npc_create_default": ModelGroupConfig(
        key="npc_create_default",
        model=os.getenv("NPC_CREATE_MODEL_NAME", "DeepSeek-V3.2"),
        provider=os.getenv("NPC_CREATE_MODEL_PROVIDER", "volce"),
        api_key_env=os.getenv("NPC_CREATE_MODEL_API_KEY_ENV"),
    ),
}

AGENT_MODEL_BINDINGS: Dict[str, str] = {
    "dm_agent": os.getenv("AGENT_DM_MODEL_GROUP", "dm_default"),
    "npc_speak": os.getenv("AGENT_NPC_SPEAK_MODEL_GROUP", "npc_speak_default"),
    "npc_willing": os.getenv("AGENT_NPC_WILLING_MODEL_GROUP", "npc_willing_default"),
    "npc_create": os.getenv("AGENT_NPC_CREATE_MODEL_GROUP", "npc_create_default"),
}


class AgentLLMRegistry:
    """根据 agent 配置获取对应的 LLMClient 与模型。"""

    def __init__(self):
        self._clients: Dict[Tuple[str, str], LLMClient] = {}
        self._timeout = _config.timeout

    def _resolve_group(self, agent_name: str) -> ModelGroupConfig:
        group_key = AGENT_MODEL_BINDINGS.get(agent_name)
        if not group_key:
            raise KeyError(f"未配置 agent {agent_name} 对应的模型组。")
        try:
            return MODEL_GROUPS[group_key]
        except KeyError as exc:
            raise KeyError(f"未找到模型组 {group_key}") from exc

    def _resolve_provider(self, provider_name: str) -> ProviderConfig:
        try:
            return PROVIDERS[provider_name]
        except KeyError as exc:
            raise KeyError(f"未配置 provider {provider_name}") from exc

    def get_agent_runtime(self, agent_name: str) -> Tuple[LLMClient, str]:
        spec = self._resolve_group(agent_name)
        provider = self._resolve_provider(spec.provider)
        api_key_env = spec.api_key_env or provider.default_api_key_env
        api_key = os.getenv(api_key_env)
        if not api_key:
            raise RuntimeError(f"Agent {agent_name} 缺少 API Key：请设置环境变量 {api_key_env}")
        cache_key = (provider.base_url, api_key_env)
        client = self._clients.get(cache_key)
        if client is None:
            client = LLMClient(base_url=provider.base_url, api_key=api_key, timeout=self._timeout)
            self._clients[cache_key] = client
        return client, spec.model
