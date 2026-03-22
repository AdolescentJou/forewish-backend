"""知识库管理 API 路由

提供知识库的创建、查询、更新、删除接口。
前端「知识库操作台」通过这些接口管理知识库配置。
"""

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.database import get_db_session
from app.rag.services.knowledge_base_service import get_kb_service
from app.rag.models.schemas import (
    KBCreateRequest,
    KBUpdateRequest,
    KBResponse,
    KBListResponse,
    KBStatus,
)

r·outer = APIRouter(prefix="/knowledge-bases", tags=["knowledge-bases"])


@router.post("", response_model=KBResponse, summary="创建知识库")
async def create_knowledge_base(
    request: KBCreateRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """创建一个新的知识库

    请求体包含知识库的所有配置项：
    - 基本信息：名称、描述
    - 文档解析策略：图片提取、OCR、表格提取
    - 切片方式：auto/custom/faq/parent_child
    - 向量化模型：embedding 模型名称
    """
    try:
        kb_service = get_kb_service()
        kb = await kb_service.create_kb(db, request)
        return kb
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"创建知识库失败: {str(e)}")


@router.get("", response_model=KBListResponse, summary="获取知识库列表")
async def list_knowledge_bases(
    keyword: Optional[str] = Query(None, description="关键词搜索（名称/描述）"),
    status: Optional[KBStatus] = Query(None, description="按状态筛选"),
    created_by: Optional[str] = Query(None, description="按创建者筛选"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量"),
    db: AsyncSession = Depends(get_db_session),
):
    """分页查询知识库列表，支持关键词搜索和状态筛选"""
    try:
        kb_service = get_kb_service()
        result = await kb_service.get_kb_list(
            db, page=page, page_size=page_size,
            keyword=keyword, status=status.value if status else None,
            created_by=created_by,
        )
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"查询知识库列表失败: {str(e)}")


@router.get("/{kb_id}", response_model=KBResponse, summary="获取知识库详情")
async def get_knowledge_base(
    kb_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """根据 kb_id 获取知识库完整信息（包含所有配置项）"""
    try:
        kb_service = get_kb_service()
        kb = await kb_service.get_kb_by_id(db, kb_id)
        if kb is None:
            raise HTTPException(status_code=404, detail="知识库不存在")
        return kb
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取知识库详情失败: {str(e)}")


@router.put("/{kb_id}", response_model=KBResponse, summary="更新知识库配置")
async def update_knowledge_base(
    kb_id: str,
    request: KBUpdateRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """更新知识库配置（支持部分更新）

    注意：修改切片策略或 embedding 模型后，
    已有文档可能需要通过 reprocess 接口重新处理。
    """
    try:
        kb_service = get_kb_service()
        kb = await kb_service.update_kb(db, kb_id, request)
        if kb is None:
            raise HTTPException(status_code=404, detail="知识库不存在")
        return kb
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"更新知识库失败: {str(e)}")


@router.delete("/{kb_id}", summary="删除知识库")
async def delete_knowledge_base(
    kb_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """删除知识库（软删除）

    同时清理知识库中的所有文档和向量数据。
    """
    try:
        kb_service = get_kb_service()
        success = await kb_service.delete_kb(db, kb_id)
        if not success:
            raise HTTPException(status_code=404, detail="知识库不存在")
        return {"message": "知识库已删除", "kb_id": kb_id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"删除知识库失败: {str(e)}")
