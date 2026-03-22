"""文档切片器

根据知识库配置的切片策略，将解析后的文本分割成适合向量检索的小段。
支持四种策略：自动分段、自定义分段、FAQ 生成、父子分段。

用法：
    from app.rag.services.chunker import get_chunker

    chunker = get_chunker("auto")
    chunks = await chunker.chunk(text, chunk_config)
"""

from .base_chunker import BaseChunker, ChunkConfig, ChunkItem
from .auto_chunker import AutoChunker
from .custom_chunker import CustomChunker
from .faq_chunker import FAQChunker
from .parent_child_chunker import ParentChildChunker


# 切片策略到切片器的映射
_CHUNKER_MAP = {
    "auto": AutoChunker,
    "custom": CustomChunker,
    "faq": FAQChunker,
    "parent_child": ParentChildChunker,
}


def get_chunker(strategy: str) -> BaseChunker:
    """根据策略名称获取对应的切片器

    Args:
        strategy: 切片策略名称（auto/custom/faq/parent_child）

    Returns:
        对应的切片器实例

    Raises:
        ValueError: 不支持的策略
    """
    chunker_class = _CHUNKER_MAP.get(strategy)
    if chunker_class is None:
        raise ValueError(f"不支持的切片策略: {strategy}，支持: {list(_CHUNKER_MAP.keys())}")
    return chunker_class()


__all__ = [
    "BaseChunker", "ChunkConfig", "ChunkItem",
    "AutoChunker", "CustomChunker", "FAQChunker", "ParentChildChunker",
    "get_chunker",
]
