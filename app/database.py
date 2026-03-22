"""数据库连接管理"""

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from app.config import get_settings
from loguru import logger


class Base(DeclarativeBase):
    """SQLAlchemy ORM 基类"""
    pass


# 全局引擎和 session 工厂
_engine = None
_async_session_factory = None


def get_engine():
    """获取数据库引擎（懒加载单例）"""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_async_engine(
            settings.mysql_url,
            echo=settings.debug,
            pool_size=10,
            max_overflow=20,
            pool_recycle=3600,
            pool_pre_ping=True,
        )
        logger.info(f"✅ 数据库引擎已创建: {settings.mysql_host}:{settings.mysql_port}/{settings.mysql_database}")
    return _engine


def get_session_factory():
    """获取 session 工厂（懒加载单例）"""
    global _async_session_factory
    if _async_session_factory is None:
        engine = get_engine()
        _async_session_factory = async_sessionmaker(
            engine,
            class_=AsyncSession,
            expire_on_commit=False,
        )
    return _async_session_factory


async def get_db_session() -> AsyncSession:
    """获取数据库 session（用于 FastAPI 依赖注入）
    
    Usage:
        @router.get("/example")
        async def example(db: AsyncSession = Depends(get_db_session)):
            ...
    """
    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db():
    """初始化数据库（创建所有表）"""
    engine = get_engine()
    async with engine.begin() as conn:
        # 导入所有模型，确保它们被注册到 Base.metadata
        from app.models.exam import Exam  # noqa: F401
        from app.rag.models.knowledge_base import KnowledgeBase  # noqa: F401
        from app.rag.models.document import Document, DocumentChunk  # noqa: F401
        await conn.run_sync(Base.metadata.create_all)
    logger.info("✅ 数据库表已创建/更新")


async def close_db():
    """关闭数据库连接"""
    global _engine, _async_session_factory
    if _engine is not None:
        await _engine.dispose()
        _engine = None
        _async_session_factory = None
        logger.info("🔒 数据库连接已关闭")

