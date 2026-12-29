"""Configuration for the text adventure's OpenAI-compatible model routes."""
import os
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urlsplit


@dataclass(frozen=True)
class LLMConfig:
    base_url: str
    api_key: Optional[str] = field(repr=False)
    model_default: str
    timeout: float
    provider: str
    temperature: Optional[float] = None
    max_tokens: Optional[int] = None
    allow_keyless: bool = False


def is_loopback(base_url: str) -> bool:
    return urlsplit(base_url).hostname in {"localhost", "127.0.0.1", "::1"}


def llm_provider(base_url: str, explicit: Optional[str] = None) -> str:
    if explicit:
        return explicit.strip().lower()
    endpoint = urlsplit(base_url)
    if endpoint.hostname == "api.deepseek.com":
        return "deepseek"
    if is_loopback(base_url) and endpoint.port == 11434:
        return "ollama"
    return "openai"


def provider_body_defaults(provider: str) -> dict:
    if provider == "deepseek":
        return {"thinking": {"type": "disabled"}}
    if provider == "ollama":
        return {"reasoning_effort": "none"}
    return {}


def get_llm_config() -> LLMConfig:
    # The bundled project once carried settings for different paid providers.
    # Use the player's current process environment rather than reviving those defaults.
    deepseek_key = os.getenv("DEEPSEEK_API_KEY")
    endpoint = (
        os.getenv("DEEPSEEK_BASE_URL") if deepseek_key else os.getenv("LLM_BASE_URL")
    ) or "https://api.deepseek.com"
    return LLMConfig(
        base_url=endpoint,
        api_key=deepseek_key or os.getenv("LLM_API_KEY"),
        model_default=os.getenv("DEEPSEEK_MODEL") or os.getenv("LLM_MODEL_DEFAULT") or "deepseek-flash",
        timeout=float(os.getenv("LLM_TIMEOUT", "65")),
        provider=llm_provider(endpoint, None if deepseek_key else os.getenv("LLM_PROVIDER")),
    )


def get_role_llm_config(prefix: str, shared: LLMConfig) -> LLMConfig:
    endpoint = os.getenv(f"{prefix}_BASE_URL") or shared.base_url
    same_endpoint = endpoint.rstrip("/") == shared.base_url.rstrip("/")
    provider = os.getenv(f"{prefix}_PROVIDER")
    if prefix == "DM" and provider in {"openai_compat", "cli_bridge", "company_proxy"}:
        # Transport strategy and wire dialect are independent.
        provider = os.getenv("DM_HTTP_PROVIDER")
    if not provider and same_endpoint:
        provider = shared.provider
    return LLMConfig(
        base_url=endpoint,
        api_key=os.getenv(f"{prefix}_API_KEY") or (shared.api_key if same_endpoint else None),
        model_default=os.getenv(f"{prefix}_MODEL_NAME") or (shared.model_default if same_endpoint else ""),
        timeout=float(os.getenv(f"{prefix}_TIMEOUT") or shared.timeout),
        provider=llm_provider(endpoint, provider),
    )
