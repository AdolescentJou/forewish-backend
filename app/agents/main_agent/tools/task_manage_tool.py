"""task_manage 工具 — 任务规划与状态管理

用于将用户描述的多任务进行拆分、记录和状态跟踪，避免遗忘待办事项。
任务支持通过 dependencies 声明依赖关系，只有依赖任务完成后才能继续执行。

参考: simple-claude-code/src/tools/task-manage.ts
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, List

from langchain_core.tools import tool
from loguru import logger

from .base import ToolResult


# ======================================================================
# 工具定义（给 LLM schema，用于 bind_tools）
# ======================================================================


@tool
def task_manage(
    action: str,
    create_tasks: list[dict] | None = None,
    update_tasks: list[dict] | None = None,
) -> str:
    """任务规划与状态管理工具。

    当用户描述了多个任务或复杂需求时，使用此工具将任务拆解、记录，
    并在后续执行过程中更新任务状态，确保不遗漏任何待办事项。
    任务可以通过 dependencies 声明依赖关系，只有依赖任务完成后才能继续执行。

    使用场景：
    - 用户提出了包含多个步骤/子任务的复杂需求
    - 需要按顺序或有依赖关系地执行多项任务
    - 需要跟踪多任务的执行进度

    Args:
        action: 操作类型，"create" 创建任务 或 "update" 更新任务状态
        create_tasks: 创建任务时使用，任务列表，每个元素包含:
            - name (str): 任务名称
            - description (str, 可选): 任务详细描述
            - status (str, 可选): 初始状态，pending/in_progress/completed，默认 pending
            - dependencies (list[str], 可选): 依赖的其他任务 ID 列表
        update_tasks: 更新任务时使用，更新列表，每个元素包含:
            - task_id (str): 要更新的任务 ID
            - name (str, 可选): 新的任务名称
            - description (str, 可选): 新的任务描述
            - status (str, 可选): 新的状态，pending/in_progress/completed
    """
    return ""


# ======================================================================
# 工具执行 handler
# ======================================================================


def _generate_task_id() -> str:
    """生成唯一任务 ID"""
    return f"task_{uuid.uuid4().hex[:8]}"


def _format_task_list(tasks: List[Dict[str, Any]]) -> str:
    """格式化任务列表为可读文本"""
    if not tasks:
        return "当前无任务。"

    status_icons = {
        "pending": "⏳",
        "in_progress": "🔄",
        "completed": "✅",
    }

    lines = ["📋 当前任务列表："]
    for t in tasks:
        icon = status_icons.get(t["status"], "❓")
        deps = ""
        if t.get("dependencies"):
            deps = f" (依赖: {', '.join(t['dependencies'])})"
        desc = f" — {t['description']}" if t.get("description") else ""
        lines.append(f"  {icon} [{t['id']}] {t['name']}{desc}{deps}")

    # 统计
    total = len(tasks)
    completed = sum(1 for t in tasks if t["status"] == "completed")
    in_progress = sum(1 for t in tasks if t["status"] == "in_progress")
    pending = sum(1 for t in tasks if t["status"] == "pending")
    lines.append(f"\n  📊 总计: {total} | 已完成: {completed} | 进行中: {in_progress} | 待处理: {pending}")

    return "\n".join(lines)


def _create_tasks(
    task_store: List[Dict[str, Any]], items: List[Dict[str, Any]]
) -> str:
    """批量创建任务"""
    now = datetime.now().isoformat()

    created = []
    for item in items:
        task = {
            "id": _generate_task_id(),
            "name": item.get("name", "").strip(),
            "description": item.get("description", "").strip(),
            "status": item.get("status", "pending"),
            "dependencies": item.get("dependencies", []),
            "created_at": now,
            "updated_at": now,
        }
        task_store.append(task)
        created.append(task["name"])

    logger.info(f"📝 创建了 {len(created)} 个任务: {created}")
    return f"成功创建 {len(created)} 个任务。\n\n{_format_task_list(task_store)}"


def _update_tasks(
    task_store: List[Dict[str, Any]], items: List[Dict[str, Any]]
) -> str:
    """批量更新任务"""
    now = datetime.now().isoformat()
    updated = []

    for item in items:
        task_id = item.get("task_id", "")
        target = next((t for t in task_store if t["id"] == task_id), None)

        if not target:
            return f"错误：任务 '{task_id}' 不存在。\n\n{_format_task_list(task_store)}"

        if "name" in item:
            target["name"] = item["name"].strip()
        if "description" in item:
            target["description"] = item["description"].strip()
        if "status" in item:
            # 检查依赖是否完成
            if item["status"] == "in_progress" and target.get("dependencies"):
                unfinished = [
                    dep_id
                    for dep_id in target["dependencies"]
                    if not any(
                        t["id"] == dep_id and t["status"] == "completed"
                        for t in task_store
                    )
                ]
                if unfinished:
                    return (
                        f"错误：任务 '{target['name']}' 的依赖任务尚未完成: "
                        f"{', '.join(unfinished)}。\n\n{_format_task_list(task_store)}"
                    )
            target["status"] = item["status"]

        target["updated_at"] = now
        updated.append(target["name"])

    logger.info(f"📝 更新了 {len(updated)} 个任务: {updated}")
    return f"成功更新 {len(updated)} 个任务。\n\n{_format_task_list(task_store)}"


async def handle(args: dict, context: dict) -> ToolResult:
    """执行 task_manage 工具

    任务列表存储在 context["_task_store"] 中，跨 Agent Loop 迭代保持状态。
    """
    action = args.get("action", "")

    # 从 context 获取或初始化任务存储
    task_store: List[Dict[str, Any]] = context.setdefault("_task_store", [])

    if action == "create":
        items = args.get("create_tasks", [])
        if not items:
            content = "错误：create 操作需要提供 create_tasks 参数。"
        else:
            content = _create_tasks(task_store, items)

    elif action == "update":
        items = args.get("update_tasks", [])
        if not items:
            content = "错误：update 操作需要提供 update_tasks 参数。"
        else:
            content = _update_tasks(task_store, items)

    else:
        content = f"错误：未知操作 '{action}'，支持的操作: create, update。"

    return ToolResult(
        content=content,
        status_message="正在管理任务列表...",
    )

