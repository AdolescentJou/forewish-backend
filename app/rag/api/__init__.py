"""RAG API 路由模块"""

from .knowledge_base_routes import router as kb_router
from .document_routes import router as doc_router
from .retrieval_routes import router as retrieval_router

__all__ = ["kb_router", "doc_router", "retrieval_router"]
