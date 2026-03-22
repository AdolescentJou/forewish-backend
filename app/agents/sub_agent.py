"""SubAgent - 子 Agent，由 MainAgent 派发独立任务

参考 simple-claude-code 的 SubAgent 设计：
- SubAgent 由 MainAgent 通过 sub_agent 工具启动
- 每个 SubAgent 独立运行自己的 Agent Loop
- SubAgent 拥有 google_search 工具，可以执行联网搜索任务
- 多个 SubAgent 可以并行执行互不依赖的任务
- SubAgent 不能再创建子 SubAgent（防止递归）
"""

from __future__ import annotations

import asyncio
from typing import Dict, Any, List, Optional

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    ToolMessage,
)
from langchain_core.tools import tool
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.tools.web_search import google_search


# ======================================================================
# SubAgent 系统提示
# ======================================================================

SUB_AGENT_SYSTEM_PROMPT = """你是 EasyExam 的子 Agent。你需要完成派发给你的任务。

如果任务是一段简单指令，直接回复即可，否则你需要按照如下步骤来完成任务：
1. 分析任务要求，理解目标
2. 如果需要搜索信息，使用 google_search 工具联网搜索
3. 分析搜索结果，提取关键信息
4. 综合所有信息，给出完整的回答

注意：
- 你的回答将被汇报给主 Agent，请保持简洁、信息丰富
- 重点提取事实性信息，去除冗余内容
- 如果搜索结果不足以回答问题，请如实说明
"""


class SubAgent(BaseAgent):
    """子 Agent - 由 MainAgent 派发任务，独立执行

    特点：
    - 拥有独立的 Agent Loop（最多 5 轮迭代）
    - 拥有 google_search 工具，可执行联网搜索
    - 不能创建子 SubAgent（防止递归）
    - 任务完成后返回结果给 MainAgent

    使用方式（由 MainAgent 内部调用）：
        sub = SubAgent()
        result = await sub.execute_task("搜索最新的高考政策变化")
    """

    MAX_ITERATIONS = 5  # 子 Agent 迭代上限较低

    def __init__(self):
        super().__init__(
            name="sub_agent",
            description="子Agent，执行MainAgent派发的独立任务",
        )

        # SubAgent 的工具：google_search
        self._tools = [google_search]
        self._tool_map = {t.name: t for t in self._tools}
        self._llm_with_tools = self.llm.bind_tools(self._tools)

        logger.debug("🔧 SubAgent 实例已创建")

    # ==================================================================
    # 核心：SubAgent 的 Agent Loop
    # ==================================================================

    async def execute_task(self, task_description: str) -> Dict[str, Any]:
        """执行单个任务

        Args:
            task_description: 任务描述，包含完成任务所需的上下文信息

        Returns:
            {"success": True/False, "result": "任务结果"}
        """
        logger.info(f"🚀 [SubAgent] 开始执行任务: {task_description[:80]}...")

        # 构建消息
        messages = [
            SystemMessage(content=SUB_AGENT_SYSTEM_PROMPT),
            HumanMessage(content=task_description),
        ]

        try:
            for iteration in range(self.MAX_ITERATIONS):
                logger.info(
                    f"  🔄 [SubAgent] 第 {iteration + 1}/{self.MAX_ITERATIONS} 轮"
                )

                # 调用 LLM
                response = await self._llm_with_tools.ainvoke(messages)
                messages.append(response)

                # 没有工具调用 → 任务完成
                if not response.tool_calls:
                    result = response.content or "任务完成，无返回内容"
                    logger.info(f"  ✅ [SubAgent] 任务完成，结果长度: {len(result)} 字")
                    return {"success": True, "result": result}

                # 处理工具调用
                for tc in response.tool_calls:
                    tool_name = tc["name"]
                    tool_args = tc["args"]
                    tool_id = tc["id"]

                    logger.info(f"  🔧 [SubAgent] 工具调用: {tool_name}({tool_args})")

                    tool_fn = self._tool_map.get(tool_name)
                    if tool_fn:
                        tool_result = await tool_fn.ainvoke(tool_args)
                    else:
                        tool_result = f"未知工具: {tool_name}"

                    logger.info(
                        f"  📋 [SubAgent] 结果长度: {len(str(tool_result))} 字符"
                    )
                    messages.append(
                        ToolMessage(content=str(tool_result), tool_call_id=tool_id)
                    )

            # 达到最大迭代次数
            logger.warning(
                f"  ⚠️ [SubAgent] 达到最大迭代次数 ({self.MAX_ITERATIONS})"
            )
            # 尝试提取最后的内容
            last_content = ""
            for msg in reversed(messages):
                if hasattr(msg, "content") and msg.content and not isinstance(msg, ToolMessage):
                    last_content = msg.content
                    break
            return {
                "success": False,
                "result": last_content or "子任务处理超时",
            }

        except Exception as e:
            logger.error(f"  ❌ [SubAgent] 执行失败: {e}")
            return {"success": False, "result": f"执行失败: {str(e)}"}

    # ==================================================================
    # 静态方法：并行执行多个任务
    # ==================================================================

    @staticmethod
    async def execute_tasks_parallel(
        tasks: List[Dict[str, str]],
    ) -> Dict[str, Any]:
        """并行执行多个子任务

        为每个任务创建一个独立的 SubAgent 实例，并行执行。

        Args:
            tasks: 任务列表，每个元素为 {"description": "任务描述"}

        Returns:
            {
                "success": True/False（全部成功则为 True）,
                "message": "汇总结果文本",
                "results": [每个任务的详细结果]
            }
        """
        logger.info(f"🚀 [SubAgent] 启动 {len(tasks)} 个子 Agent 并行执行任务")

        async def _run_single(index: int, task: Dict[str, str]):
            description = task.get("description", "")
            sub = SubAgent()
            result = await sub.execute_task(description)
            return {
                "index": index,
                "description": description,
                "success": result.get("success", False),
                "result": result.get("result", ""),
            }

        # 并行执行所有任务
        coroutines = [
            _run_single(i, task) for i, task in enumerate(tasks)
        ]
        results = await asyncio.gather(*coroutines, return_exceptions=True)

        # 处理结果
        task_results = []
        for r in results:
            if isinstance(r, Exception):
                task_results.append({
                    "index": -1,
                    "description": "未知",
                    "success": False,
                    "result": f"执行异常: {str(r)}",
                })
            else:
                task_results.append(r)

        all_success = all(r["success"] for r in task_results)

        # 生成汇总文本
        message_parts = []
        for r in task_results:
            status = "✅" if r["success"] else "❌"
            message_parts.append(
                f"第 {r['index'] + 1} 个任务 {status}:\n"
                f"  任务: {r['description'][:60]}...\n"
                f"  结果: {r['result']}"
            )
        message = "\n\n".join(message_parts)

        logger.info(
            f"{'✅' if all_success else '⚠️'} [SubAgent] "
            f"并行任务完成: {sum(1 for r in task_results if r['success'])}/{len(task_results)} 成功"
        )

        return {
            "success": all_success,
            "message": message,
            "results": task_results,
        }

    # ==================================================================
    # BaseAgent 接口（兼容）
    # ==================================================================

    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """BaseAgent 接口实现"""
        task = state.get("task_description", "")
        if task:
            result = await self.execute_task(task)
            state["sub_agent_result"] = result
        return state

    def should_continue(self, state: Dict[str, Any]) -> bool:
        """SubAgent 执行完就结束"""
        return False

