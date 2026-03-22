"""检索 API 路由

提供知识库的语义检索接口。
支持在单个知识库中检索和跨多个知识库检索。
"""

from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db_session
from app.rag.services.retrieval_service import get_retrieval_service
from app.rag.models.schemas import SearchRequest, SearchResponse

router = APIRouter(prefix="/knowledge-bases", tags=["retrieval"])


@router.post("/{kb_id}/search", response_model=SearchResponse, summary="知识库检索")
async def search_knowledge_base(
    kb_id: str,
    request: SearchRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """在指定知识库中进行语义检索

    将查询文本向量化后，在知识库的向量索引中搜索最相似的文档分段。

    参数说明：
    - query: 检索文本
    - top_k: 返回结果数量（默认 5）
    - score_threshold: 相似度阈值（0~1，默认 0 不过滤）

    返回结果中：
    - score: 相似度分数，越高越相关
    - parent_content: 父子分段模式下，命中子段时自动返回父段内容
    """
    try:
        retrieval_service = get_retrieval_service()
        result = await retrieval_service.search(db, kb_id, request)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"检索失败: {str(e)}")


@router.post("/search", response_model=SearchResponse, summary="跨知识库检索")
async def search_across_knowledge_bases(
    request: SearchRequest,
    db: AsyncSession = Depends(get_db_session),
):
    """跨多个知识库进行语义检索

    需要在请求体的 kb_ids 字段中指定要搜索的知识库 ID 列表。
    会在所有指定的知识库中搜索，合并结果后按相似度排序返回 top_k 条。
    """
    if not request.kb_ids:
        raise HTTPException(
            status_code=400,
            detail="跨库检索需要提供 kb_ids 参数"
        )

    try:
        retrieval_service = get_retrieval_service()
        result = await retrieval_service.search_across(db, request)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"跨库检索失败: {str(e)}")
