"""试卷生成工作流 - 基于 LangGraph 的多Agent协作生成试卷

使用方法（由 MainAgent 的 execute_skill 工具自动调用）：
    from app.skills.exam_generation.scripts.generate_exam import execute, execute_stream

    # 非流式执行
    result = await execute(context)

    # 流式执行
    async for chunk in execute_stream(context):
        process(chunk)

内部工作流程：
  0. (可选) RAG 检索：从知识库检索相关资料，供后续 Agent 参考
  1. analyzer: 分析用户的出题需求（含联网搜索增强）
  2. 根据分析结果，使用 Send 并行触发需要的题型生成 Agent
  3. illustration: 为标注了[需要配图]的题目生成插图
  4. aggregator: 汇总结果，保存文件和数据库
"""

from typing import Dict, Any, List, AsyncGenerator

from langgraph.graph import StateGraph, END, START
from langgraph.types import Send
from loguru import logger

from app.models.state import AgentState
from app.agents import (
    AnalyzerAgent,
    MultipleChoiceAgent,
    FillBlankAgent,
    EssayAgent,
    IllustrationAgent,
    AggregatorAgent,
)


# ======================================================================
# 工作流实现（内部类，懒加载单例）
# ======================================================================


class _ExamWorkflow:
    """试卷生成 LangGraph 工作流

    基于 LangGraph 编排多个 Agent 协作完成试卷生成：
    - AnalyzerAgent: 分析出题需求（两阶段：Tool-calling + 结构化输出）
    - MultipleChoiceAgent / FillBlankAgent / EssayAgent: 并行生成各题型
    - IllustrationAgent: 为需要配图的题目生成插图
    - AggregatorAgent: 汇总整合 + 保存文件 + 写入数据库
    """

    _instance = None

    @classmethod
    def get_instance(cls) -> "_ExamWorkflow":
        """懒加载单例，首次调用时初始化 Agents 和 LangGraph"""
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        logger.info("🔧 [generate_exam] 初始化子 Agent...")

        # 初始化子 Agent
        self.analyzer_agent = AnalyzerAgent()
        self.multiple_choice_agent = MultipleChoiceAgent()
        self.fill_blank_agent = FillBlankAgent()
        self.essay_agent = EssayAgent()
        self.illustration_agent = IllustrationAgent()
        self.aggregator_agent = AggregatorAgent()

        # 构建 LangGraph 工作流
        logger.info("🔧 [generate_exam] 构建 LangGraph 工作流...")
        self.graph = self._build_graph()
        logger.info("✅ [generate_exam] 初始化完成")

    # ==================================================================
    # LangGraph 工作流构建
    # ==================================================================

    def _build_graph(self) -> StateGraph:
        """构建试卷生成的 LangGraph 工作流

        工作流程：
        1. analyzer: 分析用户出题需求
        2. 根据分析结果：
           - 如果是生成试卷，使用 Send 并行触发需要的生成Agent
           - 如果是普通问题（兜底），直接到 aggregator
        3. 三个生成Agent并行执行，完成后汇总到 illustration
        4. illustration: 为标注了[需要配图]的题目生成配图
        5. aggregator: 汇总结果并返回
        """
        workflow = StateGraph(AgentState)

        # 添加节点
        workflow.add_node("analyzer", self._analyzer_node)
        workflow.add_node("multiple_choice", self._multiple_choice_node)
        workflow.add_node("fill_blank", self._fill_blank_node)
        workflow.add_node("essay", self._essay_node)
        workflow.add_node("illustration", self._illustration_node)
        workflow.add_node("aggregator", self._aggregator_node)

        # 设置流程：从 analyzer 开始
        workflow.add_edge(START, "analyzer")

        # analyzer 之后使用条件路由
        workflow.add_conditional_edges(
            "analyzer",
            self._route_after_analysis,
        )

        # 三个生成Agent完成后 → illustration → aggregator → END
        workflow.add_edge("multiple_choice", "illustration")
        workflow.add_edge("fill_blank", "illustration")
        workflow.add_edge("essay", "illustration")
        workflow.add_edge("illustration", "aggregator")
        workflow.add_edge("aggregator", END)

        return workflow.compile()

    # ==================================================================
    # 节点方法
    # ==================================================================

    async def _analyzer_node(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """问题分析节点"""
        return await self.analyzer_agent.process(state)

    async def _multiple_choice_node(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """单选题生成节点"""
        return await self.multiple_choice_agent.process(state)

    async def _fill_blank_node(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """填空题生成节点"""
        return await self.fill_blank_agent.process(state)

    async def _essay_node(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """解答题生成节点"""
        return await self.essay_agent.process(state)

    async def _illustration_node(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """试题配图节点"""
        return await self.illustration_agent.process(state)

    async def _aggregator_node(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """结果汇总节点"""
        return await self.aggregator_agent.process(state)

    # ==================================================================
    # 路由逻辑
    # ==================================================================

    def _route_after_analysis(self, state: Dict[str, Any]) -> str | List[Send]:
        """根据分析结果路由到相应的处理流程

        返回值：
        - str: 单个目标节点（串行执行）
        - List[Send]: Send 对象列表（并行执行）⚡
        """
        analysis = state.get("analysis_result", {})
        question_type = analysis.get("type", "general")

        logger.info("🔀 [generate_exam] 路由决策:")
        logger.info(f"   问题类型: {question_type}")

        if question_type == "generate_exam":
            # 根据 agents_to_call 决定实际需要并行执行的 Agent
            agents_to_call = analysis.get("agents_to_call", [])

            # 如果 agents_to_call 为空，则根据 requirements 中的数量自动判断
            if not agents_to_call:
                requirements = analysis.get("requirements") or {}
                if requirements.get("multiple_choice_count", 0) > 0:
                    agents_to_call.append("multiple_choice")
                if requirements.get("fill_blank_count", 0) > 0:
                    agents_to_call.append("fill_blank")
                if requirements.get("essay_count", 0) > 0:
                    agents_to_call.append("essay")

            # 兜底：如果仍然为空，默认全部执行
            if not agents_to_call:
                agents_to_call = ["multiple_choice", "fill_blank", "essay"]

            logger.info(f"   ⚡ LangGraph 将并行执行: {agents_to_call}")

            # 返回 Send 对象列表触发并行
            return [Send(agent, state) for agent in agents_to_call]
        else:
            # 兜底：如果 AnalyzerAgent 判定为非试卷生成，走 aggregator 直接回复
            logger.info("   ➡️  路由到: aggregator (非试卷生成请求)")
            return "aggregator"


# ======================================================================
# 模块级入口函数（供 ScriptSkillAdapter 调用）
# ======================================================================


def _build_initial_state(context: Dict[str, Any]) -> Dict[str, Any]:
    """构建 LangGraph 初始状态"""
    return {
        "messages": context.get("messages", []),
        "summary": context.get("summary", ""),
        "analysis_result": {},
        "multiple_choice_questions": "",
        "fill_blank_questions": "",
        "essay_questions": "",
        "final_response": "",
        "rag_context": "",
        "context": context.get("context", {}),
    }


async def _retrieve_rag_context(
    knowledge_base_ids: List[str],
    query: str,
) -> str:
    """从知识库检索相关资料，格式化为 Agent 可读的参考材料

    Args:
        knowledge_base_ids: 知识库 ID 列表
        query: 检索查询（通常是试卷主题）

    Returns:
        格式化后的参考材料文本，无结果时返回空字符串
    """
    from app.database import get_session_factory
    from app.rag.services.retrieval_service import get_retrieval_service
    from app.rag.models.schemas import SearchRequest

    logger.info(f"📚 [RAG] 开始知识库检索: kb_ids={knowledge_base_ids}, query='{query}'")

    retrieval_service = get_retrieval_service()
    search_request = SearchRequest(
        query=query,
        top_k=5,
        kb_ids=knowledge_base_ids,
    )

    session_factory = get_session_factory()
    async with session_factory() as db:
        if len(knowledge_base_ids) == 1:
            result = await retrieval_service.search(db, knowledge_base_ids[0], search_request)
        else:
            result = await retrieval_service.search_across(db, search_request)

    if not result.items:
        logger.info("📚 [RAG] 未检索到相关资料")
        return ""

    # 格式化为 Agent 友好的参考材料
    lines = [
        f"以下是从知识库中检索到的 {len(result.items)} 条相关参考资料：",
        "",
    ]
    for i, item in enumerate(result.items, 1):
        content = item.parent_content or item.content
        lines.append(f"--- 参考资料 [{i}] ---")
        lines.append(f"来源文档：{item.document_name or '未知'}")
        lines.append(f"所属知识库：{item.kb_id}")
        lines.append(f"相似度：{item.score:.4f}")
        lines.append(f"内容：")
        lines.append(content)
        lines.append("")

    rag_text = "\n".join(lines)
    logger.info(f"📚 [RAG] 检索完成，共 {len(result.items)} 条，{len(rag_text)} 字符")
    return rag_text


async def execute(context: Dict[str, Any]) -> Dict[str, Any]:
    """执行试卷生成

    Args:
        context: 包含 messages, summary, context 等信息

    Returns:
        {"response": "...", "saved_file_path": "..."}
    """
    logger.info("\n" + "📝" * 20)
    logger.info("🚀 [generate_exam] 开始执行")
    logger.info("📝" * 20)

    workflow = _ExamWorkflow.get_instance()
    initial_state = _build_initial_state(context)

    # 如果指定了知识库，先执行 RAG 检索
    kb_ids = context.get("context", {}).get("knowledge_base_ids")
    if kb_ids:
        messages = context.get("messages", [])
        query = messages[-1].get("content", "") if messages else ""
        rag_context = await _retrieve_rag_context(kb_ids, query)
        initial_state["rag_context"] = rag_context

    # 执行 LangGraph 工作流
    result = await workflow.graph.ainvoke(initial_state)

    logger.info("✅ [generate_exam] 执行完成")
    logger.info(f"📝 试卷长度: {len(result.get('final_response', ''))} 字")

    return {
        "response": result.get("final_response", "抱歉，我无法生成试卷。请提供更具体的要求。"),
        "saved_file_path": result.get("saved_file_path"),
    }


async def execute_stream(
    context: Dict[str, Any],
) -> AsyncGenerator[Dict[str, Any], None]:
    """流式执行试卷生成

    通过 LangGraph 的 astream_events 实现逐token流式输出。

    Yields:
        流式事件字典
    """
    logger.info("\n" + "📝" * 20)
    logger.info("🚀 [generate_exam] 开始流式执行")
    logger.info("📝" * 20)

    workflow = _ExamWorkflow.get_instance()
    initial_state = _build_initial_state(context)

    # 如果指定了知识库，先执行 RAG 检索
    kb_ids = context.get("context", {}).get("knowledge_base_ids")
    if kb_ids:
        messages = context.get("messages", [])
        query = messages[-1].get("content", "") if messages else ""
        rag_context = await _retrieve_rag_context(kb_ids, query)
        initial_state["rag_context"] = rag_context
        yield {"type": "status", "content": f"已从知识库检索到相关参考资料（{len(rag_context)} 字符）"}

    has_streamed = False
    saved_file_path = None
    final_response = ""

    try:
        async for event in workflow.graph.astream_events(initial_state, version="v2"):
            kind = event["event"]
            node = event.get("metadata", {}).get("langgraph_node", "")

            # 1. 节点开始执行时，发送状态提示
            if kind == "on_chain_start":
                node_tips = {
                    "analyzer": "正在分析出题需求...",
                    "multiple_choice": "正在生成单选题...",
                    "fill_blank": "正在生成填空题...",
                    "essay": "正在生成解答题...",
                    "illustration": "正在为题目生成配图...",
                    "aggregator": "正在汇总试卷内容...",
                }
                if tip := node_tips.get(node):
                    yield {"type": "status", "content": tip}

            # 2. 捕获所有节点的流式输出
            elif kind == "on_chat_model_stream":
                chunk = event["data"]["chunk"]
                if hasattr(chunk, "content") and chunk.content:
                    has_streamed = True
                    yield {
                        "type": "token",
                        "node": node,
                        "content": chunk.content,
                    }

            # 3. 捕获聚合器结束事件
            elif kind == "on_chain_end":
                if node == "aggregator":
                    output = event.get("data", {}).get("output", {})
                    if isinstance(output, dict):
                        saved_file_path = output.get(
                            "saved_file_path", saved_file_path
                        )
                        final_response = output.get(
                            "final_response", final_response
                        )

        # 兜底返回完整响应（无流式输出时）
        if not has_streamed and final_response:
            yield {
                "type": "token",
                "node": "aggregator",
                "content": final_response,
            }

        # 完成信号
        yield {
            "type": "done",
            "saved_file_path": saved_file_path,
            "final_response": final_response,
        }

    except Exception as e:
        logger.error(
            f"[generate_exam] 流式处理出错: {str(e)}", exc_info=True
        )
        yield {"type": "error", "content": f"处理请求时出错: {str(e)}"}

    logger.info("✅ [generate_exam] 流式执行完成")

