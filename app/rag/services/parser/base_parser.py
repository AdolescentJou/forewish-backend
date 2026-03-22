"""文档解析器抽象基类

定义所有解析器必须实现的接口和通用数据结构。
每种文件格式（PDF/DOCX/Web/Text）各自实现一个子类。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any


@dataclass
class ParseConfig:
    """文档解析配置

    从 KnowledgeBase 模型的配置字段映射而来，
    控制解析器在处理文档时的行为。

    Attributes:
        parse_image:      是否提取文档中的图片
        parse_image_text: 是否对图片进行 OCR 文字提取
        parse_table:      是否将表格转为结构化文本
    """
    parse_image: bool = True
    parse_image_text: bool = False
    parse_table: bool = True


@dataclass
class ParseResult:
    """文档解析结果

    解析器处理完文档后返回此结构，
    包含提取出的文本内容和元数据。

    Attributes:
        text:     提取出的纯文本内容
        metadata: 文档级元数据（如页数、作者、标题等）
        pages:    按页/段组织的文本列表（用于保留页码信息）
    """
    text: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)
    pages: List[str] = field(default_factory=list)


class BaseParser(ABC):
    """文档解析器抽象基类

    所有文件格式的解析器都继承此类，实现 parse 方法。
    parse 方法负责读取文件/URL，提取纯文本和元数据。
    """

    @abstractmethod
    async def parse(
        self,
        source: str,
        config: Optional[ParseConfig] = None,
    ) -> ParseResult:
        """解析文档，提取文本内容

        Args:
            source: 文件路径或 URL
            config: 解析配置（从知识库配置映射）

        Returns:
            ParseResult: 包含文本内容和元数据
        """
        pass
