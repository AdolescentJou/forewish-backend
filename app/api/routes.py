"""API 路由定义"""
import json
import uuid

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from app.models import (
    ConversationRequest,
    ConversationResponse,
    ExamGenerationRequest,
    HealthResponse
)
from app.services import get_agent_service
from app.config import get_settings

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """健康检查接口"""
    settings = get_settings()
    return HealthResponse(
        status="healthy",
        version=settings.app_version
    )


@router.post("/chat", response_model=ConversationResponse)
async def chat(request: ConversationRequest):
    """智能对话接口
    
    自动分析用户问题：
    - 普通问题：直接回答
    - 生成试卷：自动调用相关Agent生成题目
    """
    try:
        # 生成或使用会话ID
        session_id = request.session_id or str(uuid.uuid4())
        
        # 获取服务
        agent_service = get_agent_service()
        
        # 将 knowledge_base_ids 注入 context
        context = request.context or {}
        if request.knowledge_base_ids:
            context["knowledge_base_ids"] = request.knowledge_base_ids

        # 处理消息
        result = await agent_service.process_message(
            message=request.message,
            history=request.history,
            context=context
        )
        
        return ConversationResponse(
            session_id=session_id,
            response=result["response"],
            saved_file_path=result.get("saved_file_path"),
            metadata={
                "message_length": len(request.message),
                "response_length": len(result["response"]),
                "history_count": len(request.history)
            }
        )
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"处理请求时出错: {str(e)}")


@router.post("/generate-exam", response_model=ConversationResponse)
async def generate_exam(request: ExamGenerationRequest):
    """生成试卷接口（结构化请求）
    
    直接指定试卷参数，生成对应的题目
    """
    try:
        session_id = request.session_id or str(uuid.uuid4())
        agent_service = get_agent_service()
        
        # 构造消息
        message_parts = [
            f"请生成一份关于「{request.topic}」的试卷",
        ]
        
        if request.multiple_choice_count > 0:
            message_parts.append(f"{request.multiple_choice_count}道单选题")
        if request.fill_blank_count > 0:
            message_parts.append(f"{request.fill_blank_count}道填空题")
        if request.essay_count > 0:
            message_parts.append(f"{request.essay_count}道解答题")
        
        message_parts.append(f"难度：{request.difficulty}")
        
        if request.additional_requirements:
            message_parts.append(f"额外要求：{request.additional_requirements}")
        
        message = "，".join(message_parts)
        
        # 构造上下文，强制使用生成试卷流程
        context = {
            "force_exam_generation": True,
            "save_to_file": request.save_to_file,
            "exam_params": {
                "topic": request.topic,
                "multiple_choice_count": request.multiple_choice_count,
                "fill_blank_count": request.fill_blank_count,
                "essay_count": request.essay_count,
                "difficulty": request.difficulty
            }
        }
        if request.knowledge_base_ids:
            context["knowledge_base_ids"] = request.knowledge_base_ids
        
        result = await agent_service.process_message(
            message=message,
            history=[],
            context=context
        )
        
        return ConversationResponse(
            session_id=session_id,
            response=result["response"],
            saved_file_path=result.get("saved_file_path"),
            metadata={
                "type": "exam_generation",
                "topic": request.topic,
                "total_questions": (
                    request.multiple_choice_count + 
                    request.fill_blank_count + 
                    request.essay_count
                )
            }
        )
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成试卷时出错: {str(e)}")


@router.post("/chat/stream")
async def chat_stream(request: ConversationRequest):
    """流式对话接口 (SSE)

    与 /chat 接口功能一致，但以 Server-Sent Events 逐字流式返回 LLM 生成内容。

    事件格式：
        data: {"type": "token", "content": "..."}   — 逐字内容
        data: {"type": "done", "saved_file_path": "..."}  — 完成信号
        data: {"type": "error", "content": "..."}  — 错误信息
    """
    session_id = request.session_id or str(uuid.uuid4())
    agent_service = get_agent_service()

    # 将 knowledge_base_ids 注入 context
    context = request.context or {}
    if request.knowledge_base_ids:
        context["knowledge_base_ids"] = request.knowledge_base_ids

    async def event_generator():
        try:
            async for chunk in agent_service.process_message_stream(
                message=request.message,
                history=request.history,
                context=context,
            ):
                data = json.dumps(chunk, ensure_ascii=False)
                yield f"data: {data}\n\n"
        except Exception as e:
            error_data = json.dumps(
                {"type": "error", "content": str(e)}, ensure_ascii=False
            )
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Session-Id": session_id,
        },
    )


@router.post("/generate-exam/stream")
async def generate_exam_stream(request: ExamGenerationRequest):
    """流式生成试卷接口 (SSE)

    与 /generate-exam 接口功能一致，但以 Server-Sent Events 逐字流式返回试卷内容。

    事件格式：
        data: {"type": "token", "content": "..."}   — 逐字内容
        data: {"type": "done", "saved_file_path": "..."}  — 完成信号
        data: {"type": "error", "content": "..."}  — 错误信息
    """
    session_id = request.session_id or str(uuid.uuid4())
    agent_service = get_agent_service()

    # 构造消息（与 /generate-exam 一致）
    message_parts = [
        f"请生成一份关于「{request.topic}」的试卷",
    ]
    if request.multiple_choice_count > 0:
        message_parts.append(f"{request.multiple_choice_count}道单选题")
    if request.fill_blank_count > 0:
        message_parts.append(f"{request.fill_blank_count}道填空题")
    if request.essay_count > 0:
        message_parts.append(f"{request.essay_count}道解答题")
    message_parts.append(f"难度：{request.difficulty}")
    if request.additional_requirements:
        message_parts.append(f"额外要求：{request.additional_requirements}")
    message = "，".join(message_parts)

    # 构造上下文
    context = {
        "force_exam_generation": True,
        "save_to_file": request.save_to_file,
        "exam_params": {
            "topic": request.topic,
            "multiple_choice_count": request.multiple_choice_count,
            "fill_blank_count": request.fill_blank_count,
            "essay_count": request.essay_count,
            "difficulty": request.difficulty,
        },
    }
    if request.knowledge_base_ids:
        context["knowledge_base_ids"] = request.knowledge_base_ids

    async def event_generator():
        try:
            async for chunk in agent_service.process_message_stream(
                message=message,
                history=[],
                context=context,
            ):
                data = json.dumps(chunk, ensure_ascii=False)
                yield f"data: {data}\n\n"
        except Exception as e:
            error_data = json.dumps(
                {"type": "error", "content": str(e)}, ensure_ascii=False
            )
            yield f"data: {error_data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
            "X-Session-Id": session_id,
        },
    )


@router.post("/analyze-conversation", response_model=ConversationResponse)
async def analyze_conversation(request: ConversationRequest):
    """对话分析接口
    
    分析用户的意图和需求，返回分析结果
    """
    try:
        session_id = request.session_id or str(uuid.uuid4())
        agent_service = get_agent_service()
        
        # 只运行到分析阶段
        context = request.context or {}
        context["analyze_only"] = True
        
        result = await agent_service.process_message(
            message=request.message,
            history=request.history,
            context=context
        )
        
        return ConversationResponse(
            session_id=session_id,
            response=result["response"],
            saved_file_path=result.get("saved_file_path"),
            metadata={
                "type": "conversation_analysis"
            }
        )
    
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"分析对话时出错: {str(e)}")
