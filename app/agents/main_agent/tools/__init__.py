"""MainAgent 工具包

每个工具独立一个文件，包含：
- definition: @tool 装饰的函数（给 LLM schema / bind_tools 用）
- handle: async handler 函数（实际执行逻辑，返回 ToolResult）

本模块提供聚合函数，供 Agent 统一调用：
- build_tool_definitions(): 构建工具定义列表
- build_tool_handlers(): 构建工具执行处理器映射
"""

from __future__ import annotations

from functools import partial
from typing import Dict

from .base import ToolResult, ToolHandler
from .skill_registry import (
    SkillInfo,
    ScriptSkillAdapter,
    discover_skills,
    extract_brief,
    build_skill_briefs,
)

from . import (
    read_skill_doc,
    list_skill_files,
    read_skill_file,
    execute_skill,
    sub_agent_tool,
    google_search_tool,
    task_manage_tool,
)


# ======================================================================
# 聚合：工具定义列表
# ======================================================================


def build_tool_definitions(registry: Dict[str, SkillInfo]) -> list:
    """构建工具定义列表（仅用于 llm.bind_tools()，不含执行逻辑）"""
    return [
        read_skill_doc.read_skill_doc,
        list_skill_files.list_skill_files,
        read_skill_file.read_skill_file,
        execute_skill.execute_skill,
        sub_agent_tool.sub_agent,
        google_search_tool.definition,
        task_manage_tool.task_manage,
    ]


# ======================================================================
# 聚合：工具执行处理器映射
# ======================================================================


def build_tool_handlers(
    registry: Dict[str, SkillInfo],
) -> Dict[str, ToolHandler]:
    """构建工具执行处理器映射

    每个 handler 签名统一：
        async def handler(args: dict, context: dict) -> ToolResult

    需要 registry 的工具通过 partial 注入依赖。

    Returns:
        {tool_name: handler_function} 映射
    """

    # 需要 registry 的工具，通过 partial 绑定
    def _bind_registry(handle_fn):
        """将 registry 绑定到需要它的 handler"""
        async def wrapper(args: dict, context: dict) -> ToolResult:
            return await handle_fn(args, context, registry=registry)
        return wrapper

    return {
        "read_skill_doc": _bind_registry(read_skill_doc.handle),
        "list_skill_files": _bind_registry(list_skill_files.handle),
        "read_skill_file": _bind_registry(read_skill_file.handle),
        "execute_skill": _bind_registry(execute_skill.handle),
        "sub_agent": sub_agent_tool.handle,
        "google_search": google_search_tool.handle,
        "task_manage": task_manage_tool.handle,
    }


__all__ = [
    # 基础类型
    "ToolResult",
    "ToolHandler",
    # 技能注册
    "SkillInfo",
    "ScriptSkillAdapter",
    "discover_skills",
    "extract_brief",
    "build_skill_briefs",
    # 聚合函数
    "build_tool_definitions",
    "build_tool_handlers",
]

