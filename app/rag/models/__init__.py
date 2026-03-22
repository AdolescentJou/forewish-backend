"""RAG 数据模型"""

from .knowledge_base import KnowledgeBase
from .document import Document, DocumentChunk

__all__ = ["KnowledgeBase", "Document", "DocumentChunk"]
