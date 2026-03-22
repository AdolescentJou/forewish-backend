"""LangGraph State 定义 - 支持并发更新"""

from typing import TypedDict, Any, List, Dict


class AgentState(TypedDict, total=False):
    """Agent 工作流状态
    
    使用 TypedDict，字段可选（total=False）
    LangGraph 会自动处理并发更新
    """
    # 消息列表
    messages: List[Dict[str, str]]
    
    # 历史汇总
    summary: str
    
    # 分析结果
    analysis_result: Dict[str, Any]
    
    # 三个生成节点的输出（并发更新）
    multiple_choice_questions: str
    fill_blank_questions: str
    essay_questions: str
    
    # 最终响应
    final_response: str
    
    # RAG 知识库检索结果（供出题 Agent 参考）
    rag_context: str

    # 上下文信息
    context: Dict[str, Any]

