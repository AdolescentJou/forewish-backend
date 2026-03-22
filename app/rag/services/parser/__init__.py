"""文档解析器

根据文件类型自动选择合适的解析器，将各种格式的文档转换为纯文本。
支持的格式：PDF、DOCX、TXT/MD、网页 URL。

用法：
    from app.rag.services.parser import get_parser

    parser = get_parser("pdf")
    result = await parser.parse("/path/to/file.pdf", parse_config)
"""

from .base_parser import BaseParser, ParseConfig, ParseResult
from .pdf_parser import PDFParser
from .docx_parser import DOCXParser
from .web_parser import WebParser
from .text_parser import TextParser


# 文件类型到解析器的映射表
_PARSER_MAP = {
    "pdf": PDFParser,
    "docx": DOCXParser,
    "txt": TextParser,
    "md": TextParser,   # Markdown 也使用纯文本解析器
    "url": WebParser,
}


def get_parser(file_type: str) -> BaseParser:
    """根据文件类型获取对应的解析器实例

    Args:
        file_type: 文件类型（pdf/docx/txt/md/url）

    Returns:
        对应的解析器实例

    Raises:
        ValueError: 不支持的文件类型
    """
    parser_class = _PARSER_MAP.get(file_type)
    if parser_class is None:
        raise ValueError(f"不支持的文件类型: {file_type}，支持: {list(_PARSER_MAP.keys())}")
    return parser_class()


__all__ = [
    "BaseParser", "ParseConfig", "ParseResult",
    "PDFParser", "DOCXParser", "WebParser", "TextParser",
    "get_parser",
]
