"""AgentService - MainAgent 服务层

提供 MainAgent 的单例管理和统一接口。
routes.py 通过 get_agent_service() 获取服务实例，调用 MainAgent 处理请求。
"""

from typing import Dict, Any, AsyncGenerator

from loguru import logger

from app.agents.main_agent import MainAgent


class AgentService:
    """Agent 服务 - MainAgent 的薄包装 + 单例管理"""

    def __init__(self):
        logger.info("🚀 初始化 AgentService...")

        # 创建主 Agent（Skills 自动发现并注册）
        self.main_agent = MainAgent()

        logger.info("✅ AgentService 初始化完成\n")

    async def process_message(
        self, message: str, history: list = None, context: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        """处理用户消息

        Args:
            message: 用户消息
            history: 历史消息列表
            context: 额外上下文

        Returns:
            {"response": "...", "saved_file_path": "..."}
        """
        return await self.main_agent.run(
            message=message,
            history=history,
            context=context,
        )

    async def process_message_stream(
        self, message: str, history: list = None, context: Dict[str, Any] = None
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """流式处理用户消息

        Args:
            message: 用户消息
            history: 历史消息列表
            context: 额外上下文

        Yields:
            流式事件字典
        """
        async for chunk in self.main_agent.run_stream(
            message=message,
            history=history,
            context=context,
        ):
            yield chunk


# 全局服务实例
_agent_service = None


def get_agent_service() -> AgentService:
    """获取 AgentService 单例"""
    global _agent_service
    if _agent_service is None:
        _agent_service = AgentService()
    return _agent_service

