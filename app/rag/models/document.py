"""文档 & 文档分段 ORM 模型

Document  — 用户上传/录入的原始文档记录
DocumentChunk — 文档经过切片后的最小检索单元

处理流水线：
  上传文件 → Parser 提取文本 → Chunker 切片 → Embedding 向量化 → 写入向量库
  每一步的中间状态都通过 Document.status 追踪。

向量存储关系：
  DocumentChunk.chunk_id 与 ChromaDB 中的 document id 一一对应，
  MySQL 保存文本和元数据，ChromaDB 保存向量，通过 chunk_id 关联。
"""

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Integer,
    DateTime, Boolean, JSON, Enum as SAEnum, Index
)
from app.database import Base


class Document(Base):
    """文档表

    记录每份上传/录入的文档，追踪其处理状态。
    一个文档属于一个知识库，处理后会生成多个 DocumentChunk。
    """
    __tablename__ = "documents"

    # ==================== 主键与标识 ====================
    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    doc_id = Column(
        String(36), unique=True, nullable=False,
        default=lambda: str(uuid.uuid4()),
        comment="文档唯一标识 (UUID)"
    )

    # ==================== 所属知识库 ====================
    # 逻辑外键，通过 kb_id 关联 knowledge_bases 表
    # 不使用数据库级外键，便于后续分库分表
    kb_id = Column(
        String(36), nullable=False,
        comment="所属知识库 ID"
    )

    # ==================== 基本信息 ====================
    name = Column(String(255), nullable=False, comment="文档名称/标题")
    file_type = Column(
        SAEnum("pdf", "docx", "txt", "md", "url", name="file_type_enum"),
        nullable=False, comment="文档类型"
    )
    # 文件类型的文档存储在本地，file_path 记录路径
    file_path = Column(String(500), nullable=True, comment="文件存储路径（文件类型）")
    # 网页类型的文档记录来源 URL
    source_url = Column(String(1000), nullable=True, comment="来源 URL（网页类型）")
    file_size = Column(Integer, nullable=True, comment="文件大小（字节）")

    # ==================== 处理结果 ====================
    chunk_count = Column(
        Integer, nullable=False, default=0,
        comment="切片后的分段数量"
    )
    token_count = Column(
        Integer, nullable=False, default=0,
        comment="文档总 token 数"
    )

    # ==================== 处理状态 ====================
    # pending    → 已上传，等待处理
    # processing → 正在解析/切片/向量化
    # completed  → 处理完成，可检索
    # failed     → 处理失败
    status = Column(
        SAEnum("pending", "processing", "completed", "failed", name="doc_status_enum"),
        nullable=False, default="pending",
        comment="处理状态: pending/processing/completed/failed"
    )
    error_message = Column(Text, nullable=True, comment="处理失败时的错误信息")

    # ==================== 附加信息 ====================
    metadata_info = Column(JSON, nullable=True, comment="额外元数据（如页数、作者等）")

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
        Index("idx_doc_id", "doc_id"),
        Index("idx_doc_kb_id", "kb_id"),
        Index("idx_doc_status", "status"),
        Index("idx_doc_file_type", "file_type"),
        Index("idx_doc_is_deleted", "is_deleted"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
            "comment": "文档表",
        },
    )

    def __repr__(self):
        return f"<Document(doc_id={self.doc_id}, name={self.name}, status={self.status})>"


class DocumentChunk(Base):
    """文档分段表

    文档经过切片后的最小检索单元。
    每个 chunk 通过 chunk_id 与 ChromaDB 中的向量记录一一对应。

    chunk_type 说明：
      - text          : 普通文本段（auto/custom 模式生成）
      - faq_question  : FAQ 的问题部分
      - faq_answer    : FAQ 的回答部分
      - parent        : 父段（parent_child 模式，用于召回）
      - child         : 子段（parent_child 模式，用于检索）
    """
    __tablename__ = "document_chunks"

    # ==================== 主键与标识 ====================
    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    chunk_id = Column(
        String(36), unique=True, nullable=False,
        default=lambda: str(uuid.uuid4()),
        comment="分段唯一标识 (UUID)，同时作为向量库中的 document id"
    )

    # ==================== 关联关系 ====================
    doc_id = Column(String(36), nullable=False, comment="所属文档 ID")
    kb_id = Column(String(36), nullable=False, comment="所属知识库 ID（冗余，避免联表）")

    # ==================== 分段内容 ====================
    content = Column(Text(length=65535), nullable=False, comment="分段文本内容")
    chunk_index = Column(
        Integer, nullable=False, default=0,
        comment="在文档中的序号（从 0 开始）"
    )

    # ==================== 分段类型 ====================
    chunk_type = Column(
        SAEnum(
            "text", "faq_question", "faq_answer", "parent", "child",
            name="chunk_type_enum"
        ),
        nullable=False, default="text",
        comment="分段类型: text/faq_question/faq_answer/parent/child"
    )
    # 父子分段模式中，child 段通过此字段指向 parent 段
    parent_chunk_id = Column(
        String(36), nullable=True,
        comment="父分段 ID（仅 child 类型有值）"
    )

    # ==================== 统计信息 ====================
    token_count = Column(
        Integer, nullable=False, default=0,
        comment="该分段的 token 数"
    )

    # ==================== 附加信息 ====================
    # 存储页码、标题层级、表格标识等解析时提取的上下文信息
    metadata_info = Column(JSON, nullable=True, comment="元数据（页码、标题层级等）")

    # ==================== 时间戳 ====================
    created_at = Column(DateTime, nullable=False, default=datetime.now, comment="创建时间")

    # ==================== 索引 ====================
    __table_args__ = (
        Index("idx_chunk_id", "chunk_id"),
        Index("idx_chunk_doc_id", "doc_id"),
        Index("idx_chunk_kb_id", "kb_id"),
        Index("idx_chunk_type", "chunk_type"),
        Index("idx_chunk_parent", "parent_chunk_id"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
            "comment": "文档分段表",
        },
    )

    def __repr__(self):
        return f"<DocumentChunk(chunk_id={self.chunk_id}, doc_id={self.doc_id}, index={self.chunk_index})>"
