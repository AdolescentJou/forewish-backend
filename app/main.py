"""FastAPI 主应用"""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api import router
from app.api.file_routes import router as file_router
from app.api.exam_routes import router as exam_router
from app.rag.api import kb_router, doc_router, retrieval_router
from app.config import get_settings
from app.utils import get_file_manager
from app.database import init_db, close_db
from loguru import logger
import sys
import os

# 配置日志
logger.remove()
logger.add(sys.stderr, level="INFO")
logger.add("logs/app.log", rotation="500 MB", level="INFO")

# 获取配置
settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """应用生命周期管理"""
    # 启动时执行
    logger.info(f"{settings.app_name} v{settings.app_version} 正在启动...")
    logger.info(f"调试模式: {settings.debug}")

    # 创建日志目录
    os.makedirs("logs", exist_ok=True)
    
    # 初始化文件管理器，确保目录存在
    file_manager = get_file_manager()
    logger.info(f"试卷保存目录: {file_manager.base_dir}")

    # 初始化数据库（创建表）
    await init_db()
    logger.info("✅ 数据库初始化完成")

    yield

    # 关闭时执行
    await close_db()
    logger.info(f"{settings.app_name} 正在关闭...")


# 创建 FastAPI 应用
app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="基于 LangGraph 和 FastAPI 的多Agent考试系统",
    debug=settings.debug,
    lifespan=lifespan,
)

# 配置 CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 生产环境需要限制
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(router, prefix="/api/v1", tags=["api"])
app.include_router(file_router, prefix="/api/v1", tags=["files"])
app.include_router(exam_router, prefix="/api/v1", tags=["exams"])
app.include_router(kb_router, prefix="/api/v1", tags=["knowledge-bases"])
app.include_router(doc_router, prefix="/api/v1", tags=["documents"])
app.include_router(retrieval_router, prefix="/api/v1", tags=["retrieval"])


@app.get("/")
async def root():
    """根路径"""
    return {
        "name": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "docs": "/docs",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app", host=settings.host, port=settings.port, reload=settings.debug
    )
