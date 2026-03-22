"""向量化（Embedding）服务

负责将文本转换为向量表示。
通过 OpenAI 兼容的 Embedding API 生成向量。

支持：
  - 单文本向量化
  - 批量文本向量化（自动分批，避免 API 限制）
  - 可配置的模型和 API 地址

用法：
    service = get_embedding_service()
    vector = await service.embed_text("你好世界")
    vectors = await service.embed_texts(["文本1", "文本2", "文本3"])
"""

from typing import List, Optional
from loguru import logger


class EmbeddingService:
    """向量化服务

    封装 Embedding API 调用，支持单条和批量向量化。
    使用 OpenAI 兼容的 API 格式，可对接各种 Embedding 服务。
    """

    # 每次 API 调用最多处理的文本数量（避免请求体过大）
    BATCH_SIZE = 100

    def __init__(
        self,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        api_base: Optional[str] = None,
    ):
        """初始化 Embedding 服务

        如果不传参数，则从全局配置读取。

        Args:
            model:    Embedding 模型名称
            api_key:  API Key
            api_base: API Base URL
        """
        from app.config import get_settings
        settings = get_settings()

        self.model = model or settings.embedding_model
        # 如果 embedding 专用配置为空，则回退到 openai 的配置
        self.api_key = api_key or settings.embedding_api_key or settings.openai_api_key
        self.api_base = api_base or settings.embedding_api_base or settings.openai_api_base

        self._client = None

    def _get_client(self):
        """懒加载 OpenAI 客户端"""
        if self._client is None:
            try:
                from openai import AsyncOpenAI
            except ImportError:
                raise ImportError("Embedding 服务需要 openai，请运行: pip install openai")

            self._client = AsyncOpenAI(
                api_key=self.api_key,
                base_url=self.api_base,
            )
        return self._client

    async def embed_text(self, text: str) -> List[float]:
        """将单条文本转换为向量

        Args:
            text: 输入文本

        Returns:
            向量（float 数组）
        """
        results = await self.embed_texts([text])
        return results[0]

    async def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """批量将文本转换为向量

        自动按 BATCH_SIZE 分批调用 API，避免单次请求过大。

        Args:
            texts: 输入文本列表

        Returns:
            向量列表（与输入文本一一对应）
        """
        if not texts:
            return []

        client = self._get_client()
        all_embeddings = []

        # 分批处理
        for i in range(0, len(texts), self.BATCH_SIZE):
            batch = texts[i:i + self.BATCH_SIZE]

            # 预处理：替换空文本（API 不接受空字符串）
            processed_batch = [t if t.strip() else " " for t in batch]

            try:
                response = await client.embeddings.create(
                    model=self.model,
                    input=processed_batch,
                )

                # OpenAI API 返回的 embedding 按 index 排序
                batch_embeddings = [item.embedding for item in response.data]
                all_embeddings.extend(batch_embeddings)

                logger.debug(
                    f"Embedding 批次完成: {len(batch)} 条文本, "
                    f"维度={len(batch_embeddings[0]) if batch_embeddings else 0}"
                )

            except Exception as e:
                logger.error(f"Embedding API 调用失败: {e}")
                raise

        logger.info(f"向量化完成: {len(texts)} 条文本 → {len(all_embeddings)} 个向量")
        return all_embeddings


# 全局单例
_embedding_service = None


def get_embedding_service() -> EmbeddingService:
    """获取 Embedding 服务单例"""
    global _embedding_service
    if _embedding_service is None:
        _embedding_service = EmbeddingService()
    return _embedding_service
