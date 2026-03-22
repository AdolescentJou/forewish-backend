"""RAG 模块 Pydantic 模型

定义所有 API 请求/响应的数据结构。
分为三大块：知识库（KnowledgeBase）、文档（Document）、检索（Retrieval）。
"""

from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


# ============================================================
#  枚举定义
# ============================================================

class ChunkStrategy(str, Enum):
    """切片策略枚举

    对应前端「切片方式」单选组的四个选项。
    """
    AUTO = "auto"                  # 自动分段与清洗
    CUSTOM = "custom"              # 自定义分段与清洗
    FAQ = "faq"                    # 自动生成 FAQ
    PARENT_CHILD = "parent_child"  # 父子分段

class KBStatus(str, Enum):
    """知识库状态"""
    ACTIVE = "active"
    INACTIVE = "inactive"

class DocStatus(str, Enum):
    """文档处理状态"""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"

class FileType(str, Enum):
    """支持的文档类型"""
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    MD = "md"
    URL = "url"


# ============================================================
#  知识库（KnowledgeBase）请求/响应模型
# ============================================================

class KBCreateRequest(BaseModel):
    """创建知识库请求

    对应前端「新建知识库」弹窗的所有配置项。
    """
    name: str = Field(..., max_length=255, description="知识库名称")
    description: Optional[str] = Field(None, description="知识库描述")

    # 向量化模型选择（对应前端「Embedding 模型」下拉框）
    embedding_model: str = Field(
        default="text-embedding-ada-002",
        description="向量化模型名称"
    )

    # 切片策略配置（对应前端「切片方式」单选组）
    chunk_strategy: ChunkStrategy = Field(
        default=ChunkStrategy.AUTO,
        description="切片策略"
    )
    # 以下两项仅在 chunk_strategy=custom 时需要提供
    chunk_size: int = Field(
        default=500, ge=100, le=4000,
        description="分段长度（字符数），仅 custom 模式生效"
    )
    chunk_overlap: int = Field(
        default=50, ge=0, le=500,
        description="分段重叠长度，仅 custom 模式生效"
    )

    # 文档解析策略（对应前端三个 toggle 开关）
    parse_image: bool = Field(default=True, description="是否提取图片")
    parse_image_text: bool = Field(default=False, description="是否提取图片文字（OCR）")
    parse_table: bool = Field(default=True, description="是否提取表格")

    created_by: Optional[str] = Field(None, description="创建者")


class KBUpdateRequest(BaseModel):
    """更新知识库请求（所有字段可选）"""
    name: Optional[str] = Field(None, max_length=255, description="知识库名称")
    description: Optional[str] = Field(None, description="知识库描述")
    embedding_model: Optional[str] = Field(None, description="向量化模型")
    chunk_strategy: Optional[ChunkStrategy] = Field(None, description="切片策略")
    chunk_size: Optional[int] = Field(None, ge=100, le=4000, description="分段长度")
    chunk_overlap: Optional[int] = Field(None, ge=0, le=500, description="分段重叠")
    parse_image: Optional[bool] = Field(None, description="是否提取图片")
    parse_image_text: Optional[bool] = Field(None, description="是否提取图片文字")
    parse_table: Optional[bool] = Field(None, description="是否提取表格")
    status: Optional[KBStatus] = Field(None, description="知识库状态")


class KBResponse(BaseModel):
    """知识库详情响应"""
    id: int
    kb_id: str
    name: str
    description: Optional[str] = None
    embedding_model: str
    chunk_strategy: str
    chunk_size: int
    chunk_overlap: int
    parse_image: bool
    parse_image_text: bool
    parse_table: bool
    document_count: int
    status: str
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class KBListItem(BaseModel):
    """知识库列表项（简要信息）"""
    id: int
    kb_id: str
    name: str
    description: Optional[str] = None
    embedding_model: str
    chunk_strategy: str
    document_count: int
    status: str
    created_by: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class KBListResponse(BaseModel):
    """知识库列表响应（带分页）"""
    total: int = Field(..., description="总记录数")
    page: int = Field(..., description="当前页码")
    page_size: int = Field(..., description="每页数量")
    total_pages: int = Field(..., description="总页数")
    items: List[KBListItem] = Field(..., description="知识库列表")


# ============================================================
#  文档（Document）请求/响应模型
# ============================================================

class WebImportRequest(BaseModel):
    """从网页导入文档请求"""
    url: str = Field(..., description="网页 URL")
    name: Optional[str] = Field(None, description="文档名称（不填则自动从网页标题提取）")


class DocumentResponse(BaseModel):
    """文档详情响应"""
    id: int
    doc_id: str
    kb_id: str
    name: str
    file_type: str
    file_path: Optional[str] = None
    source_url: Optional[str] = None
    file_size: Optional[int] = None
    chunk_count: int
    token_count: int
    status: str
    error_message: Optional[str] = None
    metadata_info: Optional[dict] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentListItem(BaseModel):
    """文档列表项"""
    id: int
    doc_id: str
    name: str
    file_type: str
    file_size: Optional[int] = None
    chunk_count: int
    token_count: int
    status: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class DocumentListResponse(BaseModel):
    """文档列表响应（带分页）"""
    total: int
    page: int
    page_size: int
    total_pages: int
    items: List[DocumentListItem]


class ChunkResponse(BaseModel):
    """文档分段响应"""
    chunk_id: str
    doc_id: str
    content: str
    chunk_index: int
    chunk_type: str
    parent_chunk_id: Optional[str] = None
    token_count: int
    metadata_info: Optional[dict] = None
    created_at: datetime

    class Config:
        from_attributes = True


class ChunkListResponse(BaseModel):
    """分段列表响应（带分页）"""
    total: int
    page: int
    page_size: int
    total_pages: int
    items: List[ChunkResponse]


# ============================================================
#  检索（Retrieval）请求/响应模型
# ============================================================

class SearchRequest(BaseModel):
    """知识库检索请求"""
    query: str = Field(..., min_length=1, description="检索查询文本")
    top_k: int = Field(default=5, ge=1, le=50, description="返回结果数量")
    score_threshold: float = Field(
        default=0.0, ge=0.0, le=1.0,
        description="相似度阈值（0~1），低于此值的结果会被过滤"
    )
    # 可选：跨知识库检索时，指定多个 kb_id
    kb_ids: Optional[List[str]] = Field(
        None,
        description="知识库 ID 列表（跨库检索时使用）"
    )


class SearchResultItem(BaseModel):
    """单条检索结果"""
    chunk_id: str = Field(..., description="分段 ID")
    doc_id: str = Field(..., description="所属文档 ID")
    kb_id: str = Field(..., description="所属知识库 ID")
    content: str = Field(..., description="分段文本内容")
    score: float = Field(..., description="相似度分数（越高越相关）")
    chunk_type: str = Field(..., description="分段类型")
    # 父子分段模式下，如果命中 child 段，这里会填入 parent 段的内容
    parent_content: Optional[str] = Field(
        None,
        description="父段内容（parent_child 模式下，命中子段时返回）"
    )
    metadata_info: Optional[dict] = Field(None, description="元数据")
    document_name: Optional[str] = Field(None, description="所属文档名称")


class SearchResponse(BaseModel):
    """检索结果响应"""
    query: str = Field(..., description="原始查询")
    total: int = Field(..., description="命中结果总数")
    items: List[SearchResultItem] = Field(..., description="检索结果列表")
