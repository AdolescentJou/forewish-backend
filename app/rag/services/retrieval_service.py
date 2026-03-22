"""检索服务

提供基于向量相似度的语义检索能力。
支持单知识库检索和跨知识库检索。

检索流程：
  1. 将用户查询文本向量化
  2. 在 ChromaDB 中做相似度搜索（Top-K）
  3. 从 MySQL 补充 chunk 的完整元数据（文档名称等）
  4. 父子分段模式下，命中子段时自动召回父段内容
  5. 返回排序后的结果
"""

from typing import List, Optional

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.rag.models.document import Document, DocumentChunk
from app.rag.models.schemas import (
    SearchRequest,
    SearchResponse,
    SearchResultItem,
)
from app.rag.services.embedding_service import get_embedding_service
from app.rag.vector_store import get_vector_store


class RetrievalService:
    """检索服务

    核心方法：
    - search:        在单个知识库中检索
    - search_across: 跨多个知识库检索
    """

    async def search(
        self,
        db: AsyncSession,
        kb_id: str,
        request: SearchRequest,
    ) -> SearchResponse:
        """在指定知识库中检索

        流程：
        1. 查询文本 → Embedding
        2. Embedding → ChromaDB 向量搜索
        3. 补充元数据（文档名称、父段内容等）
        4. 返回结果

        Args:
            db:      数据库 session
            kb_id:   知识库 ID
            request: 检索请求

        Returns:
            检索结果
        """
        # 1. 向量化查询文本
        embedding_service = get_embedding_service()
        query_embedding = await embedding_service.embed_text(request.query)

        # 2. 向量搜索
        vector_store = get_vector_store()
        raw_results = await vector_store.search(
            kb_id=kb_id,
            query_embedding=query_embedding,
            top_k=request.top_k,
            score_threshold=request.score_threshold,
        )

        if not raw_results:
            return SearchResponse(query=request.query, total=0, items=[])

        # 3. 从 MySQL 补充元数据
        chunk_ids = [r.chunk_id for r in raw_results]
        items = await self._enrich_results(db, kb_id, raw_results)

        logger.info(
            f"检索完成: kb_id={kb_id}, query='{request.query[:50]}', "
            f"命中 {len(items)} 条"
        )

        return SearchResponse(
            query=request.query,
            total=len(items),
            items=items,
        )

    async def search_across(
        self,
        db: AsyncSession,
        request: SearchRequest,
    ) -> SearchResponse:
        """跨多个知识库检索

        将查询分发到每个知识库，合并结果后按相似度排序。

        Args:
            db:      数据库 session
            request: 检索请求（kb_ids 指定要搜索的知识库列表）

        Returns:
            合并后的检索结果
        """
        if not request.kb_ids:
            return SearchResponse(query=request.query, total=0, items=[])

        # 向量化查询（只需要做一次）
        embedding_service = get_embedding_service()
        query_embedding = await embedding_service.embed_text(request.query)

        vector_store = get_vector_store()
        all_items = []

        # 在每个知识库中搜索
        for kb_id in request.kb_ids:
            raw_results = await vector_store.search(
                kb_id=kb_id,
                query_embedding=query_embedding,
                top_k=request.top_k,
                score_threshold=request.score_threshold,
            )

            if raw_results:
                items = await self._enrich_results(db, kb_id, raw_results)
                all_items.extend(items)

        # 按相似度分数降序排序，取 top_k
        all_items.sort(key=lambda x: x.score, reverse=True)
        all_items = all_items[:request.top_k]

        logger.info(
            f"跨库检索完成: kb_ids={request.kb_ids}, "
            f"query='{request.query[:50]}', 命中 {len(all_items)} 条"
        )

        return SearchResponse(
            query=request.query,
            total=len(all_items),
            items=all_items,
        )

    async def _enrich_results(
        self,
        db: AsyncSession,
        kb_id: str,
        raw_results: list,
    ) -> List[SearchResultItem]:
        """补充检索结果的元数据

        从 MySQL 查询 chunk 和 document 的详细信息，
        特别处理父子分段模式下的父段内容回溯。

        Args:
            db:          数据库 session
            kb_id:       知识库 ID
            raw_results: 向量搜索的原始结果

        Returns:
            补充完元数据的结果列表
        """
        chunk_ids = [r.chunk_id for r in raw_results]

        # 批量查询 chunk 记录
        chunk_stmt = select(DocumentChunk).where(
            DocumentChunk.chunk_id.in_(chunk_ids)
        )
        chunk_result = await db.execute(chunk_stmt)
        chunks_map = {c.chunk_id: c for c in chunk_result.scalars().all()}

        # 收集需要查询的 parent_chunk_id
        parent_ids_to_query = set()
        for chunk in chunks_map.values():
            if chunk.chunk_type == "child" and chunk.parent_chunk_id:
                parent_ids_to_query.add(chunk.parent_chunk_id)

        # 批量查询 parent chunk
        parent_map = {}
        if parent_ids_to_query:
            parent_stmt = select(DocumentChunk).where(
                DocumentChunk.chunk_id.in_(list(parent_ids_to_query))
            )
            parent_result = await db.execute(parent_stmt)
            parent_map = {c.chunk_id: c for c in parent_result.scalars().all()}

        # 收集所有涉及的 doc_id，批量查询文档名称
        doc_ids = set()
        for chunk in chunks_map.values():
            doc_ids.add(chunk.doc_id)
        doc_name_map = {}
        if doc_ids:
            doc_stmt = select(Document.doc_id, Document.name).where(
                Document.doc_id.in_(list(doc_ids))
            )
            doc_result = await db.execute(doc_stmt)
            doc_name_map = {row[0]: row[1] for row in doc_result.all()}

        # 组装结果
        items = []
        for raw in raw_results:
            chunk = chunks_map.get(raw.chunk_id)
            if not chunk:
                continue

            # 父子分段：命中子段时，返回父段内容
            parent_content = None
            if chunk.chunk_type == "child" and chunk.parent_chunk_id:
                parent = parent_map.get(chunk.parent_chunk_id)
                if parent:
                    parent_content = parent.content

            items.append(SearchResultItem(
                chunk_id=raw.chunk_id,
                doc_id=chunk.doc_id,
                kb_id=kb_id,
                content=chunk.content,
                score=raw.score,
                chunk_type=chunk.chunk_type,
                parent_content=parent_content,
                metadata_info=chunk.metadata_info,
                document_name=doc_name_map.get(chunk.doc_id),
            ))

        return items


# 全局单例
_retrieval_service = None


def get_retrieval_service() -> RetrievalService:
    """获取检索服务单例"""
    global _retrieval_service
    if _retrieval_service is None:
        _retrieval_service = RetrievalService()
    return _retrieval_service
