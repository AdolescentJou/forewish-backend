"""execute_skill 工具 — 执行指定技能的脚本

通过 stream_source 返回技能实例，由 Agent Loop 统一处理执行/流式。
"""

from __future__ import annotations

from typing import Dict

from langchain_core.tools import tool

from .base import ToolResult
from .skill_registry import SkillInfo


# ======================================================================
# 工具定义（给 LLM schema，用于 bind_tools）
# ======================================================================


@tool
def execute_skill(skill_name: str, background: bool = False) -> str:
    """执行指定技能的脚本。

    注意：
    - 请确保已通过 read_skill_doc 了解技能详情后再执行
    - 仅当技能有可执行脚本时才能调用
    - 用户的对话消息会自动传递给技能

    Args:
        skill_name: 技能名称（如 exam_generation, pdf）
        background: 是否在后台执行。设为 True 时技能将在后台运行，
            不阻塞后续步骤，完成后结果会自动通知。
            适合多步骤场景中需要较长时间执行的技能。
    """
    return ""


# ======================================================================
# 工具执行 handler
# ======================================================================


async def handle(
    args: dict, context: dict, *, registry: Dict[str, SkillInfo]
) -> ToolResult:
    """执行 execute_skill 工具"""
    skill_name = args.get("skill_name", "")
    info = registry.get(skill_name)

    if not info:
        return ToolResult(
            content=f"错误：技能 '{skill_name}' 不存在",
            status_message=f"正在执行技能 [{skill_name}]...",
        )

    if not info.has_executable or not info.skill_instance:
        return ToolResult(
            content=(
                f"错误：技能 '{skill_name}' 没有可执行脚本，"
                f"请根据 SKILL.md 的内容直接回复用户。"
            ),
            status_message=f"正在执行技能 [{skill_name}]...",
        )

    # 返回终端结果，stream_source 供 Agent Loop 统一处理执行/流式
    return ToolResult(
        content="",
        terminal=True,
        stream_source=info.skill_instance,
        status_message=f"正在执行技能 [{skill_name}]...",
    )

