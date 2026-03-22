"""试卷数据库模型 (SQLAlchemy ORM)"""

import uuid
from datetime import datetime
from sqlalchemy import (
    Column, String, Text, Integer, Float,
    DateTime, Boolean, JSON, Enum as SAEnum, Index
)
from app.database import Base


class Exam(Base):
    """试卷表"""
    __tablename__ = "exams"

    # ==================== 主键与标识 ====================
    id = Column(Integer, primary_key=True, autoincrement=True, comment="自增主键")
    exam_id = Column(
        String(36), unique=True, nullable=False, default=lambda: str(uuid.uuid4()),
        comment="试卷唯一标识 (UUID)"
    )

    # ==================== 基本信息 ====================
    title = Column(String(255), nullable=False, comment="试卷标题")
    topic = Column(String(255), nullable=False, comment="试卷主题/知识点")
    subject = Column(String(100), nullable=True, comment="学科 (如: 数学、物理、英语)")
    grade = Column(String(50), nullable=True, comment="年级 (如: 高一、高二、高三)")
    difficulty = Column(String(20), nullable=False, default="中等", comment="难度级别: 简单/中等/困难")
    description = Column(Text, nullable=True, comment="试卷描述/说明")

    # # ==================== 题目数量 ====================
    # multiple_choice_count = Column(Integer, nullable=False, default=0, comment="单选题数量")
    # fill_blank_count = Column(Integer, nullable=False, default=0, comment="填空题数量")
    # essay_count = Column(Integer, nullable=False, default=0, comment="解答题数量")
    # total_question_count = Column(Integer, nullable=False, default=0, comment="总题目数")

    # # ==================== 分数设置 ====================
    # total_score = Column(Float, nullable=False, default=100.0, comment="试卷总分")
    # multiple_choice_score = Column(Float, nullable=True, comment="单选题总分")
    # fill_blank_score = Column(Float, nullable=True, comment="填空题总分")
    # essay_score = Column(Float, nullable=True, comment="解答题总分")

    # # ==================== 试卷内容 ====================
    # content = Column(Text(length=65535), nullable=True, comment="完整试卷内容 (Markdown)")
    # multiple_choice_content = Column(Text(length=65535), nullable=True, comment="单选题内容")
    # fill_blank_content = Column(Text(length=65535), nullable=True, comment="填空题内容")
    # essay_content = Column(Text(length=65535), nullable=True, comment="解答题内容")
    # answer_content = Column(Text(length=65535), nullable=True, comment="参考答案")

    # ==================== 文件关联 ====================
    file_path = Column(String(500), nullable=True, comment="关联的试卷文件路径")
    file_name = Column(String(255), nullable=True, comment="文件名")

    # ==================== 附加信息 ====================
    additional_requirements = Column(Text, nullable=True, comment="额外生成要求")
    tags = Column(JSON, nullable=True, comment="标签列表 (JSON 数组)")
    metadata_info = Column(JSON, nullable=True, comment="额外元数据 (JSON)")

    # ==================== 状态管理 ====================
    status = Column(
        SAEnum("draft", "published", "archived", name="exam_status"),
        nullable=False, default="draft", comment="试卷状态: draft/published/archived"
    )

    # ==================== 用户信息 ====================
    created_by = Column(String(100), nullable=True, comment="创建者")
    session_id = Column(String(36), nullable=True, comment="关联的会话ID")

    # ==================== 时间戳 ====================
    created_at = Column(DateTime, nullable=False, default=datetime.now, comment="创建时间")
    updated_at = Column(
        DateTime, nullable=False, default=datetime.now, onupdate=datetime.now,
        comment="更新时间"
    )

    # ==================== 软删除 ====================
    is_deleted = Column(Boolean, nullable=False, default=False, comment="是否已删除 (软删除)")
    deleted_at = Column(DateTime, nullable=True, comment="删除时间")

    # ==================== 索引 ====================
    __table_args__ = (
        Index("idx_exam_id", "exam_id"),
        Index("idx_topic", "topic"),
        Index("idx_subject", "subject"),
        Index("idx_difficulty", "difficulty"),
        Index("idx_status", "status"),
        Index("idx_created_at", "created_at"),
        Index("idx_is_deleted", "is_deleted"),
        Index("idx_created_by", "created_by"),
        {
            "mysql_engine": "InnoDB",
            "mysql_charset": "utf8mb4",
            "mysql_collate": "utf8mb4_unicode_ci",
            "comment": "试卷表",
        },
    )

    def __repr__(self):
        return f"<Exam(id={self.id}, exam_id={self.exam_id}, title={self.title})>"

