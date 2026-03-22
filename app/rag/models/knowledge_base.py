"""知识库 ORM 模型

KnowledgeBase 是 RAG 模块的核心实体，代表一个独立的知识库。
每个知识库拥有独立的文档解析配置、切片策略和向量化模型设置。

关系：
  KnowledgeBase 1 ---> N Document 1 ---> N DocumentChunk
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Integer,
    DateTime, Boolean, Enum as SAEnum, Index
)
from app.database import Base


class KnowledgeBase(Base):
    """知识库表

    存储知识库的基本信息和处理配置。
    前端「知识库操作台」的配置项直接映射到此模型的字段。
    """
    __tablename__ = "knowledge_bases"

    # ==================== 主键与标识 ====================
    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    kb_id = Column(
        String(36), unique=True, nullable=False,
        default=lambda: str(uuid.uuid4()),
        comment="知识库唯一标识 (UUID)"
    )

    # ==================== 基本信息 ====================
    name = Column(String(255), nullable=False, comment="知识库名称")
    description = Column(Text, nullable=True, comment="知识库描述")

    # ==================== 向量化配置 ====================
    # 不同的 embedding 模型会产生不同维度的向量，同一知识库内必须统一
    embedding_model = Column(
        String(100), nullable=False,
        default="text-embedding-ada-002",
        comment="向量化模型名称"
    )

    # ==================== 切片策略配置 ====================
    # 对应前端「切片方式」单选组：
    #   auto         = 自动分段与清洗（推荐）
    #   custom       = 自定义分段与清洗
    #   faq          = 自动生成 FAQ
    #   parent_child = 父子分段
    chunk_strategy = Column(
        SAEnum("auto", "custom", "faq", "parent_child", name="chunk_strategy_enum"),
        nullable=False, default="auto",
        comment="切片策略: auto/custom/faq/parent_child"
    )
    # 以下两项仅在 chunk_strategy='custom' 时生效
    chunk_size = Column(
        Integer, nullable=False, default=500,
        comment="分段长度（字符数），custom 模式下生效"
    )
    chunk_overlap = Column(
        Integer, nullable=False, default=50,
        comment="分段重叠长度，custom 模式下生效"
    )

    # ==================== 文档解析配置 ====================
    # 对应前端「文档解析策略」的三个 toggle 开关
    parse_image = Column(
        Boolean, nullable=False, default=True,
        comment="是否提取文档中的图片"
    )
    parse_image_text = Column(
        Boolean, nullable=False, default=False,
        comment="是否对图片进行 OCR 文字提取"
    )
    parse_table = Column(
        Boolean, nullable=False, default=True,
        comment="是否将表格转为结构化文本"
    )

    # ==================== 统计信息 ====================
    document_count = Column(
        Integer, nullable=False, default=0,
        comment="已录入文档数量（冗余计数，提升查询性能）"
    )

    # ==================== 状态管理 ====================
    status = Column(
        SAEnum("active", "inactive", name="kb_status_enum"),
        nullable=False, default="active",
        comment="知识库状态: active/inactive"
    )

    # ==================== 用户信息 ====================
    created_by = Column(String(100), nullable=True, comment="创建者")

    # ==================== 时间戳 ====================
    created_at = Column(DateTime, nullable=False, default=datetime.now, comment="创建时间")
    updated_at = Column(
        DateTime, nullable=False, default=datetime.now,
        onupdate=datetime.now, comment="更新时间"
    )

    # ==================== 软删除 ====================
    is_deleted = Column(Boolean, nullable=False, default=False, comment="是否已删除")
    deleted_at = Column(DateTime, nullable=True, comment="删除时间")

    # ==================== 索引 ====================
    __table_args__ = (
        Index("idx_kb_id", "kb_id"),
        Index("idx_kb_name", "name"),
        Index("idx_kb_status", "status"),
        Index("idx_kb_created_by", "created_by"),
        Index("idx_kb_is_deleted", "is_deleted"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
            "comment": "知识库表",
        },
    )

    def __repr__(self):
        return f"<KnowledgeBase(kb_id={self.kb_id}, name={self.name})>"
