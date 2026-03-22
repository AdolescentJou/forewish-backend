"""切片器抽象基类

定义所有切片器必须实现的接口和通用数据结构。
切片器负责将长文本分割成适合向量检索的小段。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any


@dataclass
class ChunkConfig:
    """切片配置

    从 KnowledgeBase 模型映射而来，控制切片器的行为。

    Attributes:
        chunk_size:    每个分段的目标字符数
        chunk_overlap: 相邻分段之间的重叠字符数（保证上下文连续）
        separators:    自定义分隔符列表（优先级从高到低）
    """
    chunk_size: int = 500
    chunk_overlap: int = 50
    separators: Optional[List[str]] = None


@dataclass
class ChunkItem:
    """单个分段结果

    切片器处理后输出的每一个文本片段。

    Attributes:
        content:         分段文本内容
        chunk_index:     在文档中的序号（从 0 开始）
        chunk_type:      分段类型（text/faq_question/faq_answer/parent/child）
        parent_index:    父段序号（仅 child 类型有值）
        token_count:     该段的 token 数（近似估算）
        metadata:        额外元数据（如原始页码、标题等）
    """
    content: str
    chunk_index: int = 0
    chunk_type: str = "text"       # text | faq_question | faq_answer | parent | child
    parent_index: Optional[int] = None
    token_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


def estimate_token_count(text: str) -> int:
    """估算文本的 token 数

    粗略估算规则：
    - 英文按空格分词后约 1 token/word
    - 中文约 1.5 字符/token
    - 混合文本取加权平均

    这个估算仅用于统计目的，不需要精确。
    """
    if not text:
        return 0
    # 简单方法：中文字符数 + 英文单词数
    chinese_chars = sum(1 for c in text if '\u4e00' <= c <= '\u9fff')
    non_chinese = text
    for c in text:
        if '\u4e00' <= c <= '\u9fff':
            non_chinese = non_chinese.replace(c, ' ', 1)
    english_words = len(non_chinese.split())
    return chinese_chars + english_words


class BaseChunker(ABC):
    """切片器抽象基类

    所有切片策略都继承此类，实现 chunk 方法。
    """

    @abstractmethod
    async def chunk(
        self,
        text: str,
        config: Optional[ChunkConfig] = None,
    ) -> List[ChunkItem]:
        """将文本切分为多个片段

        Args:
            text:   待切片的文本
            config: 切片配置

        Returns:
            ChunkItem 列表
        """
        pass
