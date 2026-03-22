"""试卷相关的 Pydantic 模型 (API 请求/响应)"""

from pydantic import BaseModel, Field
from typing import Optional, List, Any
from datetime import datetime
from enum import Enum


class ExamStatus(str, Enum):
    """试卷状态枚举"""
    DRAFT = "draft"
    PUBLISHED = "published"
    ARCHIVED = "archived"


# ==================== 请求模型 ====================

class ExamCreateRequest(BaseModel):
    """创建试卷请求"""
    title: str = Field(..., max_length=255, description="试卷标题")
    topic: str = Field(..., max_length=255, description="试卷主题/知识点")
    subject: Optional[str] = Field(None, max_length=100, description="学科")
    grade: Optional[str] = Field(None, max_length=50, description="年级")
    difficulty: str = Field(default="中等", description="难度级别: 简单/中等/困难")
    description: Optional[str] = Field(None, description="试卷描述")

    multiple_choice_count: int = Field(default=0, ge=0, le=50, description="单选题数量")
    fill_blank_count: int = Field(default=0, ge=0, le=30, description="填空题数量")
    essay_count: int = Field(default=0, ge=0, le=10, description="解答题数量")

    total_score: float = Field(default=100.0, ge=0, description="试卷总分")
    multiple_choice_score: Optional[float] = Field(None, ge=0, description="单选题总分")
    fill_blank_score: Optional[float] = Field(None, ge=0, description="填空题总分")
    essay_score: Optional[float] = Field(None, ge=0, description="解答题总分")

    content: Optional[str] = Field(None, description="完整试卷内容")
    multiple_choice_content: Optional[str] = Field(None, description="单选题内容")
    fill_blank_content: Optional[str] = Field(None, description="填空题内容")
    essay_content: Optional[str] = Field(None, description="解答题内容")
    answer_content: Optional[str] = Field(None, description="参考答案")

    file_path: Optional[str] = Field(None, description="文件路径")
    file_name: Optional[str] = Field(None, description="文件名")

    additional_requirements: Optional[str] = Field(None, description="额外要求")
    tags: Optional[List[str]] = Field(None, description="标签列表")
    metadata_info: Optional[dict] = Field(None, description="额外元数据")

    status: ExamStatus = Field(default=ExamStatus.DRAFT, description="试卷状态")
    created_by: Optional[str] = Field(None, description="创建者")
    session_id: Optional[str] = Field(None, description="关联会话ID")


class ExamUpdateRequest(BaseModel):
    """更新试卷请求（所有字段可选）"""
    title: Optional[str] = Field(None, max_length=255, description="试卷标题")
    topic: Optional[str] = Field(None, max_length=255, description="试卷主题/知识点")
    subject: Optional[str] = Field(None, max_length=100, description="学科")
    grade: Optional[str] = Field(None, max_length=50, description="年级")
    difficulty: Optional[str] = Field(None, description="难度级别")
    description: Optional[str] = Field(None, description="试卷描述")

    multiple_choice_count: Optional[int] = Field(None, ge=0, description="单选题数量")
    fill_blank_count: Optional[int] = Field(None, ge=0, description="填空题数量")
    essay_count: Optional[int] = Field(None, ge=0, description="解答题数量")

    total_score: Optional[float] = Field(None, ge=0, description="试卷总分")
    multiple_choice_score: Optional[float] = Field(None, ge=0, description="单选题总分")
    fill_blank_score: Optional[float] = Field(None, ge=0, description="填空题总分")
    essay_score: Optional[float] = Field(None, ge=0, description="解答题总分")

    content: Optional[str] = Field(None, description="完整试卷内容")
    multiple_choice_content: Optional[str] = Field(None, description="单选题内容")
    fill_blank_content: Optional[str] = Field(None, description="填空题内容")
    essay_content: Optional[str] = Field(None, description="解答题内容")
    answer_content: Optional[str] = Field(None, description="参考答案")

    file_path: Optional[str] = Field(None, description="文件路径")
    file_name: Optional[str] = Field(None, description="文件名")

    additional_requirements: Optional[str] = Field(None, description="额外要求")
    tags: Optional[List[str]] = Field(None, description="标签列表")
    metadata_info: Optional[dict] = Field(None, description="额外元数据")

    status: Optional[ExamStatus] = Field(None, description="试卷状态")


class ExamQueryRequest(BaseModel):
    """试卷查询/筛选请求"""
    topic: Optional[str] = Field(None, description="按主题筛选（模糊匹配）")
    subject: Optional[str] = Field(None, description="按学科筛选")
    grade: Optional[str] = Field(None, description="按年级筛选")
    difficulty: Optional[str] = Field(None, description="按难度筛选")
    status: Optional[ExamStatus] = Field(None, description="按状态筛选")
    created_by: Optional[str] = Field(None, description="按创建者筛选")
    keyword: Optional[str] = Field(None, description="关键词搜索（标题/主题）")
    tags: Optional[List[str]] = Field(None, description="按标签筛选")

    page: int = Field(default=1, ge=1, description="页码")
    page_size: int = Field(default=10, ge=1, le=100, description="每页数量")
    sort_by: str = Field(default="created_at", description="排序字段")
    sort_order: str = Field(default="desc", description="排序方向: asc/desc")


# ==================== 响应模型 ====================

class ExamResponse(BaseModel):
    """试卷响应（完整信息）"""
    id: int
    exam_id: str
    title: str
    topic: str
    subject: Optional[str] = None
    grade: Optional[str] = None
    difficulty: str
    description: Optional[str] = None

    file_path: Optional[str] = None
    file_name: Optional[str] = None

    additional_requirements: Optional[str] = None
    tags: Optional[List[str]] = None
    metadata_info: Optional[dict] = None

    status: str
    created_by: Optional[str] = None
    session_id: Optional[str] = None

    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ExamListItem(BaseModel):
    """试卷列表项（简要信息，不含完整内容）"""
    id: int
    exam_id: str
    title: str
    topic: str
    subject: Optional[str] = None
    grade: Optional[str] = None
    difficulty: str

    file_path: Optional[str] = None
    file_name: Optional[str] = None

    status: str
    tags: Optional[List[str]] = None
    created_by: Optional[str] = None

    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ExamListResponse(BaseModel):
    """试卷列表响应（带分页）"""
    total: int = Field(..., description="总记录数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页数量")
    total_pages: int = Field(..., description="总页数")
    items: List[ExamListItem] = Field(..., description="试卷列表")


class ExamDeleteResponse(BaseModel):
    """删除试卷响应"""
    message: str
    exam_id: str

