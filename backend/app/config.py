"""
LLM 配置模块 - 支持通过 .env 文件或环境变量配置

在 backend/app/.env 文件中配置：
    # DeepSeek (默认)
    LLM_BASE_URL=https://www.sophnet.com/api/open-apis/v1
    LLM_API_KEY=your-api-key
    
    # OpenAI
    LLM_BASE_URL=https://api.openai.com/v1
    LLM_API_KEY=sk-xxx
    LLM_MODEL_DEFAULT=gpt-4o
"""
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

# 自动加载 .env 文件
from dotenv import load_dotenv

# 尝试从多个位置加载 .env 文件
_env_paths = [
    Path(__file__).parent / ".env",           # backend/app/.env
    Path(__file__).parent.parent / ".env",    # backend/.env
    Path(__file__).parent.parent.parent / ".env",  # 项目根目录/.env
]
for _env_path in _env_paths:
    if _env_path.exists():
        load_dotenv(_env_path)
        break


@dataclass
class LLMConfig:
    """LLM 服务配置"""
    
    # API 端点和密钥
    base_url: str = os.getenv(
        "LLM_BASE_URL",
        "https://www.sophnet.com/api/open-apis/v1"
    )
    api_key: Optional[str] = os.getenv("LLM_API_KEY") or os.getenv("SOPHNET_API_KEY")
    volce_base_url: str = os.getenv(
        "VOLCEENGINE_BASE_URL",
        "https://ark.cn-beijing.volces.com/api/v3"
    )
    volce_api_key: Optional[str] = os.getenv("VOLCEENGINE_API_KEY")
    
    # 模型名称
    model_default: str = os.getenv("LLM_MODEL_DEFAULT", "DeepSeek-V3.2")
    model_fast: str = os.getenv("LLM_MODEL_FAST", "DeepSeek-V3.2-Fast")
    model_reasoning: str = os.getenv("LLM_MODEL_REASONING", "DeepSeek-R1")
    
    # 超时设置
    timeout: int = int(os.getenv("LLM_TIMEOUT", "120"))
    
    # 流式输出
    streaming_enabled: bool = os.getenv("LLM_STREAMING", "true").lower() == "true"
    
    def __post_init__(self):
        if not self.api_key and not self.volce_api_key:
            raise RuntimeError(
                "未找到 API Key，请设置环境变量 LLM_API_KEY/SOPHNET_API_KEY 或 VOLCEENGINE_API_KEY"
            )


# 全局配置单例
_config: Optional[LLMConfig] = None


def get_llm_config() -> LLMConfig:
    """获取 LLM 配置（延迟初始化）"""
    global _config
    if _config is None:
        _config = LLMConfig()
    return _config
