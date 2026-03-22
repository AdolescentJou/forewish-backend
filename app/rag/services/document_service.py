"""文档管理服务

编排文档的完整处理流水线：上传 → 解析 → 切片 → 向量化 → 入库。
同时提供文档的查询、删除等管理功能。

处理流水线由 process_document 方法编排，内部调用：
  1. Parser   — 根据文件类型选择解析器，提取纯文本
  2. Chunker  — 根据知识库配置选择切片策略，生成分段
  3. Embedding — 将分段文本向量化
  4. VectorStore — 将向量写入 ChromaDB
  5. MySQL    — 保存分段元数据到 document_chunks 表
"""

import os
import math
import uuid
from datetime import datetime
from typing import Optional, List

from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.rag.models.knowledge_base import KnowledgeBase
from app.rag.models.document import Document, DocumentChunk
from app.rag.models.schemas import (
    DocumentResponse,
    DocumentListItem,
    DocumentListResponse,
    ChunkResponse,
    ChunkListResponse,
)
from app.rag.services.parser import get_parser, ParseConfig
from app.rag.services.chunker import get_chunker, ChunkConfig
from app.rag.services.embedding_service import get_embedding_service
from app.rag.vector_store import get_vector_store


class DocumentService:
    """文档管理服务

    核心方法：
    - upload_document:   上传文件并触发处理
    - import_from_web:   从网页 URL 导入
    - process_document:  执行完整的处理流水线
    - reprocess_document: 重新处理已有文档
    """

    def __init__(self):
        """初始化文档服务，确保上传目录存在"""
        from app.config import get_settings
        settings = get_settings()
        self.upload_dir = getattr(settings, "rag_upload_dir", "./uploaded_docs")
        os.makedirs(self.upload_dir, exist_ok=True)

    # ==================== 上传 & 导入 ====================

    async def upload_document(
        self,
        db: AsyncSession,
        kb_id: str,
        file_name: str,
        file_content: bytes,
        file_type: str,
    ) -> DocumentResponse:
        """上传文档文件

        将文件保存到本地，创建文档记录，然后触发处理流水线。

        Args:
            db:           数据库 session
            kb_id:        知识库 ID
            file_name:    文件名
            file_content: 文件内容（二进制）
            file_type:    文件类型（pdf/docx/txt/md）

        Returns:
            文档信息
        """
        # 生成唯一文件名，避免冲突
        doc_id = str(uuid.uuid4())
        safe_filename = f"{doc_id}_{file_name}"
        file_path = os.path.join(self.upload_dir, safe_filename)

        # 保存文件
        with open(file_path, "wb") as f:
            f.write(file_content)

        # 创建文档记录
        document = Document(
            doc_id=doc_id,
            kb_id=kb_id,
            name=file_name,
            file_type=file_type,
            file_path=file_path,
            file_size=len(file_content),
            status="pending",
        )
        db.add(document)
        await db.flush()
        await db.refresh(document)

        logger.info(f"文档已上传: doc_id={doc_id}, name={file_name}")

        # 触发处理流水线（后台执行，不阻塞响应）
        try:
            await self.process_document(db, document)
        except Exception as e:
            logger.error(f"文档处理失败: doc_id={doc_id}, error={e}")
            document.status = "failed"
            document.error_message = str(e)
            await db.flush()

        await db.refresh(document)
        return DocumentResponse.model_validate(document)

    async def import_from_web(
        self,
        db: AsyncSession,
        kb_id: str,
        url: str,
        name: Optional[str] = None,
    ) -> DocumentResponse:
        """从网页 URL 导入文档

        Args:
            db:    数据库 session
            kb_id: 知识库 ID
            url:   网页 URL
            name:  文档名称（不填则从网页标题提取）

        Returns:
            文档信息
        """
        doc_id = str(uuid.uuid4())

        document = Document(
            doc_id=doc_id,
            kb_id=kb_id,
            name=name or url,
            file_type="url",
            source_url=url,
            status="pending",
        )
        db.add(document)
        await db.flush()
        await db.refresh(document)

        logger.info(f"网页文档已创建: doc_id={doc_id}, url={url}")

        # 触发处理流水线
        try:
            await self.process_document(db, document)
        except Exception as e:
            logger.error(f"网页文档处理失败: doc_id={doc_id}, error={e}")
            document.status = "failed"
            document.error_message = str(e)
            await db.flush()

        await db.refresh(document)
        return DocumentResponse.model_validate(document)

    # ==================== 处理流水线 ====================

    async def process_document(self, db: AsyncSession, document: Document) -> None:
        """执行完整的文档处理流水线

        这是 RAG 模块的核心方法，编排以下步骤：
        1. 获取知识库配置（解析策略、切片策略等）
        2. 解析文档 → 提取纯文本
        3. 切片 → 生成分段
        4. 向量化 → 生成 embedding
        5. 存储 → 写入向量库 + MySQL

        Args:
            db:       数据库 session
            document: 文档 ORM 对象
        """
        # 更新状态为处理中
        document.status = "processing"
        await db.flush()

        # ---- 1. 获取知识库配置 ----
        kb_stmt = select(KnowledgeBase).where(
            and_(KnowledgeBase.kb_id == document.kb_id, KnowledgeBase.is_deleted == False)
        )
        kb_result = await db.execute(kb_stmt)
        kb = kb_result.scalar_one_or_none()

        if kb is None:
            raise ValueError(f"知识库不存在: {document.kb_id}")

        # ---- 2. 解析文档 ----
        parse_config = ParseConfig(
            parse_image=kb.parse_image,
            parse_image_text=kb.parse_image_text,
            parse_table=kb.parse_table,
        )
        parser = get_parser(document.file_type)
        source = document.source_url if document.file_type == "url" else document.file_path
        parse_result = await parser.parse(source, parse_config)

        # 如果是网页且没有自定义名称，使用网页标题
        if document.file_type == "url" and document.name == document.source_url:
            title = parse_result.metadata.get("title")
            if title:
                document.name = title

        if not parse_result.text.strip():
            raise ValueError("文档解析结果为空")

        # ---- 3. 切片 ----
        chunk_config = ChunkConfig(
            chunk_size=kb.chunk_size,
            chunk_overlap=kb.chunk_overlap,
        )
        chunker = get_chunker(kb.chunk_strategy)
        chunk_items = await chunker.chunk(parse_result.text, chunk_config)

        if not chunk_items:
            raise ValueError("切片结果为空")

        # ---- 4. 向量化 ----
        # 只对需要检索的 chunk 生成向量
        # FAQ 模式下 question 和 answer 都需要向量化
        # 父子模式下只对 child 段向量化（parent 段不直接参与检索）
        texts_to_embed = []
        embed_indices = []

        for i, item in enumerate(chunk_items):
            if item.chunk_type == "parent":
                # 父段不做向量化（它通过子段关联被召回）
                continue
            texts_to_embed.append(item.content)
            embed_indices.append(i)

        embedding_service = get_embedding_service()
        embeddings = await embedding_service.embed_texts(texts_to_embed)

        # ---- 5. 存储 ----
        vector_store = get_vector_store()

        # 5a. 保存到 MySQL（所有 chunk，包括 parent）
        chunk_records = []
        # 用于记录 parent chunk 的 chunk_id，子段需要引用
        parent_chunk_ids = {}

        for item in chunk_items:
            chunk = DocumentChunk(
                doc_id=document.doc_id,
                kb_id=document.kb_id,
                content=item.content,
                chunk_index=item.chunk_index,
                chunk_type=item.chunk_type,
                token_count=item.token_count,
                metadata_info=item.metadata if item.metadata else None,
            )

            if item.chunk_type == "parent":
                parent_chunk_ids[item.chunk_index] = chunk.chunk_id

            # 子段设置 parent_chunk_id
            if item.chunk_type == "child" and item.parent_index is not None:
                chunk.parent_chunk_id = parent_chunk_ids.get(item.parent_index)

            db.add(chunk)
            chunk_records.append(chunk)

        await db.flush()

        # 刷新后获取生成的 chunk_id
        for chunk in chunk_records:
            await db.refresh(chunk)

        # 5b. 保存到向量库（只有非 parent 类型的 chunk）
        vector_chunk_ids = []
        vector_texts = []
        vector_metadatas = []

        for idx, embed_idx in enumerate(embed_indices):
            chunk = chunk_records[embed_idx]
            vector_chunk_ids.append(chunk.chunk_id)
            vector_texts.append(chunk.content)
            vector_metadatas.append({
                "doc_id": document.doc_id,
                "kb_id": document.kb_id,
                "chunk_type": chunk.chunk_type,
                "chunk_index": chunk.chunk_index,
            })

        if vector_chunk_ids:
            await vector_store.add_documents(
                kb_id=document.kb_id,
                chunk_ids=vector_chunk_ids,
                texts=vector_texts,
                embeddings=embeddings,
                metadatas=vector_metadatas,
            )

        # ---- 6. 更新文档状态 ----
        total_tokens = sum(item.token_count for item in chunk_items)
        document.status = "completed"
        document.chunk_count = len(chunk_items)
        document.token_count = total_tokens
        document.metadata_info = parse_result.metadata
        await db.flush()

        # 更新知识库文档计数
        from app.rag.services.knowledge_base_service import get_kb_service
        kb_service = get_kb_service()
        await kb_service.increment_document_count(db, document.kb_id, 1)

        logger.info(
            f"文档处理完成: doc_id={document.doc_id}, "
            f"chunks={len(chunk_items)}, tokens={total_tokens}"
        )

    # ==================== 查询 ====================

    async def get_document(
        self, db: AsyncSession, kb_id: str, doc_id: str
    ) -> Optional[DocumentResponse]:
        """获取文档详情"""
        stmt = select(Document).where(
            and_(
                Document.doc_id == doc_id,
                Document.kb_id == kb_id,
                Document.is_deleted == False,
            )
        )
        result = await db.execute(stmt)
        doc = result.scalar_one_or_none()

        if doc is None:
            return None
        return DocumentResponse.model_validate(doc)

    async def get_document_list(
        self,
        db: AsyncSession,
        kb_id: str,
        page: int = 1,
        page_size: int = 10,
        status: Optional[str] = None,
    ) -> DocumentListResponse:
        """分页查询文档列表"""
        conditions = [
            Document.kb_id == kb_id,
            Document.is_deleted == False,
        ]
        if status:
            conditions.append(Document.status == status)

        where_clause = and_(*conditions)

        # 总数
        count_stmt = select(func.count()).select_from(Document).where(where_clause)
        total = (await db.execute(count_stmt)).scalar()

        # 分页
        offset = (page - 1) * page_size
        stmt = (
            select(Document)
            .where(where_clause)
            .order_by(Document.created_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        result = await db.execute(stmt)
        docs = result.scalars().all()

        items = [DocumentListItem.model_validate(doc) for doc in docs]
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        return DocumentListResponse(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            items=items,
        )

    async def get_document_chunks(
        self,
        db: AsyncSession,
        kb_id: str,
        doc_id: str,
        page: int = 1,
        page_size: int = 20,
    ) -> ChunkListResponse:
        """获取文档的分段列表"""
        conditions = [
            DocumentChunk.doc_id == doc_id,
            DocumentChunk.kb_id == kb_id,
        ]
        where_clause = and_(*conditions)

        count_stmt = select(func.count()).select_from(DocumentChunk).where(where_clause)
        total = (await db.execute(count_stmt)).scalar()

        offset = (page - 1) * page_size
        stmt = (
            select(DocumentChunk)
            .where(where_clause)
            .order_by(DocumentChunk.chunk_index.asc())
            .offset(offset)
            .limit(page_size)
        )
        result = await db.execute(stmt)
        chunks = result.scalars().all()

        items = [ChunkResponse.model_validate(chunk) for chunk in chunks]
        total_pages = math.ceil(total / page_size) if total > 0 else 0

        return ChunkListResponse(
            total=total,
            page=page,
            page_size=page_size,
            total_pages=total_pages,
            items=items,
        )

    # ==================== 删除 ====================

    async def delete_document(
        self, db: AsyncSession, kb_id: str, doc_id: str
    ) -> bool:
        """删除文档

        同时清理：
        1. MySQL 中的文档记录（软删除）
        2. MySQL 中的 chunk 记录
        3. 向量库中的向量
        4. 本地文件

        Args:
            db:     数据库 session
            kb_id:  知识库 ID
            doc_id: 文档 ID

        Returns:
            是否成功
        """
        stmt = select(Document).where(
            and_(
                Document.doc_id == doc_id,
                Document.kb_id == kb_id,
                Document.is_deleted == False,
            )
        )
        result = await db.execute(stmt)
        doc = result.scalar_one_or_none()

        if doc is None:
            return False

        # 获取所有 chunk_id 用于清理向量库
        chunk_stmt = select(DocumentChunk.chunk_id).where(
            and_(DocumentChunk.doc_id == doc_id, DocumentChunk.kb_id == kb_id)
        )
        chunk_result = await db.execute(chunk_stmt)
        chunk_ids = [row[0] for row in chunk_result.all()]

        # 清理向量库
        if chunk_ids:
            vector_store = get_vector_store()
            await vector_store.delete_documents(kb_id, chunk_ids)

        # 软删除文档记录
        doc.is_deleted = True
        doc.deleted_at = datetime.now()
        await db.flush()

        # 删除本地文件
        if doc.file_path and os.path.exists(doc.file_path):
            try:
                os.remove(doc.file_path)
            except OSError as e:
                logger.warning(f"删除文件失败: {doc.file_path}, error={e}")

        # 更新知识库文档计数
        from app.rag.services.knowledge_base_service import get_kb_service
        kb_service = get_kb_service()
        await kb_service.increment_document_count(db, kb_id, -1)

        logger.info(f"文档已删除: doc_id={doc_id}, chunks={len(chunk_ids)}")
        return True

    # ==================== 重新处理 ====================

    async def reprocess_document(
        self, db: AsyncSession, kb_id: str, doc_id: str
    ) -> Optional[DocumentResponse]:
        """重新处理文档

        清理旧的 chunk 和向量后重新走一遍处理流水线。
        适用场景：修改了知识库的切片策略后需要重新生成分段。
        """
        stmt = select(Document).where(
            and_(
                Document.doc_id == doc_id,
                Document.kb_id == kb_id,
                Document.is_deleted == False,
            )
        )
        result = await db.execute(stmt)
        doc = result.scalar_one_or_none()

        if doc is None:
            return None

        # 清理旧的 chunk
        chunk_stmt = select(DocumentChunk).where(
            and_(DocumentChunk.doc_id == doc_id, DocumentChunk.kb_id == kb_id)
        )
        chunk_result = await db.execute(chunk_stmt)
        old_chunks = chunk_result.scalars().all()

        old_chunk_ids = [c.chunk_id for c in old_chunks]

        # 清理向量库中的旧向量
        if old_chunk_ids:
            vector_store = get_vector_store()
            await vector_store.delete_documents(kb_id, old_chunk_ids)

        # 删除 MySQL 中的旧 chunk 记录
        for chunk in old_chunks:
            await db.delete(chunk)
        await db.flush()

        # 重新处理
        doc.status = "pending"
        doc.chunk_count = 0
        doc.token_count = 0
        doc.error_message = None
        await db.flush()

        try:
            await self.process_document(db, doc)
        except Exception as e:
            logger.error(f"重新处理失败: doc_id={doc_id}, error={e}")
            doc.status = "failed"
            doc.error_message = str(e)
            await db.flush()

        await db.refresh(doc)
        return DocumentResponse.model_validate(doc)


# 全局单例
_doc_service = None


def get_doc_service() -> DocumentService:
    """获取文档服务单例"""
    global _doc_service
    if _doc_service is None:
        _doc_service = DocumentService()
    return _doc_service
