"""read_skill_file 工具 — 读取技能目录下的指定文件

可以用来查看技能的实现代码、配置文件、参考文档、辅助脚本等。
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
def read_skill_file(skill_name: str, filename: str) -> str:
    """读取技能目录下的指定文件内容。
    可以用来查看技能的实现代码、配置文件、参考文档、辅助脚本等。

    Args:
        skill_name: 技能名称（如 exam_generation, pdf）
        filename: 文件路径（如 FORMS.md, scripts/generate_exam.py）
    """
    return ""


# ======================================================================
# 工具执行 handler
# ======================================================================


async def handle(
    args: dict, context: dict, *, registry: Dict[str, SkillInfo]
) -> ToolResult:
    """执行 read_skill_file 工具"""
    skill_name = args.get("skill_name", "")
    filename = args.get("filename", "")

    if skill_name not in registry:
        return ToolResult(
            content=f"错误：技能 '{skill_name}' 不存在",
            status_message=f"正在读取文件 [{filename}]...",
        )

    info = registry[skill_name]
    file_path = info.dir_path / filename

    if not file_path.exists():
        return ToolResult(
            content=f"错误：文件 '{filename}' 不存在于技能 {skill_name} 目录中",
            status_message=f"正在读取文件 [{filename}]...",
        )

    if not file_path.is_file():
        return ToolResult(
            content=f"错误：'{filename}' 不是文件",
            status_message=f"正在读取文件 [{filename}]...",
        )

    try:
        file_path.resolve().relative_to(info.dir_path.resolve())
    except ValueError:
        return ToolResult(
            content="错误：不允许访问技能目录之外的文件",
            status_message=f"正在读取文件 [{filename}]...",
        )

    return ToolResult(
        content=file_path.read_text(encoding="utf-8"),
        status_message=f"正在读取文件 [{filename}]...",
    )

