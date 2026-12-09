"""Configuration for the text adventure's OpenAI-compatible model endpoint."""
import os
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: Optional[str]
    model_default: str
    timeout: float


def get_llm_config() -> LLMConfig:
    # The bundled project once carried settings for different paid providers.
    # Use the player's current process environment rather than reviving those defaults.
    deepseek_key = os.getenv("DEEPSEEK_API_KEY")
    endpoint = os.getenv("DEEPSEEK_BASE_URL") if deepseek_key else os.getenv("LLM_BASE_URL")
    return LLMConfig(
        base_url=endpoint or "https://api.deepseek.com",
        api_key=deepseek_key or os.getenv("LLM_API_KEY"),
        model_default=os.getenv("DEEPSEEK_MODEL") or os.getenv("LLM_MODEL_DEFAULT") or "deepseek-flash",
        timeout=float(os.getenv("LLM_TIMEOUT", "65")),
    )
