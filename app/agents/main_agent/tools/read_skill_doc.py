"""read_skill_doc 工具 — 读取技能完整文档

让 LLM 在决定是否使用某个技能前，先查看完整的 SKILL.md 文档。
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
def read_skill_doc(skill_name: str) -> str:
    """读取指定技能的完整 SKILL.md 说明文档。
    在决定是否使用某个技能之前，请先调用此工具了解技能的详细信息，
    包括何时应该调用、不应调用、输入输出格式等。

    Args:
        skill_name: 技能名称（如 exam_generation, pdf）
    """
    return ""


# ======================================================================
# 工具执行 handler
# ======================================================================


async def handle(
    args: dict, context: dict, *, registry: Dict[str, SkillInfo]
) -> ToolResult:
    """执行 read_skill_doc 工具"""
    skill_name = args.get("skill_name", "")

    if skill_name not in registry:
        available = ", ".join(registry.keys()) or "无"
        return ToolResult(
            content=f"错误：技能 '{skill_name}' 不存在。可用技能: {available}",
            status_message=f"正在查看技能 [{skill_name}] 的文档...",
        )

    info = registry[skill_name]
    executable_note = (
        "\n\n---\n✅ 此技能包含可执行脚本，可以通过 execute_skill 工具调用执行。"
        if info.has_executable
        else "\n\n---\n📄 此技能没有可执行脚本，请根据文档内容直接回复用户。"
    )
    return ToolResult(
        content=info.full_doc + executable_note,
        status_message=f"正在查看技能 [{skill_name}] 的文档...",
    )

