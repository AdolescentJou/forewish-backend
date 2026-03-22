"""list_skill_files 工具 — 列出技能目录下的所有文件

帮助 LLM 了解技能的组成结构。
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict

from langchain_core.tools import tool

from .base import ToolResult
from .skill_registry import SkillInfo


# ======================================================================
# 工具定义（给 LLM schema，用于 bind_tools）
# ======================================================================


@tool
def list_skill_files(skill_name: str) -> str:
    """列出指定技能目录下的所有文件（含子目录），了解技能的组成结构。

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
    """执行 list_skill_files 工具"""
    skill_name = args.get("skill_name", "")

    if skill_name not in registry:
        return ToolResult(
            content=f"错误：技能 '{skill_name}' 不存在",
            status_message=f"正在查看技能 [{skill_name}] 的文件列表...",
        )

    info = registry[skill_name]

    def _list_dir(dir_path: Path, prefix: str = "") -> list:
        entries = []
        for f in sorted(dir_path.iterdir()):
            if f.name.startswith("__"):
                continue
            rel = f"{prefix}{f.name}"
            if f.is_dir():
                entries.append(f"  - {rel}/")
                entries.extend(_list_dir(f, prefix=f"{rel}/"))
            else:
                entries.append(f"  - {rel}")
        return entries

    files = _list_dir(info.dir_path)
    content = (
        f"技能 {skill_name} 的文件:\n" + "\n".join(files)
        if files
        else f"技能 {skill_name} 的目录为空"
    )
    return ToolResult(
        content=content,
        status_message=f"正在查看技能 [{skill_name}] 的文件列表...",
    )

