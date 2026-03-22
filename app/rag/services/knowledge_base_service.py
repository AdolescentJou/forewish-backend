"""知识库管理服务

提供知识库的 CRUD 操作，包括创建、查询、更新、删除。
同时管理知识库对应的向量存储集合。

使用模式与 ExamService 一致：全局单例 + 依赖注入 db session。
"""

import math
from datetime import datetime
from typing import Optional, Dict, Any

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.rag.models.knowledge_base import KnowledgeBase
from app.rag.models.schemas import (
    KBCreateRequest,
    KBUpdateRequest,
    KBResponse,
    KBListItem,
    KBListResponse,
)
from app.rag.vector_store import get_vector_store


class KnowledgeBaseService:
    """知识库管理服务

    负责知识库的全生命周期管理：
    1. 创建知识库 → 同时在向量库中创建 collection
    2. 更新配置 → 修改解析策略、切片参数等
    3. 删除知识库 → 同时清理向量库中的 collection
    """

    # ==================== 创建 ====================

    async def create_kb(self, db: AsyncSession, request: KBCreateRequest) -> KBResponse:
        """创建知识库

        同时完成两件事：
        1. 在 MySQL 中创建知识库记录
        2. 在 ChromaDB 中创建对应的 collection

        Args:
            db:      数据库 session
            request: 创建请求

        Returns:
            创建后的知识库信息
        """
        kb = KnowledgeBase(
            name=request.name,
            description=request.description,
            embedding_model=request.embedding_model,
            chunk_strategy=request.chunk_strategy.value,
            chunk_size=request.chunk_size,
            chunk_overlap=request.chunk_overlap,
            parse_image=request.parse_image,
            parse_image_text=request.parse_image_text,
            parse_table=request.parse_table,
            created_by=request.created_by,
        )

        db.add(kb)
        await db.flush()
        await db.refresh(kb)

        # 在向量库中创建 collection
        vector_store = get_vector_store()
        await vector_store.create_collection(kb.kb_id)

        logger.info(f"知识库已创建: kb_id={kb.kb_id}, name={kb.name}")
        return KBResponse.model_validate(kb)

    # ==================== 查询 ====================

    async def get_kb_by_id(self, db: AsyncSession, kb_id: str) -> Optional[KBResponse]:
        """根据 kb_id 获取知识库详情"""
        stmt = select(KnowledgeBase).where(
            and_(KnowledgeBase.kb_id == kb_id, KnowledgeBase.is_deleted == False)
        )
        result = await db.execute(stmt)
        kb = result.scalar_one_or_none()

        if kb is None:
            return None
        return KBResponse.model_validate(kb)

    async def get_kb_list(
        self,
        db: AsyncSession,
        page: int = 1,
        page_size: int = 10,
        keyword: Optional[str] = None,
        status: Optional[str] = None,
        created_by: Optional[str] = None,
    ) -> KBListResponse:
        """分页查询知识库列表

        支持按关键词（名称/描述）和状态筛选。

        Args:
            db:         数据库 session
            page:       页码（从 1 开始）
            page_size:  每页数量
            keyword:    关键词搜索
            status:     状态筛选
            created_by: 创建者筛选
        """
        conditions = [KnowledgeBase.is_deleted == False]

        if keyword:
            from sqlalchemy import or_
            conditions.append(or_(
                KnowledgeBase.name.like(f"%{keyword}%"),
                KnowledgeBase.description.like(f"%{keyword}%"),
            ))
        if status:
            conditions.append(KnowledgeBase.status == status)
        if created_by:
            conditions.append(KnowledgeBase.created_by == created_by)

        where_clause = and_(*conditions)

        # 查询总数
        count_stmt = select(func.count()).select_from(KnowledgeBase).where(where_clause)
        total = (await db.execute(count_stmt)).scalar()

        # 分页查询
        offset = (page - 1) * page_size
        stmt = (
            select(KnowledgeBase)
            .where(where_clause)
            .order_by(KnowledgeBase.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        result = await db.execute(stmt)
        kbs = result.scalars().all()

        items = [KBListItem.model_validate(kb) for kb in kbs]
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        return KBListResponse(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            items=items,
        )

    # ==================== 更新 ====================

    async def update_kb(
        self, db: AsyncSession, kb_id: str, request: KBUpdateRequest
    ) -> Optional[KBResponse]:
        """更新知识库配置

        支持部分更新：只更新请求中提供了值的字段。

        注意：更改 embedding_model 后，已有文档的向量需要重新生成，
        此处只更新配置，不自动触发重建。
        """
        stmt = select(KnowledgeBase).where(
            and_(KnowledgeBase.kb_id == kb_id, KnowledgeBase.is_deleted == False)
        )
        result = await db.execute(stmt)
        kb = result.scalar_one_or_none()

        if kb is None:
            return None

        update_data = request.model_dump(exclude_unset=True)
        # 处理枚举值
        if "chunk_strategy" in update_data and update_data["chunk_strategy"] is not None:
            update_data["chunk_strategy"] = update_data["chunk_strategy"].value
        if "status" in update_data and update_data["status"] is not None:
            update_data["status"] = update_data["status"].value

        for field, value in update_data.items():
            setattr(kb, field, value)

        await db.flush()
        await db.refresh(kb)

        logger.info(f"知识库已更新: kb_id={kb_id}")
        return KBResponse.model_validate(kb)

    # ==================== 删除 ====================

    async def delete_kb(self, db: AsyncSession, kb_id: str) -> bool:
        """删除知识库（软删除）

        同时清理向量库中的 collection。

        Args:
            db:    数据库 session
            kb_id: 知识库 ID

        Returns:
            是否成功删除
        """
        stmt = select(KnowledgeBase).where(
            and_(KnowledgeBase.kb_id == kb_id, KnowledgeBase.is_deleted == False)
        )
        result = await db.execute(stmt)
        kb = result.scalar_one_or_none()

        if kb is None:
            return False

        # 软删除
        kb.is_deleted = True
        kb.deleted_at = datetime.now()
        await db.flush()

        # 清理向量库
        vector_store = get_vector_store()
        await vector_store.delete_collection(kb_id)

        logger.info(f"知识库已删除: kb_id={kb_id}, name={kb.name}")
        return True

    # ==================== 文档计数更新 ====================

    async def increment_document_count(self, db: AsyncSession, kb_id: str, delta: int = 1) -> None:
        """更新知识库的文档计数

        Args:
            db:    数据库 session
            kb_id: 知识库 ID
            delta: 增减数量（正数增加，负数减少）
        """
        stmt = select(KnowledgeBase).where(
            and_(KnowledgeBase.kb_id == kb_id, KnowledgeBase.is_deleted == False)
        )
        result = await db.execute(stmt)
        kb = result.scalar_one_or_none()

        if kb:
            kb.document_count = max(0, kb.document_count + delta)
            await db.flush()


# 全局单例
_kb_service = None


def get_kb_service() -> KnowledgeBaseService:
    """获取知识库服务单例"""
    global _kb_service
    if _kb_service is None:
        _kb_service = KnowledgeBaseService()
    return _kb_service
