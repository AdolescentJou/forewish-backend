"""向量存储抽象基类

定义向量存储必须实现的接口。
具体实现（ChromaDB、Milvus 等）继承此类。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional


@dataclass
class VectorSearchResult:
    """向量搜索结果

    Attributes:
        chunk_id:  分段 ID（与 MySQL 中的 chunk_id 对应）
        score:     相似度分数（越高越相关，已归一化到 0~1）
        content:   分段文本内容
        metadata:  存储在向量库中的元数据
    """
    chunk_id: str
    score: float
    content: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)


class BaseVectorStore(ABC):
    """向量存储抽象基类

    每个知识库对应一个 collection（向量库中的集合）。
    collection 名称格式：{prefix}{kb_id}
    """

    @abstractmethod
    async def create_collection(self, kb_id: str) -> None:
        """为知识库创建向量集合

        Args:
            kb_id: 知识库 ID
        """
        pass

    @abstractmethod
    async def delete_collection(self, kb_id: str) -> None:
        """删除知识库对应的向量集合

        Args:
            kb_id: 知识库 ID
        """
        pass

    @abstractmethod
    async def add_documents(
        self,
        kb_id: str,
        chunk_ids: List[str],
        texts: List[str],
        embeddings: List[List[float]],
        metadatas: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """批量添加文档分段到向量库

        Args:
            kb_id:      知识库 ID
            chunk_ids:  分段 ID 列表
            texts:      分段文本列表
            embeddings: 向量列表（每个向量是 float 数组）
            metadatas:  元数据列表（可选）
        """
        pass

    @abstractmethod
    async def delete_documents(
        self,
        kb_id: str,
        chunk_ids: List[str],
    ) -> None:
        """批量删除文档分段

        Args:
            kb_id:     知识库 ID
            chunk_ids: 要删除的分段 ID 列表
        """
        pass

    @abstractmethod
    async def search(
        self,
        kb_id: str,
        query_embedding: List[float],
        top_k: int = 5,
        score_threshold: float = 0.0,
        filter_metadata: Optional[Dict[str, Any]] = None,
    ) -> List[VectorSearchResult]:
        """向量相似度搜索

        Args:
            kb_id:           知识库 ID
            query_embedding: 查询文本的向量
            top_k:           返回最相似的 K 条结果
            score_threshold: 相似度阈值（0~1）
            filter_metadata: 元数据过滤条件

        Returns:
            搜索结果列表（按相似度降序）
        """
        pass

    @abstractmethod
    async def get_collection_count(self, kb_id: str) -> int:
        """获取知识库中的向量数量

        Args:
            kb_id: 知识库 ID

        Returns:
            向量数量
        """
        pass
