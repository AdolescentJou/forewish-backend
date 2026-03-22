"""google_search 工具 — 联网搜索获取实时信息

封装 app.tools.web_search 中的 google_search，提供统一的 handler。
"""

from __future__ import annotations

from app.tools.web_search import google_search as _google_search_tool

from .base import ToolResult


# ======================================================================
# 工具定义
# ======================================================================

# 直接复用 app.tools.web_search 中的 @tool 定义
definition = _google_search_tool


# ======================================================================
# 工具执行 handler
# ======================================================================


async def handle(args: dict, context: dict) -> ToolResult:
    """执行 google_search 工具"""
    query = args.get("query", "")
    result = await _google_search_tool.ainvoke({"query": query})
    return ToolResult(
        content=str(result),
        status_message=f"正在搜索: {query}...",
    )

