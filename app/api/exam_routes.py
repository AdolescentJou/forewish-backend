"""试卷管理 API 路由"""

from fastapi import APIRouter, HTTPException, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List

from app.database import get_db_session
from app.services.exam_service import get_exam_service
from app.models.exam_schemas import (
    ExamCreateRequest,
    ExamUpdateRequest,
    ExamQueryRequest,
    ExamResponse,
    ExamListResponse,
    ExamDeleteResponse,
    ExamStatus,
)

router = APIRouter(prefix="/exams")


# ==================== 创建 ====================

@router.post("", response_model=ExamResponse, summary="创建试卷")
async def create_exam(
    request: ExamCreateRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """创建一份新试卷"""
    try:
        exam_service = get_exam_service()
        exam = await exam_service.create_exam(db, request)
        return exam
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"创建试卷失败: {str(e)}")


# ==================== 查询 ====================

@router.get("", response_model=ExamListResponse, summary="查询试卷列表")
async def list_exams(
    topic: Optional[str] = Query(None, description="按主题筛选（模糊匹配）"),
    subject: Optional[str] = Query(None, description="按学科筛选"),
    grade: Optional[str] = Query(None, description="按年级筛选"),
    difficulty: Optional[str] = Query(None, description="按难度筛选"),
    status: Optional[ExamStatus] = Query(None, description="按状态筛选"),
    created_by: Optional[str] = Query(None, description="按创建者筛选"),
    keyword: Optional[str] = Query(None, description="关键词搜索"),
    tags: Optional[List[str]] = Query(None, description="按标签筛选"),
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量"),
    sort_by: str = Query("created_at", description="排序字段"),
    sort_order: str = Query("desc", description="排序方向: asc/desc"),
    db: AsyncSession = Depends(get_db_session),
):
    """分页查询试卷列表，支持多种筛选条件"""
    try:
        query = ExamQueryRequest(
            topic=topic,
            subject=subject,
            grade=grade,
            difficulty=difficulty,
            status=status,
            created_by=created_by,
            keyword=keyword,
            tags=tags,
            page=page,
            page_size=page_size,
            sort_by=sort_by,
            sort_order=sort_order,
        )
        exam_service = get_exam_service()
        result = await exam_service.get_exam_list(db, query)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"查询试卷列表失败: {str(e)}")


@router.get("/stats", summary="获取试卷统计信息")
async def get_exam_stats(db: AsyncSession = Depends(get_db_session)):
    """获取试卷统计信息（按状态、难度、学科分类统计）"""
    try:
        exam_service = get_exam_service()
        stats = await exam_service.get_exam_stats(db)
        return stats
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取统计信息失败: {str(e)}")


@router.get("/{exam_id}", response_model=ExamResponse, summary="获取试卷详情")
async def get_exam(
    exam_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """根据 exam_id 获取试卷完整信息"""
    try:
        exam_service = get_exam_service()
        exam = await exam_service.get_exam_by_id(db, exam_id)
        if exam is None:
            raise HTTPException(status_code=404, detail="试卷不存在")
        return exam
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取试卷详情失败: {str(e)}")


# ==================== 更新 ====================

@router.put("/{exam_id}", response_model=ExamResponse, summary="更新试卷")
async def update_exam(
    exam_id: str,
    request: ExamUpdateRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """更新试卷信息（支持部分更新）"""
    try:
        exam_service = get_exam_service()
        exam = await exam_service.update_exam(db, exam_id, request)
        if exam is None:
            raise HTTPException(status_code=404, detail="试卷不存在")
        return exam
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"更新试卷失败: {str(e)}")


# ==================== 删除 ====================

@router.delete("/{exam_id}", response_model=ExamDeleteResponse, summary="删除试卷")
async def delete_exam(
    exam_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """软删除试卷"""
    try:
        exam_service = get_exam_service()
        success = await exam_service.delete_exam(db, exam_id)
        if not success:
            raise HTTPException(status_code=404, detail="试卷不存在")
        return ExamDeleteResponse(message="试卷已删除", exam_id=exam_id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"删除试卷失败: {str(e)}")


# ==================== 状态管理 ====================

@router.post("/{exam_id}/publish", response_model=ExamResponse, summary="发布试卷")
async def publish_exam(
    exam_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """将试卷状态改为已发布"""
    try:
        exam_service = get_exam_service()
        exam = await exam_service.publish_exam(db, exam_id)
        if exam is None:
            raise HTTPException(status_code=404, detail="试卷不存在")
        return exam
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"发布试卷失败: {str(e)}")


@router.post("/{exam_id}/archive", response_model=ExamResponse, summary="归档试卷")
async def archive_exam(
    exam_id: str,
    db: AsyncSession = Depends(get_db_session),
):
    """将试卷状态改为已归档"""
    try:
        exam_service = get_exam_service()
        exam = await exam_service.archive_exam(db, exam_id)
        if exam is None:
            raise HTTPException(status_code=404, detail="试卷不存在")
        return exam
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"归档试卷失败: {str(e)}")

