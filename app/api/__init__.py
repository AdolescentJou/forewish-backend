"""API 模块"""
from .routes import router
from .exam_routes import router as exam_router

__all__ = ["router", "exam_router"]

