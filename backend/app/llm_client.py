"""Chat completions and incremental prose from the configured model."""
from typing import Any, Iterator, Optional
from urllib.parse import urlparse

from openai import APIConnectionError, APIError, APITimeoutError, AuthenticationError, OpenAI, RateLimitError

from config import get_llm_config


class AdventureError(RuntimeError):
    """An explanation safe to show to players. Never include provider request details."""


class LLMClient:
    def __init__(self, *, base_url: Optional[str] = None, api_key: Optional[str] = None,
                 timeout: Optional[float] = None):
        config = get_llm_config()
        self.base_url = base_url or config.base_url
        self.model = config.model_default
        key = api_key or config.api_key
        if not key:
            raise AdventureError("启动游戏服务的终端缺少 DEEPSEEK_API_KEY。设置后重试本回合。")
        self.client = OpenAI(base_url=self.base_url, api_key=key,
                             timeout=timeout or config.timeout, max_retries=1)

    def _options(self, model: Optional[str], kwargs: dict) -> dict:
        options = {"model": model or self.model, **kwargs}
        if urlparse(self.base_url).hostname == "api.deepseek.com":
            options["extra_body"] = {"thinking": {"type": "disabled"}, **options.get("extra_body", {})}
        return options

    @staticmethod
    def _describe(exc: APIError) -> AdventureError:
        if isinstance(exc, AuthenticationError):
            return AdventureError("模型服务未接受当前密钥。请检查 DEEPSEEK_API_KEY 后重试。")
        if isinstance(exc, RateLimitError):
            return AdventureError("模型服务正在限流，请稍后重试。进度停留在上一回合。")
        if isinstance(exc, (APIConnectionError, APITimeoutError)):
            return AdventureError("未能连接模型服务，请稍后重试。进度停留在上一回合。")
        return AdventureError("模型服务未完成本回合，请稍后重试。进度已保留。")

    def call(self, messages: list, model: Optional[str] = None, **kwargs: Any) -> str:
        try:
            response = self.client.chat.completions.create(
                messages=messages, stream=False, **self._options(model, kwargs))
            choice = response.choices[0] if response.choices else None
            if not choice or choice.finish_reason != "stop" or not choice.message.content:
                raise AdventureError("主持人没有完成裁定。请重试本回合。")
            return choice.message.content
        except APIError as exc:
            raise self._describe(exc) from None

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
