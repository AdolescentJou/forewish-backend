"""工具基础类型定义

统一的工具执行结果和类型别名，所有工具 handler 必须遵循此规范。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Coroutine, Dict, Optional


@dataclass
class ToolResult:
    """统一的工具执行结果

    所有工具 handler 必须返回此类型，Agent Loop 根据字段统一处理。

    Attributes:
        content: 返回给 LLM 的文本内容
        terminal: 是否为终端操作（True 则退出 Agent Loop）
        terminal_data: 终端操作时返回给调用者的数据（非流式模式使用）
        stream_source: 流式终端操作的数据源（如 skill_instance，流式模式使用）
        status_message: 流式模式下的状态提示文本
    """

    content: str
    terminal: bool = False
    terminal_data: Optional[Dict[str, Any]] = None
    stream_source: Optional[Any] = None
    status_message: str = ""


# 工具 handler 统一签名：async def handler(args: dict, context: dict) -> ToolResult
ToolHandler = Callable[[dict, dict], Coroutine[Any, Any, ToolResult]]

