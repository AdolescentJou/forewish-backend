"""ChromaDB 向量存储实现

ChromaDB 是一个轻量级的嵌入式向量数据库，适合开发和中小规模生产环境。
数据持久化到本地目录，无需额外部署数据库服务。

特点：
  - 嵌入式运行，无需额外服务
  - 支持持久化存储
  - 支持元数据过滤
  - 适合文档数 < 100 万的场景

依赖：pip install chromadb
"""

import os
from typing import List, Dict, Any, Optional
from loguru import logger

from .base_store import BaseVectorStore, VectorSearchResult


class ChromaVectorStore(BaseVectorStore):
    """ChromaDB 向量存储

    每个知识库在 ChromaDB 中对应一个 collection。
    collection 名称格式：{COLLECTION_PREFIX}{kb_id}

    ChromaDB 使用 L2（欧几里得距离）作为默认度量，
    我们将其转换为 0~1 的相似度分数返回。
    """

    # collection 名称前缀，避免与其他用途冲突
    COLLECTION_PREFIX = "kb_"

    def __init__(self):
        """初始化 ChromaDB 客户端

        从配置读取持久化目录，创建 ChromaDB 持久化客户端。
        """
        try:
            import chromadb
        except ImportError:
            raise ImportError("向量存储需要 chromadb，请运行: pip install chromadb")

        from app.config import get_settings
        settings = get_settings()

        # 持久化目录：默认在项目根目录的 chroma_data/
        persist_dir = getattr(settings, "chroma_persist_dir", "./chroma_data")
        os.makedirs(persist_dir, exist_ok=True)

        self._client = chromadb.PersistentClient(path=persist_dir)
        logger.info(f"ChromaDB 已初始化，持久化目录: {persist_dir}")

    def _collection_name(self, kb_id: str) -> str:
        """生成 collection 名称

        ChromaDB 对 collection 名称有限制（3-63 字符，字母数字开头），
        所以加前缀确保合规。
        """
        return f"{self.COLLECTION_PREFIX}{kb_id}"

    async def create_collection(self, kb_id: str) -> None:
        """创建知识库对应的 collection

        使用 get_or_create 确保幂等性（重复创建不会报错）。
        """
        name = self._collection_name(kb_id)
        self._client.get_or_create_collection(
            name=name,
            metadata={"kb_id": kb_id, "hnsw:space": "cosine"},
        )
        logger.info(f"ChromaDB collection 已创建: {name}")

    async def delete_collection(self, kb_id: str) -> None:
        """删除知识库对应的 collection"""
        name = self._collection_name(kb_id)
        try:
            self._client.delete_collection(name=name)
            logger.info(f"ChromaDB collection 已删除: {name}")
        except ValueError:
            logger.warning(f"ChromaDB collection 不存在，跳过删除: {name}")

    async def add_documents(
        self,
        kb_id: str,
        chunk_ids: List[str],
        texts: List[str],
        embeddings: List[List[float]],
        metadatas: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """批量添加文档分段

        ChromaDB 的 add/upsert 操作，相同 id 会覆盖。
        """
        name = self._collection_name(kb_id)
        collection = self._client.get_or_create_collection(
            name=name,
            metadata={"kb_id": kb_id, "hnsw:space": "cosine"},
        )

        # ChromaDB 的 metadata 值只支持 str/int/float/bool
        # 需要将复杂类型序列化
        clean_metadatas = None
        if metadatas:
            clean_metadatas = []
            for meta in metadatas:
                clean_meta = {}
                for k, v in meta.items():
                    if isinstance(v, (str, int, float, bool)):
                        clean_meta[k] = v
                    else:
                        clean_meta[k] = str(v)
                clean_metadatas.append(clean_meta)

        # 使用 upsert 确保幂等性
        collection.upsert(
            ids=chunk_ids,
            documents=texts,
            embeddings=embeddings,
            metadatas=clean_metadatas,
        )

        logger.info(f"已添加 {len(chunk_ids)} 个向量到 collection: {name}")

    async def delete_documents(
        self,
        kb_id: str,
        chunk_ids: List[str],
    ) -> None:
        """批量删除文档分段"""
        name = self._collection_name(kb_id)
        try:
            collection = self._client.get_collection(name=name)
            collection.delete(ids=chunk_ids)
            logger.info(f"已从 collection {name} 中删除 {len(chunk_ids)} 个向量")
        except ValueError:
            logger.warning(f"ChromaDB collection 不存在: {name}")

    async def search(
        self,
        kb_id: str,
        query_embedding: List[float],
        top_k: int = 5,
        score_threshold: float = 0.0,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[VectorSearchResult]:
        """向量相似度搜索

        使用 cosine 距离，ChromaDB 返回的 distance 越小越相似。
        将 distance 转换为 similarity score = 1 - distance/2（cosine 距离范围 0~2）。
        """
        name = self._collection_name(kb_id)

        try:
            collection = self._client.get_collection(name=name)
        except ValueError:
            logger.warning(f"ChromaDB collection 不存在: {name}")
            return []

        # 构建查询参数
        query_params = {
            "query_embeddings": [query_embedding],
            "n_results": top_k,
            "include": ["documents", "metadatas", "distances"],
        }
        if filter_metadata:
            query_params["where"] = filter_metadata

        results = collection.query(**query_params)

        # 解析结果
        search_results = []
        if results and results["ids"] and results["ids"][0]:
            ids = results["ids"][0]
            documents = results["documents"][0] if results["documents"] else [""] * len(ids)
            distances = results["distances"][0] if results["distances"] else [0.0] * len(ids)
            metadatas = results["metadatas"][0] if results["metadatas"] else [{}] * len(ids)

            for chunk_id, doc, distance, meta in zip(ids, documents, distances, metadatas):
                # cosine distance → similarity score
                score = 1.0 - distance / 2.0
                score = max(0.0, min(1.0, score))

                if score < score_threshold:
                    continue

                search_results.append(VectorSearchResult(
                    chunk_id=chunk_id,
                    score=round(score, 4),
                    content=doc or "",
                    metadata=meta or {},
                ))

        return search_results

    async def get_collection_count(self, kb_id: str) -> int:
        """获取 collection 中的向量数量"""
        name = self._collection_name(kb_id)
        try:
            collection = self._client.get_collection(name=name)
            return collection.count()
        except ValueError:
            return 0
