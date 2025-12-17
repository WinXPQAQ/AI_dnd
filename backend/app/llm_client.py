"""
LLM 客户端模块 - 使用 OpenAI SDK，支持流式输出

兼容所有 OpenAI API 格式的服务商：
- OpenAI
- DeepSeek
- Anthropic (via proxy)
- Groq
- 等等...
"""
from typing import Any, Dict, Generator, List, Optional

from openai import OpenAI

from config import get_llm_config


class LLMClient:
    """统一的 LLM 客户端，支持同步和流式调用"""

    def __init__(
        self,
        *,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: Optional[int] = None,
    ):
        config = get_llm_config()
        resolved_api_key = api_key or config.api_key
        if not resolved_api_key:
            raise RuntimeError("LLMClient 初始化失败：缺少 API Key。")
        self.base_url = base_url or config.base_url
        self.timeout = timeout or config.timeout
        self.client = OpenAI(
            base_url=self.base_url,
            api_key=resolved_api_key,
            timeout=self.timeout,
        )
        self.config = config

    def call(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        **kwargs
    ) -> str:
        """
        同步调用 LLM，返回完整响应文本
        
        Args:
            messages: OpenAI 格式的消息列表
            model: 模型名称，默认使用配置中的 model_default
            **kwargs: 其他 OpenAI API 参数（如 temperature, max_tokens）
        
        Returns:
            模型生成的文本内容
        """
        model = model or self.config.model_default
        response = self.client.chat.completions.create(
            model=model,
            messages=messages,
            stream=False,
            **kwargs
        )
        return response.choices[0].message.content or ""
    
    def call_stream(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        **kwargs
    ) -> Generator[str, None, None]:
        """
        流式调用 LLM，逐块返回响应文本
        
        Args:
            messages: OpenAI 格式的消息列表
            model: 模型名称
            **kwargs: 其他 OpenAI API 参数
        
        Yields:
            每个 token/chunk 的文本内容
        """
        model = model or self.config.model_default
        stream = self.client.chat.completions.create(
            model=model,
            messages=messages,
            stream=True,
            **kwargs
        )
        for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
    
    def call_with_full_response(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        **kwargs
    ) -> Dict[str, Any]:
        """
        同步调用，返回完整的 API 响应（用于需要 usage 等元数据的场景）
        """
        model = model or self.config.model_default
        response = self.client.chat.completions.create(
            model=model,
            messages=messages,
            stream=False,
            **kwargs
        )
        return {
            "content": response.choices[0].message.content or "",
            "finish_reason": response.choices[0].finish_reason,
            "usage": {
                "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                "completion_tokens": response.usage.completion_tokens if response.usage else 0,
            }
        }


# 便捷方法：获取默认客户端
_default_client: Optional[LLMClient] = None


def get_llm_client() -> LLMClient:
    """获取默认 LLM 客户端（延迟初始化）"""
    global _default_client
    if _default_client is None:
        _default_client = LLMClient()
    return _default_client
