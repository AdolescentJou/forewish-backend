"""文档管理 API 路由

提供文档的上传、网页导入、查询、删除、重新处理等接口。
文档上传后会自动触发处理流水线（解析 → 切片 → 向量化 → 入库）。
"""

import os
from fastapi import APIRouter, HTTPException, Depends, Query, UploadFile, File
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.database import get_db_session
from app.rag.services.document_service import get_doc_service
from app.rag.models.schemas import (
    WebImportRequest,
    DocumentResponse,
    DocumentListResponse,
    ChunkListResponse,
)

router = APIRouter(prefix="/knowledge-bases/{kb_id}/documents", tags=["documents"])

# 支持的文件类型及其 MIME 类型映射
ALLOWED_EXTENSIONS = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "md",
}


@router.post("/upload", response_model=DocumentResponse, summary="上传文档")
async def upload_document(
    kb_id: str,
    file: UploadFile = File(..., description="文档文件（支持 PDF/DOCX/TXT/MD）"),
    db: AsyncSession = Depends(get_db_session),
):
    """上传文档到知识库

    支持的文件格式：PDF、DOCX、TXT、MD
    上传后会自动触发处理流水线：解析 → 切片 → 向量化 → 入库

    返回的 status 字段表示处理进度：
    - pending: 等待处理
    - processing: 正在处理
    - completed: 处理完成
    - failed: 处理失败（查看 error_message）
    """
    # 验证文件类型
    file_name = file.filename or "unnamed"
    _, ext = os.path.splitext(file_name)
    ext = ext.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型: {ext}，支持: {list(ALLOWED_EXTENSIONS.keys())}"
        )

    file_type = ALLOWED_EXTENSIONS[ext]

    # 读取文件内容
    file_content = await file.read()
    if not file_content:
        raise HTTPException(status_code=400, detail="文件内容为空")

    try:
        doc_service = get_doc_service()
        doc = await doc_service.upload_document(
            db=db,
            kb_id=kb_id,
            file_name=file_name,
            file_content=file_content,
            file_type=file_type,
        )
        return doc
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"上传文档失败: {str(e)}")


@router.post("/web", response_model=DocumentResponse, summary="从网页导入")
async def import_from_web(
    kb_id: str,
    request: WebImportRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """从网页 URL 导入知识

    自动抓取网页内容、提取正文、过滤噪声，
    然后按照知识库配置进行切片和向量化。
    """
    try:
        doc_service = get_doc_service()
        doc = await doc_service.import_from_web(
            db=db,
            kb_id=kb_id,
            url=request.url,
            name=request.name,
        )
        return doc
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"网页导入失败: {str(e)}")


@router.get("", response_model=DocumentListResponse, summary="获取文档列表")
async def list_documents(
    kb_id: str,
    status: Optional[str] = Query(None, description="按状态筛选"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量"),
    db: AsyncSession = Depends(get_db_session),
):
    """分页查询知识库中的文档列表"""
    try:
        doc_service = get_doc_service()
        result = await doc_service.get_document_list(
            db=db, kb_id=kb_id,
            page=page, page_size=page_size,
            status=status,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"查询文档列表失败: {str(e)}")


@router.get("/{doc_id}", response_model=DocumentResponse, summary="获取文档详情")
async def get_document(
    kb_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """获取文档的详细信息（包含处理状态、分段数量等）"""
    try:
        doc_service = get_doc_service()
        doc = await doc_service.get_document(db, kb_id, doc_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="文档不存在")
        return doc
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取文档详情失败: {str(e)}")


@router.get("/{doc_id}/chunks", response_model=ChunkListResponse, summary="获取文档分段")
async def get_document_chunks(
    kb_id: str,
    doc_id: str,
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    db: AsyncSession = Depends(get_db_session),
):
    """获取文档的分段列表

    可以查看文档被切分成了哪些片段，每个片段的内容、类型、token 数等。
    """
    try:
        doc_service = get_doc_service()
        result = await doc_service.get_document_chunks(
            db=db, kb_id=kb_id, doc_id=doc_id,
            page=page, page_size=page_size,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取文档分段失败: {str(e)}")


@router.delete("/{doc_id}", summary="删除文档")
async def delete_document(
    kb_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """删除文档

    同时清理：文档记录、分段记录、向量数据、本地文件。
    """
    try:
        doc_service = get_doc_service()
        success = await doc_service.delete_document(db, kb_id, doc_id)
        if not success:
            raise HTTPException(status_code=404, detail="文档不存在")
        return {"message": "文档已删除", "doc_id": doc_id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"删除文档失败: {str(e)}")


@router.post("/{doc_id}/reprocess", response_model=DocumentResponse, summary="重新处理文档")
async def reprocess_document(
    kb_id: str,
    doc_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """重新处理文档

    清理旧的分段和向量后，使用知识库当前配置重新处理。
    适用于修改了切片策略后需要重新生成分段的场景。
    """
    try:
        doc_service = get_doc_service()
        doc = await doc_service.reprocess_document(db, kb_id, doc_id)
        if doc is None:
            raise HTTPException(status_code=404, detail="文档不存在")
        return doc
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"重新处理失败: {str(e)}")
