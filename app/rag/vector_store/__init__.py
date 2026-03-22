"""向量存储层

提供向量数据库的抽象接口和具体实现（当前使用 ChromaDB）。
负责存储和检索文档分段的向量表示。

用法：
    from app.rag.vector_store import get_vector_store

    store = get_vector_store()
    await store.add_documents(kb_id, chunks, embeddings)
    results = await store.search(kb_id, query_embedding, top_k=5)
"""

from .base_store import BaseVectorStore
from .chroma_store import ChromaVectorStore

# 默认使用 ChromaDB
_store_instance = None


def get_vector_store() -> BaseVectorStore:
    """获取向量存储单例

    当前默认使用 ChromaDB。
    后续如需切换到 Milvus/Qdrant 等，只需修改此处。
    """
    global _store_instance
    if _store_instance is None:
        _store_instance = ChromaVectorStore()
    return _store_instance


__all__ = ["BaseVectorStore", "ChromaVectorStore", "get_vector_store"]
