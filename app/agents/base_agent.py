"""基础 Agent 定义"""

from abc import ABC, abstractmethod
from typing import Dict, Any
from langchain_openai import ChatOpenAI
from app.config import get_settings

class MeituanChatOpenAI(ChatOpenAI):
    def generate(self, prompts, stop=None, run_manager=None, **kwargs):
        # 修复核心：在请求发送前，patch掉底层的create方法，删除max_tokens
        if hasattr(self.client, '_client') and hasattr(self.client._client.chat.completions, 'create'):
            original_create = self.client._client.chat.completions.create
            
            def patched_create(*args, **create_kwargs):
                # ✅ 强制删除max_tokens，彻底解决冲突，只保留max_completion_tokens
                if "max_tokens" in create_kwargs:
                    del create_kwargs["max_tokens"]
                return original_create(*args, **create_kwargs)
            
            self.client._client.chat.completions.create = patched_create
        # 调用父类方法，正常执行
        return super().generate(prompts, stop, run_manager, **kwargs)


class BaseAgent(ABC):
    """Agent 基类"""

    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description
        self.settings = get_settings()
        
        # 根据美团 API 文档：
        # - max_tokens: 标准模型使用（如 gpt-4.1），限制 4K
        # - max_completion_tokens: 仅 o1、Ernie-4.5-8k-preview 模型使用
        # 
        # 使用 model_kwargs 可以避免 langchain 自动转换参数
        # 确保只传递 max_tokens，不传递 max_completion_tokens
        self.llm = ChatOpenAI(
            model=self.settings.openai_model,
            api_key=self.settings.openai_api_key,
            base_url=self.settings.openai_api_base,
            temperature=self.settings.openai_temperature,
            # max_tokens=self.settings.openai_max_tokens,
            # 直接在 model_kwargs 中设置，绕过 langchain 的参数转换
            # model_kwargs={
            #     "max_completion_tokens": max(self.settings.openai_max_tokens, 4096) 
            # },
            # 不设置顶层的 max_tokens，避免被转换为 max_completion_tokens
        )

    @abstractmethod
    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """处理状态并返回更新后的状态"""
        pass

    @abstractmethod
    def should_continue(self, state: Dict[str, Any]) -> bool:
        """判断是否应该继续执行"""
        pass
