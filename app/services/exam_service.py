"""试卷管理服务"""

import math
from datetime import datetime
from typing import Optional, List, Dict, Any

from sqlalchemy import select, func, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from loguru import logger

from app.models.exam import Exam
from app.models.exam_schemas import (
    ExamCreateRequest,
    ExamUpdateRequest,
    ExamQueryRequest,
    ExamResponse,
    ExamListItem,
    ExamListResponse,
)


class ExamService:
    """试卷管理服务"""

    # ==================== 创建 ====================

    async def create_exam(self, db: AsyncSession, request: ExamCreateRequest) -> ExamResponse:
        """创建试卷
        
        Args:
            db: 数据库 session
            request: 创建请求
            
        Returns:
            创建后的试卷信息
        """
        # 将题目数量、分数、内容等信息存入 metadata_info
        metadata = request.metadata_info or {}
        metadata.update({
            "multiple_choice_count": request.multiple_choice_count,
            "fill_blank_count": request.fill_blank_count,
            "essay_count": request.essay_count,
            "total_question_count": (
                request.multiple_choice_count +
                request.fill_blank_count +
                request.essay_count
            ),
            "total_score": request.total_score,
            "multiple_choice_score": request.multiple_choice_score,
            "fill_blank_score": request.fill_blank_score,
            "essay_score": request.essay_score,
            "content": request.content,
            "multiple_choice_content": request.multiple_choice_content,
            "fill_blank_content": request.fill_blank_content,
            "essay_content": request.essay_content,
            "answer_content": request.answer_content,
        })

        exam = Exam(
            title=request.title,
            topic=request.topic,
            subject=request.subject,
            grade=request.grade,
            difficulty=request.difficulty,
            description=request.description,
            file_path=request.file_path,
            file_name=request.file_name,
            additional_requirements=request.additional_requirements,
            tags=request.tags,
            metadata_info=metadata,
            status=request.status.value,
            created_by=request.created_by,
            session_id=request.session_id,
        )

        db.add(exam)
        await db.flush()
        await db.refresh(exam)

        logger.info(f"✅ 试卷已创建: exam_id={exam.exam_id}, title={exam.title}")
        return ExamResponse.model_validate(exam)

    async def create_exam_from_generation(
        self,
        db: AsyncSession,
        topic: str,
        difficulty: str,
        multiple_choice_count: int = 0,
        fill_blank_count: int = 0,
        essay_count: int = 0,
        content: str = "",
        multiple_choice_content: str = "",
        fill_blank_content: str = "",
        essay_content: str = "",
        file_path: Optional[str] = None,
        file_name: Optional[str] = None,
        session_id: Optional[str] = None,
        additional_requirements: Optional[str] = None,
    ) -> Exam:
        """从试卷生成流程创建试卷记录
        
        Args:
            db: 数据库 session
            topic: 主题
            difficulty: 难度
            multiple_choice_count: 单选题数量
            fill_blank_count: 填空题数量
            essay_count: 解答题数量
            content: 完整试卷内容
            multiple_choice_content: 单选题内容
            fill_blank_content: 填空题内容
            essay_content: 解答题内容
            file_path: 文件路径
            file_name: 文件名
            session_id: 会话ID
            additional_requirements: 额外要求
            
        Returns:
            创建后的试卷 ORM 对象
        """
        total_question_count = multiple_choice_count + fill_blank_count + essay_count

        # 将题目数量和内容信息存入 metadata_info
        metadata = {
            "multiple_choice_count": multiple_choice_count,
            "fill_blank_count": fill_blank_count,
            "essay_count": essay_count,
            "total_question_count": total_question_count,
            "content": content,
            "multiple_choice_content": multiple_choice_content,
            "fill_blank_content": fill_blank_content,
            "essay_content": essay_content,
        }

        exam = Exam(
            title=f"{topic} 试卷",
            topic=topic,
            difficulty=difficulty,
            file_path=file_path,
            file_name=file_name,
            session_id=session_id,
            additional_requirements=additional_requirements,
            metadata_info=metadata,
            status="draft",
        )

        db.add(exam)
        await db.flush()
        await db.refresh(exam)

        logger.info(f"✅ 试卷已从生成流程创建: exam_id={exam.exam_id}, topic={topic}")
        return exam

    # ==================== 查询 ====================

    async def get_exam_by_id(self, db: AsyncSession, exam_id: str) -> Optional[ExamResponse]:
        """根据 exam_id 获取试卷详情
        
        Args:
            db: 数据库 session
            exam_id: 试卷唯一标识
            
        Returns:
            试卷信息，不存在返回 None
        """
        stmt = select(Exam).where(
            and_(Exam.exam_id == exam_id, Exam.is_deleted == False)
        )
        result = await db.execute(stmt)
        exam = result.scalar_one_or_none()

        if exam is None:
            return None

        return ExamResponse.model_validate(exam)

    async def get_exam_list(self, db: AsyncSession, query: ExamQueryRequest) -> ExamListResponse:
        """分页查询试卷列表
        
        Args:
            db: 数据库 session
            query: 查询参数
            
        Returns:
            分页的试卷列表
        """
        # 构建查询条件
        conditions = [Exam.is_deleted == False]

        if query.topic:
            conditions.append(Exam.topic.like(f"%{query.topic}%"))
        if query.subject:
            conditions.append(Exam.subject == query.subject)
        if query.grade:
            conditions.append(Exam.grade == query.grade)
        if query.difficulty:
            conditions.append(Exam.difficulty == query.difficulty)
        if query.status:
            conditions.append(Exam.status == query.status.value)
        if query.created_by:
            conditions.append(Exam.created_by == query.created_by)
        if query.keyword:
            keyword_filter = or_(
                Exam.title.like(f"%{query.keyword}%"),
                Exam.topic.like(f"%{query.keyword}%"),
                Exam.description.like(f"%{query.keyword}%"),
            )
            conditions.append(keyword_filter)

        where_clause = and_(*conditions)

        # 查询总数
        count_stmt = select(func.count()).select_from(Exam).where(where_clause)
        total_result = await db.execute(count_stmt)
        total = total_result.scalar()

        # 排序
        sort_column = getattr(Exam, query.sort_by, Exam.created_at)
        if query.sort_order == "asc":
            order = sort_column.asc()
        else:
            order = sort_column.desc()

        # 分页查询
        offset = (query.page - 1) * query.page_size
        stmt = (
            select(Exam)
            .where(where_clause)
            .order_by(order)
            .offset(offset)
            .limit(query.page_size)
        )
        result = await db.execute(stmt)
        exams = result.scalars().all()

        # 转换为列表项
        items = [ExamListItem.model_validate(exam) for exam in exams]
        total_pages = math.ceil(total / query.page_size) if total > 0 else 0

        return ExamListResponse(
            total=total,
            page=query.page,
            page_size=query.page_size,
            total_pages=total_pages,
            items=items,
        )

    # ==================== 更新 ====================

    async def update_exam(
        self, db: AsyncSession, exam_id: str, request: ExamUpdateRequest
    ) -> Optional[ExamResponse]:
        """更新试卷
        
        Args:
            db: 数据库 session
            exam_id: 试卷唯一标识
            request: 更新请求
            
        Returns:
            更新后的试卷信息，不存在返回 None
        """
        stmt = select(Exam).where(
            and_(Exam.exam_id == exam_id, Exam.is_deleted == False)
        )
        result = await db.execute(stmt)
        exam = result.scalar_one_or_none()

        if exam is None:
            return None

        # 只更新提供了值的字段
        update_data = request.model_dump(exclude_unset=True)
        
        # 处理 status 枚举值
        if "status" in update_data and update_data["status"] is not None:
            update_data["status"] = update_data["status"].value

        # 将不在 Exam ORM 中的字段存入 metadata_info
        extra_fields = {
            "multiple_choice_count", "fill_blank_count", "essay_count",
            "total_score", "multiple_choice_score", "fill_blank_score", "essay_score",
            "content", "multiple_choice_content", "fill_blank_content",
            "essay_content", "answer_content",
        }
        metadata_updates = {}
        orm_updates = {}
        for field, value in update_data.items():
            if field in extra_fields:
                metadata_updates[field] = value
            else:
                orm_updates[field] = value

        # 更新 ORM 直接字段
        for field, value in orm_updates.items():
            setattr(exam, field, value)

        # 更新 metadata_info 中的扩展字段
        if metadata_updates:
            current_meta = exam.metadata_info or {}
            current_meta.update(metadata_updates)
            # 重新计算总题目数
            current_meta["total_question_count"] = (
                current_meta.get("multiple_choice_count", 0) +
                current_meta.get("fill_blank_count", 0) +
                current_meta.get("essay_count", 0)
            )
            exam.metadata_info = current_meta

        await db.flush()
        await db.refresh(exam)

        logger.info(f"✅ 试卷已更新: exam_id={exam_id}")
        return ExamResponse.model_validate(exam)

    # ==================== 删除 ====================

    async def delete_exam(self, db: AsyncSession, exam_id: str) -> bool:
        """软删除试卷
        
        Args:
            db: 数据库 session
            exam_id: 试卷唯一标识
            
        Returns:
            是否成功删除
        """
        stmt = select(Exam).where(
            and_(Exam.exam_id == exam_id, Exam.is_deleted == False)
        )
        result = await db.execute(stmt)
        exam = result.scalar_one_or_none()

        if exam is None:
            return False

        exam.is_deleted = True
        exam.deleted_at = datetime.now()
        await db.flush()

        logger.info(f"🗑️ 试卷已删除（软删除）: exam_id={exam_id}")
        return True

    # ==================== 状态管理 ====================

    async def publish_exam(self, db: AsyncSession, exam_id: str) -> Optional[ExamResponse]:
        """发布试卷（draft -> published）"""
        return await self._change_status(db, exam_id, "published")

    async def archive_exam(self, db: AsyncSession, exam_id: str) -> Optional[ExamResponse]:
        """归档试卷（published -> archived）"""
        return await self._change_status(db, exam_id, "archived")

    async def _change_status(
        self, db: AsyncSession, exam_id: str, new_status: str
    ) -> Optional[ExamResponse]:
        """更改试卷状态"""
        stmt = select(Exam).where(
            and_(Exam.exam_id == exam_id, Exam.is_deleted == False)
        )
        result = await db.execute(stmt)
        exam = result.scalar_one_or_none()

        if exam is None:
            return None

        exam.status = new_status
        await db.flush()
        await db.refresh(exam)

        logger.info(f"✅ 试卷状态已更新: exam_id={exam_id}, status={new_status}")
        return ExamResponse.model_validate(exam)

    # ==================== 统计 ====================

    async def get_exam_stats(self, db: AsyncSession) -> Dict[str, Any]:
        """获取试卷统计信息"""
        base_condition = Exam.is_deleted == False

        # 总数
        total_stmt = select(func.count()).select_from(Exam).where(base_condition)
        total = (await db.execute(total_stmt)).scalar()

        # 按状态统计
        status_stmt = (
            select(Exam.status, func.count())
            .where(base_condition)
            .group_by(Exam.status)
        )
        status_result = await db.execute(status_stmt)
        status_counts = {row[0]: row[1] for row in status_result}

        # 按难度统计
        difficulty_stmt = (
            select(Exam.difficulty, func.count())
            .where(base_condition)
            .group_by(Exam.difficulty)
        )
        difficulty_result = await db.execute(difficulty_stmt)
        difficulty_counts = {row[0]: row[1] for row in difficulty_result}

        # 按学科统计
        subject_stmt = (
            select(Exam.subject, func.count())
            .where(base_condition)
            .group_by(Exam.subject)
        )
        subject_result = await db.execute(subject_stmt)
        subject_counts = {row[0] or "未分类": row[1] for row in subject_result}

        return {
            "total": total,
            "by_status": status_counts,
            "by_difficulty": difficulty_counts,
            "by_subject": subject_counts,
        }


# 全局服务单例
_exam_service = None


def get_exam_service() -> ExamService:
    """获取试卷服务单例"""
    global _exam_service
    if _exam_service is None:
        _exam_service = ExamService()
    return _exam_service

