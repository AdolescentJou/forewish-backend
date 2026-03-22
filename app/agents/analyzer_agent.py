"""问题分析Agent - 分析用户问题并规划Agent调用

架构：两阶段处理
  Phase 1 (Tool-calling)：LLM 自主决定是否调用联网搜索 Tool
  Phase 2 (Structured Output)：结合搜索结果，输出结构化分析结果

【工具调用方式】
  本文件支持两种 Phase 1 的工具调用方式（通过 _USE_MCP 开关切换）：

  方式一：bind_tools 直连（已注释）
    工具定义和执行都在同一个进程内，代码简单但紧耦合。
    适合：工具少、不需要复用的场景。

  方式二：MCP 协议（当前使用）
    工具运行在独立的 MCP Server 子进程中，Agent 作为 MCP Client 远程调用。
    适合：工具需要跨项目复用、想接入 Cursor/Claude Desktop、工具数量多的场景。

  两种方式对 LLM 来说完全透明 —— LLM 都是通过 function calling 来决定
  是否调用工具，区别只在于工具的 "来源" 和 "执行位置"。
"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Dict, Any, List, Literal, Optional

from langchain_core.messages import HumanMessage, SystemMessage, AIMessage, ToolMessage
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, create_model
from loguru import logger

from .base_agent import BaseAgent

# ============================================================================
# 【工具调用方式选择】
# ============================================================================
# True  = 使用 MCP 协议（工具运行在独立子进程中）
# False = 使用 bind_tools 直连（工具在当前进程中直接调用）
_USE_MCP = True

if _USE_MCP:
    # ---- MCP 方式：导入 MCP Client + 配置加载器 ----
    from app.mcp.mcp_client import MCPClient, MCP_AVAILABLE, load_mcp_config
else:
    # ---- bind_tools 方式：直接导入工具函数 ----
    from app.tools.web_search import google_search  # noqa: F401


# ======================================================================
# Pydantic 结构化输出模型（Phase 2 使用，与工具调用方式无关）
# ======================================================================

class ExamRequirements(BaseModel):
    """试卷生成需求"""

    topic: str = Field(description="题目主题/知识点，如'二次函数'、'牛顿第三定律'")
    multiple_choice_count: int = Field(
        default=0, description="需要生成的单选题数量，用户未指定则为0"
    )
    fill_blank_count: int = Field(
        default=0, description="需要生成的填空题数量，用户未指定则为0"
    )
    essay_count: int = Field(
        default=0, description="需要生成的解答题数量，用户未指定则为0"
    )
    difficulty: str = Field(
        default="中等", description="难度级别：简单/中等/困难"
    )
    need_illustration: bool = Field(
        default=False,
        description="用户是否明确要求配图。只要提到'配图''插图''需要图''带图''画图'等就设为true",
    )
    additional_requirements: Optional[str] = Field(
        default=None,
        description="用户提出的额外要求（如'贴近高考风格''结合实际生活'等），没有则为null",
    )


class AnalysisResult(BaseModel):
    """用户问题分析结果"""

    type: Literal["general", "generate_exam"] = Field(
        description="问题类型：general=普通问题/闲聊，generate_exam=生成试卷/题目"
    )
    response: Optional[str] = Field(
        default=None,
        description="当 type=general 时，直接写回复内容；type=generate_exam 时可为null",
    )
    agents_to_call: List[str] = Field(
        default_factory=list,
        description=(
            "需要调用的Agent列表，只包含用户需要的题型。"
            "可选值：multiple_choice, fill_blank, essay。"
            "数量为0的题型不要包含"
        ),
    )
    requirements: Optional[ExamRequirements] = Field(
        default=None,
        description="当 type=generate_exam 时的详细生成需求",
    )


# ======================================================================
# AnalyzerAgent
# ======================================================================


# 全局常量
MCP_CONNECT_TIMEOUT = 30
class AnalyzerAgent(BaseAgent):
    """问题分析Agent - 分析用户问题，决定调用哪些Agent

    两阶段架构：
    1. Tool-calling 阶段：LLM 自主决定是否需要联网搜索
    2. Structured Output 阶段：结合搜索结果输出结构化分析
    """

    # ---- Phase 1 系统提示词（Tool-calling 阶段）----
    TOOL_SYSTEM_PROMPT = """你是一个智能问题分析助手，拥有联网搜索能力。

在分析用户问题之前，请判断是否需要联网搜索来获取最新信息。

**需要搜索的场景：**
- 用户提到了时事热点、最新政策、近期事件
- 用户要求的主题涉及实时性信息（如"最新高考动态""2025年真题"）
- 你对某个主题不够确定，需要补充知识

**不需要搜索的场景：**
- 常规学科知识（如"二次函数""牛顿定律""化学方程式"）
- 用户只是闲聊或简单咨询
- 主题明确且你有足够的知识来分析

如果需要搜索，请调用 google_search 工具。如果不需要，直接回复"无需搜索"即可。"""

    # ---- Phase 2 系统提示词（Structured Output 阶段）----
    ANALYSIS_SYSTEM_PROMPT = """你是一个智能问题分析助手。

你需要分析用户的问题，并决定如何处理：

1. **普通问题**（type=general）：用户只是询问、聊天、咨询等
   - 直接在 response 中写回复内容
   - agents_to_call 为空列表
   - requirements 为 null

2. **生成试卷**（type=generate_exam）：用户要求生成试卷、题目、考题等
   - response 可为 null
   - agents_to_call 只包含需要的题型：multiple_choice / fill_blank / essay
   - requirements 中详细填写生成需求

分析要点：
- 需要生成哪些类型的题目（单选题、填空题、解答题）
- 每种题目需要多少道（用户未指定某种题型，对应数量设为0，不要放入 agents_to_call）
- 题目的主题/知识点
- 难度要求
- **是否需要配图**：注意"配图""插图""画图""需要图""带图"等关键词都表示需要配图

历史摘要：{summary}
{search_context}
{rag_context}"""

    # ======================================================================
    # 【方式一：bind_tools 直连】（已注释）
    # ======================================================================
    # 这是原来的方式：把 LangChain Tool 直接绑定到 LLM
    # 工具定义和执行都在同一个 Python 进程内
    #
    # TOOLS = [google_search]  # google_search 是一个 @tool 装饰的异步函数
    #
    # 在 __init__ 中：
    #   self.tool_llm = self.llm.bind_tools(self.TOOLS)
    #   self.tool_map = {t.name: t for t in self.TOOLS}
    #
    # 在 _phase1_tool_calling 中：
    #   tool_func = self.tool_map.get(tool_name)
    #   result = await tool_func.ainvoke(tool_args)
    #
    # 调用链：
    #   LLM → function calling → 直接执行本地 Python 函数 → 返回结果
    # ======================================================================
    
    def __init__(self):
        super().__init__(
            name="analyzer",
            description="分析用户问题，规划Agent调用流程",
        )
        logger.info("✅ AnalyzerAgent 已初始化")
        
        # ==============================================================
        # Phase 1 初始化：工具调用（两种方式二选一）
        # ==============================================================

        if _USE_MCP:
            # ---- 方式二：MCP 协议 ----
            # 工具运行在 MCP Server 子进程中，通过 stdio 协议通信
            #
            # 【配置驱动】从 mcp.json 加载 Server 列表，不再硬编码脚本路径
            # 新增 Server 只需编辑 mcp.json，不用改这里的代码
            #
            # 初始化时只从配置创建 MCPClient 实例，还不启动 Server
            # 首次调用时才会懒加载连接（见 _ensure_mcp_connected）
            self._mcp_clients: list[MCPClient] = []
            self._mcp_initialized = False

            # tool_llm 和 tool_map 在 _ensure_mcp_connected() 中动态创建
            self.tool_llm = None
            self.tool_map: Dict[str, Any] = {}

            logger.info("🔧 AnalyzerAgent 使用 MCP 模式（配置驱动，懒加载）")
        else:
            # ---- 方式一：bind_tools 直连（已注释掉的实现，这里保留完整代码供参考）----
            # 如果你想切回 bind_tools 模式：
            #   1. 把文件顶部的 _USE_MCP 改为 False
            #   2. 下面的代码就会生效
            TOOLS = [google_search]

            # bind_tools：把工具的 schema（名称、描述、参数）传给 LLM
            # LLM 在回复时可以选择调用这些工具（通过 OpenAI function calling）
            self.tool_llm = self.llm.bind_tools(TOOLS)

            # tool_map：工具名 → 工具函数 的映射，用于执行 LLM 选择的工具
            self.tool_map = {t.name: t for t in TOOLS}

            logger.info(f"🔧 AnalyzerAgent 使用 bind_tools 模式: {list(self.tool_map.keys())}")

        # ==============================================================
        # Phase 2 初始化：结构化输出（与工具调用方式无关）
        # ==============================================================
        self.analysis_prompt = ChatPromptTemplate.from_messages(
            [
                ("system", self.ANALYSIS_SYSTEM_PROMPT),
                ("user", "{question}"),
            ]
        )
        try:
            self.structured_llm = self.llm.with_structured_output(
                AnalysisResult, method="function_calling"
            )
            self._use_structured = True
            logger.info("🔧 AnalyzerAgent 使用 with_structured_output (function_calling)")
        except Exception as e:
            logger.warning(f"⚠️  with_structured_output 不可用，回退到 JSON 解析: {e}")
            self._use_structured = False

        # ---- 回退方案的 Prompt ----
        self.fallback_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    self.ANALYSIS_SYSTEM_PROMPT
                    + """

请以JSON格式返回分析结果：
{{
    "type": "general" 或 "generate_exam",
    "response": "如果是general类型，这里直接写回复内容",
    "agents_to_call": ["multiple_choice", "fill_blank", "essay"],
    "requirements": {{
        "topic": "题目主题",
        "multiple_choice_count": 5,
        "fill_blank_count": 3,
        "essay_count": 2,
        "difficulty": "中等",
        "need_illustration": true,
        "additional_requirements": "用户提出的其他特殊要求，没有则为null"
    }}
}}""",
                ),
                ("user", "{question}"),
            ]
        )

    # ==================================================================
    # MCP 懒加载连接
    # ==================================================================
    async def _ensure_mcp_connected(self) -> None:
        """确保 MCP 连接已建立（懒加载模式）

        【为什么用懒加载？】
        __init__ 是同步方法，但 MCP 连接是异步操作（需要 await）。
        所以我们不在 __init__ 中连接，而是在第一次需要时才连接。

        【这个方法做了什么？】
        1. 从 mcp.json 加载配置，获取所有 Server 信息
        2. 逐个连接每个 MCP Server
        3. 从每个 Server 获取工具列表
        4. 为所有工具创建 LangChain Tool 包装器
        5. 用 bind_tools 把包装器绑定到 LLM

        【支持多 Server】
        mcp.json 可以配置多个 Server，所有 Server 的工具会被汇总到一起。
        例如 mcp.json 配了两个 Server：
          - easyexam-tools: 提供 google_search, wikipedia_search, fetch_webpage
          - math-tools: 提供 calculate, plot_graph
        那么 LLM 会看到 5 个工具可用。
        """
        if self._mcp_initialized:
            return

        if not MCP_AVAILABLE:
            logger.warning("⚠️  mcp 包未安装，MCP 工具不可用")
            self._mcp_initialized = True
            return

        try:
            # ---- Step 1: 从 mcp.json 加载配置并创建 Client ----
            config = load_mcp_config()
            self._mcp_clients = MCPClient.from_config(config)

            if not self._mcp_clients:
                logger.warning("⚠️  mcp.json 中没有配置任何 Server")
                self._mcp_initialized = True
                return

            # ---- Step 2 & 3: 连接每个 Server，收集所有工具 ----
            langchain_tools = []

            for client in self._mcp_clients:
                try:
                    # 根据类型选择连接方式
                    await asyncio.wait_for(client.connect(), timeout=MCP_CONNECT_TIMEOUT)

                    mcp_tools = await client.list_tools()

                    # 为该 Server 的每个工具创建 LangChain 包装器
                    for mcp_tool_info in mcp_tools:
                        tool = self._create_mcp_tool(mcp_tool_info, client)
                        langchain_tools.append(tool)
                        logger.info(
                            f"   🔗 桥接 [{client.name}] {tool.name} → LangChain"
                        )

                except Exception as e:
                    logger.error(
                        f"❌ [MCP] Server '{client.name}' 连接失败: {e}，跳过"
                    )
                    continue

            # ---- Step 4: 绑定所有工具到 LLM ----
            if langchain_tools:
                self.tool_llm = self.llm.bind_tools(langchain_tools)
                self.tool_map = {t.name: t for t in langchain_tools}
                logger.info(
                    f"✅ [MCP] 共 {len(langchain_tools)} 个工具已绑定: "
                    f"{list(self.tool_map.keys())}"
                )
            else:
                logger.warning("⚠️  所有 MCP Server 均未提供工具")

            self._mcp_initialized = True

        except Exception as e:
            logger.error(f"❌ [MCP] 初始化失败: {e}")
            self._mcp_initialized = True

    # ==================================================================
    # MCP 工具 → LangChain Tool 动态桥接
    # ==================================================================
    @staticmethod
    def _create_mcp_tool(mcp_tool_info: dict, mcp_client: "MCPClient") -> StructuredTool:
        """从 MCP 工具信息动态创建 LangChain StructuredTool

        【为什么需要这个？】
        MCP 工具的描述和参数由 MCP Server 定义（可能是 google_search、weather、db_query 等）。
        我们不应该在 Agent 侧写死任何工具的描述或参数签名，
        而是从 MCP Server 获取的 tool_desc + inputSchema 动态生成。

        【转换过程】
        MCP inputSchema (JSON Schema):
            {"properties": {"query": {"type": "string", "description": "搜索关键词"}},
             "required": ["query"]}
                ↓  转换为
        Pydantic Model (LangChain args_schema):
            class google_search_Args(BaseModel):
                query: str = Field(description="搜索关键词")
                ↓  包装为
        StructuredTool(name="google_search", description="...", args_schema=...)
        """
        tool_name = mcp_tool_info["name"]
        tool_desc = mcp_tool_info["description"]
        input_schema = mcp_tool_info.get("inputSchema", {})

        # ---- 从 JSON Schema 动态构建 Pydantic 模型 ----
        properties = input_schema.get("properties", {})
        required_fields = set(input_schema.get("required", []))

        # JSON Schema type → Python type 映射
        _type_map = {
            "string": str,
            "integer": int,
            "number": float,
            "boolean": bool,
        }

        field_definitions: dict = {}
        for field_name, field_info in properties.items():
            py_type = _type_map.get(field_info.get("type", "string"), str)
            desc = field_info.get("description", "")

            if field_name in required_fields:
                field_definitions[field_name] = (py_type, Field(description=desc))
            else:
                field_definitions[field_name] = (
                    Optional[py_type],
                    Field(default=None, description=desc),
                )

        # 动态创建 Pydantic 模型，如 google_search_Args
        ArgsModel = create_model(f"{tool_name}_Args", **field_definitions)

        # ---- 创建异步调用函数（通过 MCP Client 远程调用）----
        # 注意：用默认参数 _name=tool_name 捕获当前值，避免闭包陷阱
        async def _mcp_caller(_name: str = tool_name, **kwargs) -> str:
            return await mcp_client.call_tool(_name, kwargs)

        # ---- 创建 LangChain StructuredTool ----
        return StructuredTool(
            name=tool_name,
            description=tool_desc,
            coroutine=_mcp_caller,
            args_schema=ArgsModel,
        )

    # ==================================================================
    # 主入口
    # ==================================================================
    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """分析用户问题（两阶段）"""
        logger.info("=" * 60)
        logger.info("🔄 [AnalyzerAgent] 开始执行")
        logger.info("=" * 60)
        
        messages = state.get("messages", [])
        if not messages:
            logger.warning("⚠️  未收到任何消息")
            state["analysis_result"] = {
                "type": "general",
                "response": "我没有收到任何问题。",
            }
            logger.info("✅ [AnalyzerAgent] 执行完成\n")
            return state
        
        user_message = messages[-1].get("content", "")
        summary = state.get("summary", "")
        
        logger.info(f"💬 用户消息: {user_message}")
        logger.info(f"📋 历史摘要: {summary if summary else '(无)'}")
        
        # ========== Phase 1: Tool-calling（联网搜索）==========
        search_context = await self._phase1_tool_calling(user_message)

        # ========== RAG 知识库参考资料 ==========
        rag_context_text = state.get("rag_context", "")
        rag_context_prompt = ""
        if rag_context_text:
            rag_context_prompt = (
                "\n以下是从用户指定的知识库中检索到的参考资料，"
                "请在分析和生成试卷时参考这些内容，确保出题紧扣资料中的知识点：\n"
                + rag_context_text
            )
            logger.info(f"📚 [AnalyzerAgent] 已注入 RAG 参考资料（{len(rag_context_text)} 字符）")

        # ========== Phase 2: Structured Output（结构化分析）==========
        invoke_params = {
            "summary": summary,
            "question": user_message,
            "search_context": search_context,
            "rag_context": rag_context_prompt,
        }

        if self._use_structured:
            try:
                analysis = await self._phase2_structured(invoke_params)
                state["analysis_result"] = analysis
                self._log_result(analysis)
                logger.info("✅ [AnalyzerAgent] 执行完成\n")
                return state
            except Exception as e:
                logger.warning(f"⚠️  结构化输出调用失败，回退到 JSON 解析: {e}")

        # 回退
        analysis = await self._phase2_fallback(invoke_params)
        state["analysis_result"] = analysis
        self._log_result(analysis)

        logger.info("✅ [AnalyzerAgent] 执行完成\n")
        return state

    # ==================================================================
    # Phase 1: Tool-calling（LLM 自主决定是否搜索）
    # ==================================================================
    async def _phase1_tool_calling(self, user_message: str) -> str:
        """Phase 1: 多轮工具调用循环 —— LLM 自主决定是否调用、调用几次

        【与旧版的区别】
        旧版只做一轮：LLM 调用一次工具就结束。
        新版是多轮循环：LLM 可以反复调用工具，直到它自己认为信息足够为止。

        【多轮循环流程】
        Round 1: 用户消息 → LLM → 调用 google_search("高考政策")
                 搜索结果 → 追加到对话 → 继续
        Round 2: LLM 看到搜索结果 → 觉得还需要补充 → 调用 google_search("2025数学大纲")
                 搜索结果 → 追加到对话 → 继续
        Round 3: LLM 看到两次搜索结果 → 信息足够 → 停止（不再调用工具）

        【关键机制】
        - 每次工具调用后，通过 ToolMessage 把结果喂回 LLM
        - LLM 看到完整对话历史后决定下一步
        - 设置 MAX_TOOL_ROUNDS 防止无限循环

        Returns:
            搜索上下文字符串（空字符串表示未搜索）
        """
        MAX_TOOL_ROUNDS = 3  # 最多允许 3 轮工具调用

        logger.info("🔍 [Phase 1] 开始多轮工具调用...")

        # ---- MCP 模式：确保连接已建立 ----
        if _USE_MCP:
            await self._ensure_mcp_connected()

        # 如果没有可用工具（MCP 连接失败、或没绑定工具），跳过
        if self.tool_llm is None or not self.tool_map:
            logger.info("🔍 [Phase 1] 无可用工具，跳过")
            return ""

        # ---- 构建初始消息列表 ----
        messages = [
            SystemMessage(content=self.TOOL_SYSTEM_PROMPT),
            HumanMessage(content=user_message),
        ]

        all_search_results = []

        try:
            for round_num in range(1, MAX_TOOL_ROUNDS + 1):
                # ---- LLM 决策：调用工具 or 停止 ----
                ai_response: AIMessage = await self.tool_llm.ainvoke(messages)
                messages.append(ai_response)  # AI 的回复加入对话历史

                tool_calls = ai_response.tool_calls
                if not tool_calls:
                    # LLM 认为不需要（或不再需要）调用工具，退出循环
                    logger.info(
                        f"🔍 [Phase 1] Round {round_num}: LLM 停止调用工具"
                    )
                    break

                # ---- 执行本轮所有 tool calls ----
                logger.info(
                    f"🔍 [Phase 1] Round {round_num}: LLM 调用了 {len(tool_calls)} 个工具"
                )

                for tc in tool_calls:
                    tool_name = tc["name"]
                    tool_args = tc["args"]
                    logger.info(f"   🔧 调用: {tool_name}({tool_args})")

                    tool_func = self.tool_map.get(tool_name)
                    if tool_func:
                        result = await tool_func.ainvoke(tool_args)
                        result_str = str(result)
                        all_search_results.append(
                            f"[{tool_name}: {tool_args}]\n{result_str}"
                        )
                        logger.info(f"   📥 返回 {len(result_str)} 字符")

                        # 【关键】把工具结果作为 ToolMessage 喂回 LLM
                        # 这样 LLM 在下一轮能看到结果，决定是否继续搜索
                        messages.append(
                            ToolMessage(
                                content=result_str,
                                tool_call_id=tc["id"],
                            )
                        )
                    else:
                        logger.warning(f"   ⚠️ 未知工具: {tool_name}")
                        messages.append(
                            ToolMessage(
                                content=f"错误：未知工具 {tool_name}",
                                tool_call_id=tc["id"],
                            )
                        )

            if all_search_results:
                context = (
                    "\n联网搜索结果（供分析参考）：\n"
                    + "\n---\n".join(all_search_results)
                )
                logger.info(
                    f"🔍 [Phase 1] 共完成 {len(all_search_results)} 次工具调用，"
                    f"上下文 {len(context)} 字符"
                )
                return context

        except Exception as e:
            logger.warning(f"⚠️  [Phase 1] Tool-calling 出错: {e}")

        logger.info("🔍 [Phase 1] 无搜索结果")
        return ""

    # ==================================================================
    # Phase 2: Structured Output（结构化分析）
    # ==================================================================
    async def _phase2_structured(self, params: dict) -> dict:
        """Phase 2: 使用 with_structured_output 获取结构化分析结果"""
        logger.info("🤖 [Phase 2] 调用 LLM 结构化分析...")

        # 注入前者prompt到llm中
        chain = self.analysis_prompt | self.structured_llm
        result: AnalysisResult = await chain.ainvoke(params)

        logger.debug(f"📥 结构化输出结果: {result}")
        return result.model_dump()

    async def _phase2_fallback(self, params: dict) -> dict:
        """Phase 2 回退：让 LLM 输出 JSON 字符串并手动解析"""
        logger.info("🤖 [Phase 2] 调用 LLM 分析 (fallback JSON)...")

        chain = self.fallback_prompt | self.llm
        response = await chain.ainvoke(params)
        
        logger.debug(f"📥 LLM 原始响应:\n{response.content[:300]}...")
        
        try:
            content = response.content.strip()
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:].strip()
            
            result = json.loads(content)
            validated = AnalysisResult.model_validate(result)
            return validated.model_dump()

        except (json.JSONDecodeError, Exception) as e:
            logger.warning(f"⚠️  JSON 解析/校验失败: {e}")
            logger.info("📌 将作为普通问题处理")
            return {
                "type": "general",
                "response": response.content,
                "agents_to_call": [],
                "requirements": None,
            }

    # ==================================================================
    # 资源清理
    # ==================================================================
    async def cleanup(self) -> None:
        """清理资源（关闭 MCP 连接）

        在应用关闭时调用，终止 MCP Server 子进程。
        如果使用 bind_tools 模式，此方法无操作。
        """
        if _USE_MCP and self._mcp_clients:
            for client in self._mcp_clients:
                if client.connected:
                    await client.close()
            logger.info("🧹 AnalyzerAgent 所有 MCP 连接已清理")

    # ==================================================================
    # 日志
    # ==================================================================
    @staticmethod
    def _log_result(analysis: dict) -> None:
        """统一的分析结果日志"""
        logger.info("✅ 分析结果:")
        logger.info(f"   📌 类型: {analysis.get('type')}")

        if analysis.get("type") == "generate_exam":
            req = analysis.get("requirements") or {}
            logger.info(f"   📝 主题: {req.get('topic')}")
            logger.info(f"   📊 单选题: {req.get('multiple_choice_count', 0)} 道")
            logger.info(f"   📊 填空题: {req.get('fill_blank_count', 0)} 道")
            logger.info(f"   📊 解答题: {req.get('essay_count', 0)} 道")
            logger.info(f"   🎯 难度: {req.get('difficulty')}")
            logger.info(
                f"   🖼️  配图: {'✅ 需要' if req.get('need_illustration') else '❌ 不需要'}"
            )
            logger.info(f"   📋 调用Agent: {analysis.get('agents_to_call', [])}")
        else:
            resp = analysis.get("response", "")
            logger.info(f"   💭 回复: {resp[:50] if resp else '(空)'}...")
    
    def should_continue(self, state: Dict[str, Any]) -> bool:
        """分析完成后继续"""
        return True
