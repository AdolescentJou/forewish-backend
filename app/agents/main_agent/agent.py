"""MainAgent - 项目核心Agent，负责意图识别和技能调度

架构：渐进式披露 + 工具调用循环（Agent Loop）

  处理流程：
  1. 系统提示中只包含各技能的简要描述（渐进式披露第一层）
  2. LLM 通过 read_skill_doc 工具查看完整技能文档（渐进式披露第二层）
  3. LLM 根据文档决定后续操作：直接回复、或调用 execute_skill 执行
  4. Agent Loop 持续监控 LLM 的工具选择和执行结果

  工具执行采用统一 handler 模式：
  - 所有工具的执行逻辑收敛在 tools.py 的 handler 中
  - Agent Loop 只做统一调度，不做 if-else 分发
  - 通过 ToolResult 统一返回格式决定后续行为
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Any, List, AsyncGenerator, Optional

from langchain_core.messages import (
    SystemMessage,
    HumanMessage,
    AIMessage,
    ToolMessage,
)
from loguru import logger

from app.agents.base_agent import BaseAgent
from app.agents.summary_agent import SummaryAgent, CompactConfig
from app.config import get_settings
from app.skills.base_skill import BaseSkill

from .tools import (
    SkillInfo,
    ToolResult,
    discover_skills,
    build_tool_definitions,
    build_tool_handlers,
    build_skill_briefs,
)
from .tools.background_task import BackgroundTaskManager


class MainAgent(BaseAgent):
    """主Agent - 渐进式披露 + 工具调用循环

    系统提示只包含技能概览（简短描述），LLM 通过工具自主决策。
    所有工具执行逻辑收敛在 tools.py 的 handler 中，
    Agent Loop 通过 ToolResult 统一处理。

    使用方式：
        agent = MainAgent()  # Skills 自动发现并注册
        result = await agent.run(message="帮我出一套数学试卷")
    """

    MAX_ITERATIONS = 10

    SYSTEM_PROMPT = """你是 EasyExam 的核心 AI 助手，一个智能教育平台的后端服务。

**可用技能概览（简要）：**
{skill_briefs}

**处理流程：**
1. 分析用户需求，判断是否可能需要使用某个技能
2. 如果可能需要，先调用 read_skill_doc 查看该技能的完整文档
3. 根据文档中的"何时调用"和"不应调用"部分，确认是否匹配
4. 如果匹配且技能可执行，调用 execute_skill 执行
5. 如果匹配但技能无可执行文件，根据文档指引直接回复
6. 如果不需要任何技能，直接友好地回答用户问题

**额外能力：**
- google_search: 联网搜索获取实时信息（如最新政策、热点话题等）
- sub_agent: 派发多个独立子任务给子 Agent 并行执行（每个子 Agent 也拥有搜索能力）
  适合场景：需要同时搜索多个不同主题、或并行处理多个独立子任务
- task_manage: 任务规划与状态管理，用于拆解复杂的多步骤需求
  当用户提出包含多个子任务的复杂需求时，先用此工具创建任务列表，
  然后逐步执行并更新任务状态，确保不遗漏任何待办事项。
  任务支持依赖关系，只有依赖任务完成后才能继续执行后续任务。
{background_task_prompt}
**注意：**
- 不要在没有阅读技能文档的情况下直接执行技能
- 如果用户的问题不匹配任何技能，直接回复即可，不必使用工具
- 如果需要搜索多个独立话题，优先使用 sub_agent 并行搜索，提高效率
- 当用户提出多个任务时，优先使用 task_manage 拆解任务并跟踪进度

历史摘要：{summary}"""

    BACKGROUND_TASK_PROMPT = """
**后台执行能力：**
- sub_agent 和 execute_skill 工具支持 `background` 参数
- 当多步骤场景中某个耗时工具不阻塞后续步骤时，设置 `background=True` 让其后台执行
- 后台任务完成后，系统会自动通知你执行结果
- 使用场景示例：先后台启动 sub_agent 搜索资料，同时继续执行其他不依赖搜索结果的步骤
- 注意：如果后续步骤依赖该工具的返回结果，请不要使用后台执行
"""

    def __init__(self):
        super().__init__(
            name="main_agent",
            description="核心Agent，负责意图识别和技能调度",
        )

        # 历史汇总 Agent
        self.summary_agent = SummaryAgent()

        # 后台任务配置
        settings = get_settings()
        self._enable_background_task = settings.enable_background_task
        self._background_task_timeout = settings.background_task_timeout

        # 自动发现并注册所有 Skills
        self._skill_registry: Dict[str, SkillInfo] = discover_skills()

        # 工具定义（给 LLM schema）+ 工具执行处理器
        self._tools = build_tool_definitions(self._skill_registry)
        self._tool_handlers = build_tool_handlers(self._skill_registry)
        self._llm_with_tools = self.llm.bind_tools(self._tools)

        if self._enable_background_task:
            logger.info("✅ MainAgent 已初始化（渐进式披露 + 工具调用循环 + 后台任务）")
        else:
            logger.info("✅ MainAgent 已初始化（渐进式披露 + 工具调用循环）")

    # ==================================================================
    # 技能管理
    # ==================================================================

    def register_skill(self, skill: BaseSkill) -> None:
        """手动注册技能（补充自动发现机制）"""
        skills_dir = Path(__file__).parent.parent.parent / "skills"
        skill_dir = skills_dir / skill.name
        full_doc = skill.skill_doc or skill.description

        self._skill_registry[skill.name] = SkillInfo(
            name=skill.name,
            brief=skill.description,
            dir_path=skill_dir,
            full_doc=full_doc,
            has_executable=True,
            skill_instance=skill,
        )
        # 重新构建 handler（注册表变了）
        self._tool_handlers = build_tool_handlers(self._skill_registry)
        logger.info(f"📦 已手动注册技能: {skill.name}")

    # ==================================================================
    # 历史汇总 & 上下文压缩
    # ==================================================================

    async def _summarize(self, messages: List[Dict[str, str]]) -> str:
        """汇总历史对话（生成摘要字符串）"""
        if len(messages) < 2:
            return ""
        state = {"messages": messages, "summary": ""}
        result = await self.summary_agent.process(state)
        return result.get("summary", "")

    async def _compact_history(
        self, messages: List[Dict[str, str]]
    ) -> tuple[str, List[Dict[str, str]]]:
        """压缩历史对话（返回摘要 + 压缩后消息列表）"""
        if len(messages) < 2:
            return "", messages

        result = await self.summary_agent.compact(messages)
        summary = result.get("summary", "")
        compressed = result.get("messages", messages)
        return summary, compressed

    # ==================================================================
    # 统一工具执行
    # ==================================================================

    async def _execute_tool(
        self, tool_name: str, tool_args: dict, context: dict
    ) -> ToolResult:
        """统一工具执行入口

        根据 tool_name 查找对应 handler 并执行，所有工具走同一条路径。
        """
        handler = self._tool_handlers.get(tool_name)
        if not handler:
            logger.warning(f"⚠️ 未知工具: {tool_name}")
            return ToolResult(content=f"未知工具: {tool_name}")

        return await handler(tool_args, context)

    # ==================================================================
    # 后台任务辅助方法
    # ==================================================================

    async def _execute_tool_for_background(
        self, tool_name: str, tool_args: dict, context: dict
    ) -> str:
        """后台执行工具的协程

        处理所有类型的工具（包括 terminal 类型），返回字符串结果。
        """
        result = await self._execute_tool(tool_name, tool_args, context)

        # 对 terminal 工具（如 execute_skill），需要实际执行技能
        if result.terminal and result.stream_source:
            logger.info(f"🚀 [后台任务] 执行技能 ({tool_name})...")
            skill_result = await result.stream_source.execute(context)
            logger.info(f"✅ [后台任务] 技能执行完成 ({tool_name})")
            if isinstance(skill_result, dict):
                return skill_result.get("response", str(skill_result))
            return str(skill_result)

        if result.terminal and result.terminal_data:
            return str(result.terminal_data)

        return result.content

    def _inject_completed_tasks(
        self,
        bg_manager: BackgroundTaskManager,
        chat_messages: list,
    ) -> int:
        """检查已完成的后台任务并注入结果到消息列表

        Returns:
            注入的任务数量
        """
        completed = bg_manager.get_completed_tasks()
        if not completed:
            return 0

        notification = bg_manager.format_completed_notifications(completed)
        chat_messages.append(HumanMessage(
            content=f"[系统通知] 以下后台任务已完成：\n\n{notification}"
        ))
        logger.info(f"📨 注入 {len(completed)} 个后台任务结果")
        return len(completed)

    # ==================================================================
    # Agent Loop（核心）— 无 if-else 分发 + 后台任务支持
    # ==================================================================

    async def _agent_loop(
        self,
        message: str,
        history: List[Dict[str, str]],
        summary: str,
        context: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Agent 工具调用循环（非流式）

        统一流程：
        1. 调用 LLM
        2. 如果无工具调用 → 返回文本（若有后台任务则等待）
        3. 通过 _execute_tool 统一执行工具 → 得到 ToolResult
        4. 如果 terminal + stream_source → 执行技能并返回
        5. 否则将 content 追加到消息，继续循环

        后台任务流程：
        - 工具调用中 background=True → 创建后台异步任务，立即返回
        - 每轮开始注入已完成的后台任务结果
        - LLM 准备回复时，若有未完成后台任务则等待
        """
        chat_messages = self._build_chat_messages(message, history, summary)

        exec_context = {
            "messages": history + [{"role": "user", "content": message}],
            "summary": summary,
            "context": context,
        }

        # 初始化后台任务管理器（每次调用独立）
        bg_manager: Optional[BackgroundTaskManager] = None
        if self._enable_background_task:
            bg_manager = BackgroundTaskManager(
                timeout=self._background_task_timeout
            )

        for iteration in range(self.MAX_ITERATIONS):
            logger.info(f"🔄 [Agent Loop] 第 {iteration + 1}/{self.MAX_ITERATIONS} 轮")

            # 注入已完成的后台任务结果
            if bg_manager:
                self._inject_completed_tasks(bg_manager, chat_messages)

            response = await self._llm_with_tools.ainvoke(chat_messages)
            chat_messages.append(response)

            # 无工具调用 → LLM 想直接回复
            if not response.tool_calls:
                # 如果有后台任务还在运行，等待它们完成
                if bg_manager and bg_manager.has_pending_tasks():
                    logger.info(
                        "⏳ [Agent Loop] LLM 想回复但有后台任务未完成，等待中..."
                    )
                    remaining = await bg_manager.wait_all()
                    if remaining:
                        notification = bg_manager.format_completed_notifications(
                            remaining
                        )
                        chat_messages.append(HumanMessage(
                            content=(
                                f"[系统通知] 所有后台任务已完成：\n\n{notification}\n\n"
                                "请结合以上后台任务的结果，给出完整回复。"
                            )
                        ))
                        # 让 LLM 重新生成回复（考虑后台任务结果）
                        continue

                logger.info("💬 [Agent Loop] LLM 直接回复（无工具调用）")
                return {"response": response.content or "好的，我明白了。"}

            # 统一处理工具调用
            for tc in response.tool_calls:
                tool_name = tc["name"]
                tool_args = tc["args"]
                tool_id = tc["id"]

                # 提取 background 参数（不传给 handler）
                is_background = (
                    tool_args.pop("background", False)
                    if bg_manager
                    else tool_args.pop("background", False) and False
                )

                logger.info(
                    f"🔧 [Agent Loop] 工具调用: {tool_name}({tool_args})"
                    f"{' [后台]' if is_background else ''}"
                )

                # 后台执行
                if is_background:
                    task_id = bg_manager.create_task(
                        tool_name=tool_name,
                        tool_call_id=tool_id,
                        coro=self._execute_tool_for_background(
                            tool_name, tool_args, exec_context
                        ),
                    )
                    chat_messages.append(ToolMessage(
                        content=(
                            f"[系统] 任务已添加到后台执行，任务ID: {task_id}。"
                            f"任务完成后系统会自动通知结果，请继续处理其他步骤。"
                        ),
                        tool_call_id=tool_id,
                    ))
                    continue

                # 前台同步执行
                result = await self._execute_tool(tool_name, tool_args, exec_context)

                # 终端操作：执行技能并退出循环
                if result.terminal:
                    if result.stream_source:
                        logger.info("🚀 [Agent Loop] 执行技能...")
                        skill_result = await result.stream_source.execute(exec_context)
                        logger.info("✅ [Agent Loop] 技能执行完成")
                        return skill_result
                    return result.terminal_data or {"response": result.content}

                # 非终端：结果追加到消息，继续循环
                logger.info(f"   📋 结果长度: {len(result.content)} 字符")
                chat_messages.append(
                    ToolMessage(content=result.content, tool_call_id=tool_id)
                )

        # 达到最大迭代次数
        logger.warning(
            f"⚠️ [Agent Loop] 达到最大迭代次数 ({self.MAX_ITERATIONS})，强制结束"
        )
        return {"response": "抱歉，处理过程超时了，请简化你的需求后重试。"}

    async def _agent_loop_stream(
        self,
        message: str,
        history: List[Dict[str, str]],
        summary: str,
        context: Dict[str, Any],
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """Agent 工具调用循环（流式版本）

        与非流式版本逻辑相同，通过 ToolResult 统一处理：
        - status_message → yield 状态提示
        - terminal + stream_source → 流式执行技能
        - 非终端 → 追加结果到消息，继续循环

        后台任务流程：
        - 工具调用中 background=True → 创建后台异步任务，立即返回
        - 每轮开始注入已完成的后台任务结果
        - LLM 准备回复时，若有未完成后台任务则等待
        """
        chat_messages = self._build_chat_messages(message, history, summary)

        exec_context = {
            "messages": history + [{"role": "user", "content": message}],
            "summary": summary,
            "context": context,
        }

        # 初始化后台任务管理器（每次调用独立）
        bg_manager: Optional[BackgroundTaskManager] = None
        if self._enable_background_task:
            bg_manager = BackgroundTaskManager(
                timeout=self._background_task_timeout
            )

        for iteration in range(self.MAX_ITERATIONS):
            logger.info(f"🔄 [Agent Loop Stream] 第 {iteration + 1}/{self.MAX_ITERATIONS} 轮")
            yield {"type": "status", "content": "正在思考..."}

            # 注入已完成的后台任务结果
            if bg_manager:
                injected = self._inject_completed_tasks(bg_manager, chat_messages)
                if injected > 0:
                    yield {
                        "type": "status",
                        "content": f"收到 {injected} 个后台任务结果，正在整合...",
                    }

            response = await self._llm_with_tools.ainvoke(chat_messages)
            chat_messages.append(response)

            # 无工具调用 → 想直接回复
            if not response.tool_calls:
                # 如果有后台任务还在运行，等待它们完成
                if bg_manager and bg_manager.has_pending_tasks():
                    logger.info(
                        "⏳ [Agent Loop Stream] LLM 想回复但有后台任务未完成，等待中..."
                    )
                    yield {
                        "type": "status",
                        "content": "等待后台任务完成...",
                    }
                    remaining = await bg_manager.wait_all()
                    if remaining:
                        notification = bg_manager.format_completed_notifications(
                            remaining
                        )
                        chat_messages.append(HumanMessage(
                            content=(
                                f"[系统通知] 所有后台任务已完成：\n\n{notification}\n\n"
                                "请结合以上后台任务的结果，给出完整回复。"
                            )
                        ))
                        # 让 LLM 重新生成回复
                        continue

                logger.info("💬 [Agent Loop Stream] LLM 直接回复")
                content = response.content or "好的，我明白了。"
                yield {"type": "token", "node": "main_agent", "content": content}
                yield {
                    "type": "done",
                    "saved_file_path": None,
                    "final_response": content,
                }
                return

            # 统一处理工具调用
            for tc in response.tool_calls:
                tool_name = tc["name"]
                tool_args = tc["args"]
                tool_id = tc["id"]

                # 提取 background 参数（不传给 handler）
                is_background = (
                    tool_args.pop("background", False)
                    if bg_manager
                    else tool_args.pop("background", False) and False
                )

                logger.info(
                    f"🔧 [Agent Loop Stream] 工具调用: {tool_name}({tool_args})"
                    f"{' [后台]' if is_background else ''}"
                )

                # 后台执行
                if is_background:
                    task_id = bg_manager.create_task(
                        tool_name=tool_name,
                        tool_call_id=tool_id,
                        coro=self._execute_tool_for_background(
                            tool_name, tool_args, exec_context
                        ),
                    )
                    chat_messages.append(ToolMessage(
                        content=(
                            f"[系统] 任务已添加到后台执行，任务ID: {task_id}。"
                            f"任务完成后系统会自动通知结果，请继续处理其他步骤。"
                        ),
                        tool_call_id=tool_id,
                    ))
                    yield {
                        "type": "status",
                        "content": f"已将 {tool_name} 放入后台执行 ({task_id})",
                    }
                    continue

                # 前台同步执行
                result = await self._execute_tool(tool_name, tool_args, exec_context)

                # 状态提示
                if result.status_message:
                    yield {"type": "status", "content": result.status_message}

                # 终端操作：流式执行技能
                if result.terminal:
                    if result.stream_source:
                        logger.info("🚀 [Agent Loop Stream] 流式执行技能...")
                        async for chunk in result.stream_source.execute_stream(exec_context):
                            yield chunk
                        logger.info("✅ [Agent Loop Stream] 技能流式执行完成")
                        return

                    # 终端但无 stream_source（理论上不应出现，兜底处理）
                    content = result.content or ""
                    yield {"type": "token", "node": "main_agent", "content": content}
                    yield {
                        "type": "done",
                        "saved_file_path": None,
                        "final_response": content,
                    }
                    return

                # 非终端：结果追加到消息，继续循环
                chat_messages.append(
                    ToolMessage(content=result.content, tool_call_id=tool_id)
                )

        # 超时
        yield {"type": "error", "content": "处理超时，请重试"}

    # ==================================================================
    # 辅助方法
    # ==================================================================

    def _build_chat_messages(
        self,
        message: str,
        history: List[Dict[str, str]],
        summary: str,
    ) -> list:
        """构建发送给 LLM 的消息列表"""
        bg_prompt = self.BACKGROUND_TASK_PROMPT if self._enable_background_task else ""
        system_content = self.SYSTEM_PROMPT.format(
            skill_briefs=build_skill_briefs(self._skill_registry),
            summary=summary or "（无历史记录）",
            background_task_prompt=bg_prompt,
        )

        chat_messages = [SystemMessage(content=system_content)]

        for msg in history:
            role = msg.get("role", "user")
            content = msg.get("content", "")
            if role == "user":
                chat_messages.append(HumanMessage(content=content))
            elif role == "assistant":
                chat_messages.append(AIMessage(content=content))

        chat_messages.append(HumanMessage(content=message))

        return chat_messages

    # ==================================================================
    # BaseAgent 接口（兼容）
    # ==================================================================

    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """BaseAgent 接口实现"""
        return state

    def should_continue(self, state: Dict[str, Any]) -> bool:
        """BaseAgent 接口实现"""
        return False

    # ==================================================================
    # 公共 API
    # ==================================================================

    async def run(
        self,
        message: str,
        history: List[Dict[str, str]] = None,
        context: Dict[str, Any] = None,
    ) -> Dict[str, Any]:
        """处理用户消息（非流式）"""
        logger.info("\n" + "🌟" * 30)
        logger.info("🚀 [MainAgent] 开始处理请求")
        logger.info("🌟" * 30)
        logger.info(f"💬 用户消息: {message}")
        logger.info(f"📚 历史消息数: {len(history) if history else 0}")
        logger.info(f"📦 已注册技能: {list(self._skill_registry.keys())}")

        if context is None:
            context = {}
        if history is None:
            history = []

        messages = history + [{"role": "user", "content": message}]

        # ---- Step 1: 汇总历史对话 ----
        logger.info("📋 [Step 1] 汇总历史对话...")
        summary = await self._summarize(messages)
        logger.info(f"   摘要: {summary if summary else '(无)'}")

        # ---- Step 2: 检查是否强制指定技能（快捷路径） ----
        if context.get("force_exam_generation"):
            skill_name = "exam_generation"
            info = self._skill_registry.get(skill_name)
            if info and info.has_executable and info.skill_instance:
                logger.info(f"⚡ 强制执行技能: {skill_name}，跳过 Agent Loop")
                exec_context = {
                    "messages": messages,
                    "summary": summary,
                    "context": context,
                }
                result = await info.skill_instance.execute(exec_context)
                logger.info("✅ [MainAgent] 强制执行完成\n")
                return result

        # ---- Step 3: Agent Loop（工具调用循环） ----
        logger.info("🤖 [Step 2] 进入 Agent Loop...")
        result = await self._agent_loop(message, history, summary, context)

        logger.info("\n" + "🎉" * 30)
        logger.info("✅ [MainAgent] 请求处理完成")
        logger.info(f"📝 响应长度: {len(result.get('response', ''))} 字")
        if result.get("saved_file_path"):
            logger.info(f"💾 文件已保存: {result.get('saved_file_path')}")
        logger.info("🎉" * 30 + "\n")

        return result

    async def run_stream(
        self,
        message: str,
        history: List[Dict[str, str]] = None,
        context: Dict[str, Any] = None,
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """流式处理用户消息"""
        logger.info("\n" + "🌟" * 30)
        logger.info("🚀 [MainAgent] 开始流式处理请求")
        logger.info("🌟" * 30)
        logger.info(f"💬 用户消息: {message}")

        if context is None:
            context = {}
        if history is None:
            history = []

        messages = history + [{"role": "user", "content": message}]

        try:
            # ---- Step 1: 汇总历史对话 ----
            yield {"type": "status", "content": "正在分析你的需求..."}
            summary = await self._summarize(messages)

            # ---- Step 2: 强制技能快捷路径 ----
            if context.get("force_exam_generation"):
                skill_name = "exam_generation"
                info = self._skill_registry.get(skill_name)
                if info and info.has_executable and info.skill_instance:
                    logger.info(f"⚡ 强制流式执行技能: {skill_name}")
                    yield {
                        "type": "status",
                        "content": f"正在执行技能 [{skill_name}]...",
                    }
                    exec_context = {
                        "messages": messages,
                        "summary": summary,
                        "context": context,
                    }
                    async for chunk in info.skill_instance.execute_stream(exec_context):
                        yield chunk
                    logger.info("✅ [MainAgent] 强制流式执行完成\n")
                    return

            # ---- Step 3: Agent Loop（流式工具调用循环） ----
            async for chunk in self._agent_loop_stream(
                message, history, summary, context
            ):
                yield chunk

        except Exception as e:
            logger.error(f"[MainAgent] 流式处理出错: {str(e)}", exc_info=True)
            yield {"type": "error", "content": f"处理请求时出错: {str(e)}"}

        logger.info("✅ [MainAgent] 流式处理完成\n")
