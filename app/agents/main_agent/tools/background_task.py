"""后台任务管理器

参考: simple-claude-code/src/tools/background-task.ts

实现机制：
- Agent 在调用工具时可指定 background=True，将耗时任务放到后台执行
- 后台任务以 asyncio.Task 方式并行运行，不阻塞 Agent Loop
- 每轮迭代开始时，检查已完成的后台任务，将结果注入对话上下文
- 当 Agent 准备回复但仍有后台任务运行时，自动等待直到完成或超时
"""

from __future__ import annotations

import asyncio
import uuid
from dataclasses import dataclass, field
from typing import Any, Coroutine, Dict, List, Optional

from loguru import logger


@dataclass
class BackgroundTask:
    """后台任务"""

    id: str
    tool_name: str
    tool_call_id: str
    asyncio_task: asyncio.Task
    result: Optional[str] = None
    error: Optional[str] = None
    is_done: bool = False


class BackgroundTaskManager:
    """后台任务管理器

    管理异步后台任务的生命周期：创建、状态检查、结果收集、超时等待。
    每个 Agent Loop 调用（run / run_stream）应创建独立的 Manager 实例。
    """

    def __init__(self, timeout: int = 300):
        self._tasks: Dict[str, BackgroundTask] = {}
        self._completed: List[BackgroundTask] = []
        self._timeout = timeout

    @staticmethod
    def _generate_task_id() -> str:
        """生成唯一任务 ID"""
        return f"bg_{uuid.uuid4().hex[:6]}"

    def create_task(
        self,
        tool_name: str,
        tool_call_id: str,
        coro: Coroutine[Any, Any, str],
    ) -> str:
        """创建并启动后台任务

        Args:
            tool_name: 工具名称（如 sub_agent, execute_skill）
            tool_call_id: LLM 工具调用 ID（用于消息关联）
            coro: 要在后台执行的协程

        Returns:
            任务 ID
        """
        task_id = self._generate_task_id()

        async def _wrapped():
            """包装协程，捕获结果和异常"""
            try:
                result = await coro
                return result
            except Exception as e:
                logger.error(f"❌ 后台任务 {task_id} ({tool_name}) 执行出错: {e}")
                raise

        asyncio_task = asyncio.create_task(_wrapped())

        bg_task = BackgroundTask(
            id=task_id,
            tool_name=tool_name,
            tool_call_id=tool_call_id,
            asyncio_task=asyncio_task,
        )

        # 任务完成回调
        asyncio_task.add_done_callback(
            lambda t: self._on_task_done(task_id)
        )

        self._tasks[task_id] = bg_task
        logger.info(f"🔄 后台任务已创建: {task_id} ({tool_name})")
        return task_id

    def _on_task_done(self, task_id: str) -> None:
        """任务完成回调"""
        task = self._tasks.pop(task_id, None)
        if not task:
            return

        task.is_done = True

        try:
            result = task.asyncio_task.result()
            task.result = str(result) if result is not None else "执行完成（无返回内容）"
            logger.info(f"✅ 后台任务完成: {task_id} ({task.tool_name})")
        except asyncio.CancelledError:
            task.error = "任务已取消"
            logger.warning(f"⚠️ 后台任务取消: {task_id} ({task.tool_name})")
        except Exception as e:
            task.error = f"执行出错: {str(e)}"
            logger.error(f"❌ 后台任务失败: {task_id} ({task.tool_name}): {e}")

        self._completed.append(task)

    def get_completed_tasks(self) -> List[BackgroundTask]:
        """获取并清空已完成的后台任务列表"""
        completed = list(self._completed)
        self._completed.clear()
        return completed

    def has_pending_tasks(self) -> bool:
        """是否有正在运行的后台任务"""
        return len(self._tasks) > 0

    def get_pending_summary(self) -> str:
        """获取正在运行的后台任务摘要"""
        if not self._tasks:
            return ""
        lines = [f"  🔄 [{t.id}] {t.tool_name}" for t in self._tasks.values()]
        return "正在运行的后台任务:\n" + "\n".join(lines)

    async def wait_all(self, timeout: Optional[int] = None) -> List[BackgroundTask]:
        """等待所有后台任务完成（带超时）

        Args:
            timeout: 超时时间（秒），None 则使用默认超时

        Returns:
            所有完成/超时的任务列表
        """
        if not self._tasks:
            return self.get_completed_tasks()

        actual_timeout = timeout or self._timeout
        pending_tasks = [t.asyncio_task for t in self._tasks.values()]
        task_ids = list(self._tasks.keys())

        logger.info(
            f"⏳ 等待 {len(pending_tasks)} 个后台任务完成 "
            f"(超时: {actual_timeout}s)..."
        )

        done, not_done = await asyncio.wait(
            pending_tasks, timeout=actual_timeout
        )

        # 处理超时任务
        for task_id in task_ids:
            bg_task = self._tasks.get(task_id)
            if bg_task and bg_task.asyncio_task in not_done:
                bg_task.asyncio_task.cancel()
                bg_task.is_done = True
                bg_task.error = f"任务超时（{actual_timeout}秒）"
                self._tasks.pop(task_id, None)
                self._completed.append(bg_task)
                logger.warning(
                    f"⏰ 后台任务超时: {task_id} ({bg_task.tool_name})"
                )

        return self.get_completed_tasks()

    def format_completed_notifications(
        self, completed_tasks: List[BackgroundTask]
    ) -> str:
        """格式化已完成任务的通知消息

        Args:
            completed_tasks: 已完成的任务列表

        Returns:
            格式化的通知文本
        """
        if not completed_tasks:
            return ""

        parts = []
        for task in completed_tasks:
            if task.error:
                parts.append(
                    f"[后台任务失败] 任务 {task.id} ({task.tool_name}): "
                    f"{task.error}"
                )
            else:
                parts.append(
                    f"[后台任务完成] 任务 {task.id} ({task.tool_name}) 执行结果:\n"
                    f"{task.result}"
                )

        return "\n\n".join(parts)

