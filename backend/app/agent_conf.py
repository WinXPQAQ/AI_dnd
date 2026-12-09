"""Resolve the server-side model route for each agent role."""
from typing import Optional

from config import get_llm_config, get_role_llm_config
from llm_client import AdventureError, LLMClient


_ROLE_PREFIX = {"dm_agent": "DM", "npc_speak": "NPC_SPEAK", "narrator": "NARRATOR"}


class AgentLLMRegistry:
    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client
        self.shared = get_llm_config()
        self.clients = {}

    def get_agent_runtime(self, agent_name: str):
        route = get_role_llm_config(_ROLE_PREFIX[agent_name], self.shared)
        if self.client is not None:
            return self.client, route.model_default or self.shared.model_default
        if not route.model_default:
            raise AdventureError("独立模型端点缺少模型名称。请检查服务端的角色模型配置。")
        if route not in self.clients:
            self.clients[route] = LLMClient(config=route)
        return self.clients[route], route.model_default
