"""自定义分段与清洗

用户可自行配置 chunk_size（分段长度）和 chunk_overlap（重叠长度），
精确控制分段粒度。适用于对分段效果有特定要求的场景。

与 AutoChunker 的区别：
  - AutoChunker 使用固定的默认参数
  - CustomChunker 允许用户完全自定义参数
  - CustomChunker 支持用户自定义分隔符
"""

from typing import Optional, List
from loguru import logger

from .base_chunker import BaseChunker, ChunkConfig, ChunkItem, estimate_token_count


class CustomChunker(BaseChunker):
    """自定义分段切片器

    完全按用户配置的 chunk_size 和 chunk_overlap 进行分段。
    用户还可以通过 config.separators 指定分隔符优先级。
    """

    async def chunk(
        self,
        text: str,
        config: Optional[ChunkConfig] = None,
    ) -> List[ChunkItem]:
        """自定义分段

        Args:
            text:   待切片的文本
            config: 切片配置（chunk_size/chunk_overlap 由用户指定）

        Returns:
            ChunkItem 列表
        """
        config = config or ChunkConfig()

        if not text.strip():
            return []

        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
        except ImportError:
            raise ImportError(
                "自定义分段需要 langchain-text-splitters，"
                "请运行: pip install langchain-text-splitters"
            )

        # 如果用户提供了自定义分隔符则使用，否则使用默认分隔符
        separators = config.separators or [
            "\n\n", "\n", "。", ".", "！", "!", "？", "?",
            "；", ";", "，", ",", " ", ""
        ]

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=config.chunk_size,
            chunk_overlap=config.chunk_overlap,
            separators=separators,
            length_function=len,
        )

        raw_chunks = splitter.split_text(text)

        items = []
        for i, chunk_text in enumerate(raw_chunks):
            chunk_text = chunk_text.strip()
            if not chunk_text:
                continue

            items.append(ChunkItem(
                content=chunk_text,
                chunk_index=i,
                chunk_type="text",
                token_count=estimate_token_count(chunk_text),
            ))

        logger.info(
            f"自定义分段完成: chunk_size={config.chunk_size}, "
            f"overlap={config.chunk_overlap}, "
            f"输入 {len(text)} 字符 → {len(items)} 个分段"
        )
        return items
