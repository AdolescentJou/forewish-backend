"""sub_agent 工具 — 启动子 Agent 并行执行独立任务

每个子 Agent 拥有独立的工具（如 google_search），适合并行搜索和独立子任务。
"""

from __future__ import annotations

from langchain_core.tools import tool
from loguru import logger

from .base import ToolResult


# ======================================================================
# 工具定义（给 LLM schema，用于 bind_tools）
# ======================================================================


@tool
def sub_agent(
    tasks: list[dict],
    expected_results: str = "",
    background: bool = False,
) -> str:
    """启动多个子 Agent 并行执行独立任务，任务完成后返回结果。

    使用场景：
    - 需要并行搜索多个不同主题的信息
    - 需要同时处理多个独立子任务以加速整体流程
    - 不关心任务过程，只关心最终结果

    注意：
    - 每个子任务应该是独立的，子 Agent 之间不会共享状态
    - 每个子 Agent 拥有 google_search 联网搜索能力
    - 任务描述要包含足够的上下文信息，子 Agent 才能准确执行

    Args:
        tasks: 子任务列表，每个元素为一个字典，包含:
            - description (str): 任务描述及完成任务所需的上下文信息
        expected_results: 期望返回的结果格式或内容描述，
            帮助子 Agent 理解需要提取什么信息。
            例如："返回每个主题的3个关键要点" 或 "返回JSON格式的对比表格"
        background: 是否在后台执行。设为 True 时任务将在后台运行，
            不阻塞后续步骤，完成后结果会自动通知。
            适合多步骤场景中的独立耗时任务。
    """
    return ""


# ======================================================================
# 工具执行 handler
# ======================================================================


async def handle(args: dict, context: dict) -> ToolResult:
    """执行 sub_agent 工具"""
    # 延迟导入避免循环依赖
    from app.agents.sub_agent import SubAgent

    tasks = args.get("tasks", [])
    expected_results = args.get("expected_results", "")

    # 如果有期望结果描述，附加到每个子任务的描述中
    if expected_results:
        for task in tasks:
            task["description"] = (
                f"{task.get('description', '')}\n\n"
                f"【期望返回的结果】{expected_results}"
            )

    logger.info(f"🚀 启动 {len(tasks)} 个 SubAgent 并行执行")
    sub_result = await SubAgent.execute_tasks_parallel(tasks)
    logger.info("✅ SubAgent 并行任务完成")

    return ToolResult(
        content=sub_result.get("message", "子任务执行完成"),
        status_message=f"正在启动 {len(tasks)} 个子 Agent 并行执行任务...",
    )

