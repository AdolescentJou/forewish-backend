"""数据模型定义"""
from pydantic import BaseModel, Field
from typing import Optional, Dict, Any, List
from datetime import datetime


class Message(BaseModel):
    """消息模型"""
    role: str = Field(..., description="消息角色: user/assistant/system")
    content: str = Field(..., description="消息内容")
    timestamp: datetime = Field(default_factory=datetime.now)


class ConversationRequest(BaseModel):
    """对话请求"""
    session_id: Optional[str] = Field(None, description="会话ID")
    message: str = Field(..., description="用户消息")
    history: Optional[List[Dict[str, str]]] = Field(
        default_factory=list, 
        description="历史消息列表，格式：[{'role': 'user', 'content': '...'}]"
    )
    context: Optional[Dict[str, Any]] = Field(default_factory=dict, description="额外上下文")
    knowledge_base_ids: Optional[List[str]] = Field(
        None,
        description="关联的知识库 ID 列表，提供后将检索知识库内容辅助生成"
    )


class ConversationResponse(BaseModel):
    """对话响应"""
    session_id: str = Field(..., description="会话ID")
    response: str = Field(..., description="AI响应")
    saved_file_path: Optional[str] = Field(None, description="保存的文件路径（如果有）")
    metadata: Optional[Dict[str, Any]] = Field(default_factory=dict, description="元数据")


class ExamGenerationRequest(BaseModel):
    """试卷生成请求"""
    session_id: Optional[str] = Field(None, description="会话ID")
    topic: str = Field(..., description="试卷主题/知识点")
    multiple_choice_count: int = Field(default=5, ge=0, le=50, description="单选题数量")
    fill_blank_count: int = Field(default=3, ge=0, le=30, description="填空题数量")
    essay_count: int = Field(default=2, ge=0, le=10, description="解答题数量")
    difficulty: str = Field(default="中等", description="难度级别：简单/中等/困难")
    additional_requirements: Optional[str] = Field(None, description="额外要求")
    save_to_file: bool = Field(default=True, description="是否保存到文件")
    knowledge_base_ids: Optional[List[str]] = Field(
        None,
        description="关联的知识库 ID 列表，提供后将检索知识库内容辅助出题"
    )


class AgentState(BaseModel):
    """Agent状态 (API 响应用)"""
    messages: List[Message] = Field(default_factory=list)
    summary: str = Field(default="", description="历史对话摘要")
    analysis_result: Dict[str, Any] = Field(default_factory=dict, description="问题分析结果")
    multiple_choice_questions: str = Field(default="", description="单选题")
    fill_blank_questions: str = Field(default="", description="填空题")
    essay_questions: str = Field(default="", description="解答题")
    final_response: str = Field(default="", description="最终响应")
    context: Dict[str, Any] = Field(default_factory=dict)
    save_to_file: bool = Field(default=False, description="是否保存到文件")


class HealthResponse(BaseModel):
    """健康检查响应"""
    status: str
    version: str
    timestamp: datetime = Field(default_factory=datetime.now)
