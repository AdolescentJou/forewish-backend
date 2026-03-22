"""自动分段与清洗（推荐）

使用 LangChain 的 RecursiveCharacterTextSplitter，
按段落 → 句子 → 词等层级递归分割文本，自动选择最佳分割点。

特点：
  - 开箱即用，无需手动调参
  - 默认 chunk_size=500, overlap=50
  - 自动清洗空白字符和特殊字符
  - 优先在段落和句子边界处分割，保持语义完整
"""

from typing import Optional, List
from loguru import logger

from .base_chunker import BaseChunker, ChunkConfig, ChunkItem, estimate_token_count


class AutoChunker(BaseChunker):
    """自动分段切片器

    适合不了解参数的用户，以合理的默认值进行分段。
    内部使用 RecursiveCharacterTextSplitter，分隔符优先级：
    双换行 > 单换行 > 句号/问号/叹号 > 分号/逗号 > 空格 > 字符
    """

    # 默认分隔符优先级（从高到低）
    # 优先在段落分界处分割，保证每个 chunk 的语义完整性
    DEFAULT_SEPARATORS = [
        "\n\n",     # 段落分界
        "\n",       # 行分界
        "。",       # 中文句号
        "！",       # 中文叹号
        "？",       # 中文问号
        ".",        # 英文句号
        "!",
        "?",
        "；",       # 中文分号
        ";",        # 英文分号
        "，",       # 中文逗号
        ",",        # 英文逗号
        " ",        # 空格
        "",         # 兜底：逐字符分割
    ]

    async def chunk(
        self,
        text: str,
        config: Optional[ChunkConfig] = None,
    ) -> List[ChunkItem]:
        """自动分段

        Args:
            text:   待切片的文本
            config: 切片配置（使用默认值即可）

        Returns:
            ChunkItem 列表
        """
        config = config or ChunkConfig()

        # 预清洗：去除多余空白
        text = self._clean_text(text)

        if not text:
            return []

        try:
            from langchain_text_splitters import RecursiveCharacterTextSplitter
        except ImportError:
            raise ImportError(
                "自动分段需要 langchain-text-splitters，"
                "请运行: pip install langchain-text-splitters"
            )

        splitter = RecursiveCharacterTextSplitter(
            chunk_size=config.chunk_size,
            chunk_overlap=config.chunk_overlap,
            separators=self.DEFAULT_SEPARATORS,
            length_function=len,
            is_separator_regex=False,
        )

        # 执行分割
        raw_chunks = splitter.split_text(text)

        # 封装为 ChunkItem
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

        logger.info(f"自动分段完成: 输入 {len(text)} 字符 → {len(items)} 个分段")
        return items

    @staticmethod
    def _clean_text(text: str) -> str:
        """清洗文本：合并多余空行、去除特殊字符"""
        import re
        # 合并连续空行为单个空行
        text = re.sub(r'\n{3,}', '\n\n', text)
        # 去除零宽字符等不可见字符
        text = re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]', '', text)
        return text.strip()
