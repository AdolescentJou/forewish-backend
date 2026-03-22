"""数据模型模块"""
from .schemas import (
    Message,
    ConversationRequest,
    ConversationResponse,
    ExamGenerationRequest,
    AgentState as AgentStateModel,  # Pydantic model for API
    HealthResponse
)
from .state import AgentState  # TypedDict for LangGraph
from .exam import Exam  # SQLAlchemy ORM model
from .exam_schemas import (
    ExamStatus,
    ExamCreateRequest,
    ExamUpdateRequest,
    ExamQueryRequest,
    ExamResponse,
    ExamListItem,
    ExamListResponse,
    ExamDeleteResponse,
)

__all__ = [
    "Message",
    "ConversationRequest",
    "ConversationResponse",
    "ExamGenerationRequest",
    "AgentState",
    "AgentStateModel",
    "HealthResponse",
    # 试卷数据库模型
    "Exam",
    "ExamStatus",
    "ExamCreateRequest",
    "ExamUpdateRequest",
    "ExamQueryRequest",
    "ExamResponse",
    "ExamListItem",
    "ExamListResponse",
    "ExamDeleteResponse",
]
