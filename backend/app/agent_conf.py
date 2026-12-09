"""Select models per role while sharing a single authenticated client."""
import os
from typing import Optional

from config import get_llm_config
from llm_client import LLMClient


class AgentLLMRegistry:
    def __init__(self, client: Optional[LLMClient] = None):
        self.client = client
        self.default = get_llm_config().model_default

    def get_agent_runtime(self, agent_name: str):
        if self.client is None:
            self.client = LLMClient()
        variable = "NPC_SPEAK_MODEL_NAME" if agent_name == "npc_speak" else "DM_MODEL_NAME"
        return self.client, os.getenv(variable) or self.default
