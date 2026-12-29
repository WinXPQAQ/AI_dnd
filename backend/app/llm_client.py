"""Chat completions and incremental prose from the configured model."""
from typing import Any, Iterator, Optional
import os

from openai import (
    APIConnectionError, APIError, APITimeoutError, AuthenticationError, BadRequestError,
    DefaultHttpxClient, OpenAI, RateLimitError, UnprocessableEntityError,
)

from config import LLMConfig, get_llm_config, is_internal, llm_provider, provider_body_defaults


class AdventureError(RuntimeError):
    """An explanation safe to show to players. Never include provider request details."""


class ModelOutputError(AdventureError):
    """The provider answered, but its response cannot be used."""


_DM_ADAPTERS = {}


def register_dm_adapter(name, factory):
    """Trusted startup hook. A factory receives the registry and returns (client, model)."""
    if name not in {"cli_bridge", "company_proxy"} or not callable(factory):
        raise ValueError("invalid DM adapter")
    _DM_ADAPTERS[name] = factory


def dm_runtime(registry):
    strategy = os.getenv("DM_PROVIDER", "openai_compat")
    if strategy in _DM_ADAPTERS:
        return _DM_ADAPTERS[strategy](registry)
    if strategy == "cli_bridge" or strategy == "company_proxy" and not os.getenv("DM_BASE_URL"):
        raise AdventureError("主持人暂时无法接通。")
    return registry.get_agent_runtime("dm_agent")


class LLMClient:
    def __init__(self, *, base_url: Optional[str] = None, api_key: Optional[str] = None,
                 timeout: Optional[float] = None, config: Optional[LLMConfig] = None,
                 max_retries: int = 1, direct_transport: bool = False):
        config = config or get_llm_config()
        self.base_url = base_url or config.base_url
        self.model = config.model_default
        same_endpoint = self.base_url.rstrip("/") == config.base_url.rstrip("/")
        self.provider = config.provider if same_endpoint else llm_provider(self.base_url)
        if self.provider not in {"deepseek", "ollama", "openai"}:
            raise AdventureError("模型服务类型无效。请检查服务端的模型配置。")
        key = api_key or (config.api_key if same_endpoint else None)
        keyless = (same_endpoint and config.allow_keyless) or is_internal(self.base_url)
        if not key and self.provider != "deepseek" and keyless:
            # Local inference servers can ignore the key that the SDK requires.
            key = "local"
        if not key:
            raise AdventureError("模型服务缺少密钥。请检查服务端的模型配置。")
        self.timeout = timeout or config.timeout
        self.temperature = config.temperature
        self.max_tokens = config.max_tokens
        self.supports_json_mode = {}
        self.body_defaults = provider_body_defaults(self.provider)
        transport = DefaultHttpxClient(
            follow_redirects=False, trust_env=not (direct_transport or is_internal(self.base_url)),
        )
        self.client = OpenAI(base_url=self.base_url, api_key=key, http_client=transport,
                             timeout=self.timeout, max_retries=max_retries)

    def _options(self, model: Optional[str], kwargs: dict) -> dict:
        options = {"model": model or self.model, **kwargs}
        if self.temperature is not None:
            options["temperature"] = self.temperature
        if self.max_tokens is not None:
            options["max_tokens"] = self.max_tokens
        defaults = {name: value for name, value in self.body_defaults.items() if name not in options}
        if defaults:
            options["extra_body"] = {**defaults, **options.get("extra_body", {})}
        return options

    @staticmethod
    def _describe(exc: APIError) -> AdventureError:
        if isinstance(exc, AuthenticationError):
            return AdventureError("模型服务未接受当前密钥。请检查服务端的模型配置后重试。")
        if isinstance(exc, RateLimitError):
            return AdventureError("模型服务正在限流，请稍后重试。进度停留在上一回合。")
        if isinstance(exc, (APIConnectionError, APITimeoutError)):
            return AdventureError("未能连接模型服务，请稍后重试。进度停留在上一回合。")
        return AdventureError("模型服务未完成本回合，请稍后重试。进度已保留。")

    def _completion(self, messages, options, budget, phase):
        if budget is None:
            return self.client.chat.completions.create(messages=messages, stream=False, **options)
        # Disable SDK-internal retries only for this call. A JSON fallback costs a second slot.
        client = self.client.with_options(max_retries=0, timeout=budget.timeout(self.timeout))
        with budget.attempt(phase) as attempt:
            response = client.chat.completions.create(messages=messages, stream=False, **options)
            usage = getattr(response, "usage", None)
            for field in ("prompt_tokens", "completion_tokens"):
                count = getattr(usage, field, None)
                if type(count) is int:
                    attempt[field] = count
            return response

    def call(self, messages: list, model: Optional[str] = None, *, budget=None, phase=None, **kwargs: Any) -> str:
        try:
            options = self._options(model, kwargs)
            route = options["model"]
            if self.supports_json_mode.get(route) is False and options.get("response_format") == {"type": "json_object"}:
                del options["response_format"]
            try:
                response = self._completion(messages, options, budget, phase)
                if options.get("response_format") == {"type": "json_object"}:
                    self.supports_json_mode[route] = True
            except (BadRequestError, UnprocessableEntityError) as exc:
                # Some compatible endpoints accept JSON instructions but reject this API parameter.
                complaint = str(exc.message).lower()
                if "response_format" not in options or not (
                    exc.param == "response_format" or "response_format" in complaint or "json mode" in complaint
                ):
                    raise
                if options["response_format"] == {"type": "json_object"}:
                    self.supports_json_mode[route] = False
                del options["response_format"]
                response = self._completion(messages, options, budget, phase)
            choice = response.choices[0] if response.choices else None
            if not choice or choice.finish_reason != "stop" or not choice.message.content:
                raise ModelOutputError("主持人没有完成裁定。请重试本回合。")
            return choice.message.content
        except APIError as exc:
            raise self._describe(exc) from None
        except (AttributeError, TypeError, ValueError):
            raise ModelOutputError("模型服务返回了无法读取的裁定。") from None

    def list_models(self) -> list:
        try:
            return [model.id for model in self.client.models.list().data]
        except (APIError, AttributeError, TypeError, ValueError):
            # The chat endpoint can work even when a compatible server does not implement /models.
            return []

    def close(self) -> None:
        self.client.close()

    def call_stream(self, messages: list, model: Optional[str] = None, **kwargs: Any) -> Iterator[str]:
        try:
            with self.client.chat.completions.create(
                messages=messages, stream=True, **self._options(model, kwargs)
            ) as stream:
                finished = False
                for chunk in stream:
                    if not chunk.choices:
                        continue
                    choice = chunk.choices[0]
                    if choice.delta.content:
                        yield choice.delta.content
                    if choice.finish_reason == "stop":
                        finished = True
                if not finished:
                    raise AdventureError("本回合的文字传输中断，请重试。进度停留在上一回合。")
        except APIError as exc:
            raise self._describe(exc) from None
