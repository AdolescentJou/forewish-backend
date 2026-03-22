"""父子分段切片器

采用两级分段策略：
  - 父段（Parent）：较大粒度，保持完整上下文，用于最终返回
  - 子段（Child）：较小粒度，用于精准向量检索匹配

工作原理：
  1. 先按较大的 chunk_size 分出「父段」
  2. 再将每个父段按较小的 chunk_size 分出「子段」
  3. 检索时匹配子段（更精准），但返回时返回父段（上下文更完整）

适用场景：
  - 长文档需要精准检索但又需要完整上下文
  - 学术论文、技术文档、法律条款等

参数说明：
  - config.chunk_size   → 父段大小（默认 1500）
  - config.chunk_overlap → 父段重叠（默认 200）
  - 子段大小固定为父段的 1/3
  - 子段重叠固定为子段的 10%
"""

from typing import Optional, List
from loguru import logger

from .base_chunker import BaseChunker, ChunkConfig, ChunkItem, estimate_token_count


class ParentChildChunker(BaseChunker):
    """父子分段切片器

    先生成大粒度的父段，再将父段细分为小粒度的子段。
    子段记录 parent_index 指向父段，检索时命中子段可回溯到父段。
    """

    # 子段大小 = 父段大小 * CHILD_RATIO
    CHILD_RATIO = 1 / 3
    # 子段重叠 = 子段大小 * CHILD_OVERLAP_RATIO
    CHILD_OVERLAP_RATIO = 0.1

    async def chunk(
        self,
        text: str,
        config: Optional[ChunkConfig] = None,
    ) -> List[ChunkItem]:
        """父子分段

        Args:
            text:   待切片的文本
            config: 切片配置（chunk_size 控制父段大小）

        Returns:
            ChunkItem 列表（父段 + 子段交替排列）
        """
        if not text.strip():
            return []

        # 父段使用较大的 chunk_size，默认 1500
        parent_config = config or ChunkConfig(chunk_size=1500, chunk_overlap=200)
        if parent_config.chunk_size < 300:
            parent_config.chunk_size = 1500

        # 子段参数：大小为父段的 1/3，重叠为子段大小的 10%
        child_chunk_size = max(int(parent_config.chunk_size * self.CHILD_RATIO), 100)
        child_chunk_overlap = max(int(child_chunk_size * self.CHILD_OVERLAP_RATIO), 10)

        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
        except ImportError:
            raise ImportError(
                "父子分段需要 langchain-text-splitters，"
                "请运行: pip install langchain-text-splitters"
            )

        separators = ["\n\n", "\n", "。", ".", "！", "!", "？", "?", "；", ";", " ", ""]

        # ---- 第一步：生成父段 ----
        parent_splitter = RecursiveCharacterTextSplitter(
            chunk_size=parent_config.chunk_size,
            chunk_overlap=parent_config.chunk_overlap,
            separators=separators,
        )
        parent_texts = parent_splitter.split_text(text)

        # ---- 第二步：每个父段再细分为子段 ----
        child_splitter = RecursiveCharacterTextSplitter(
            chunk_size=child_chunk_size,
            chunk_overlap=child_chunk_overlap,
            separators=separators,
        )

        items = []
        global_index = 0

        for parent_idx, parent_text in enumerate(parent_texts):
            parent_text = parent_text.strip()
            if not parent_text:
                continue

            # 添加父段
            parent_item = ChunkItem(
                content=parent_text,
                chunk_index=global_index,
                chunk_type="parent",
                token_count=estimate_token_count(parent_text),
                metadata={"parent_local_index": parent_idx},
            )
            items.append(parent_item)
            parent_global_index = global_index
            global_index += 1

            # 将父段细分为子段
            child_texts = child_splitter.split_text(parent_text)
            for child_text in child_texts:
                child_text = child_text.strip()
                if not child_text:
                    continue

                items.append(ChunkItem(
                    content=child_text,
                    chunk_index=global_index,
                    chunk_type="child",
                    parent_index=parent_global_index,
                    token_count=estimate_token_count(child_text),
                    metadata={"parent_local_index": parent_idx},
                ))
                global_index += 1

        parent_count = sum(1 for item in items if item.chunk_type == "parent")
        child_count = sum(1 for item in items if item.chunk_type == "child")
        logger.info(
            f"父子分段完成: {parent_count} 个父段, {child_count} 个子段, "
            f"父段大小={parent_config.chunk_size}, 子段大小={child_chunk_size}"
        )

        return items
