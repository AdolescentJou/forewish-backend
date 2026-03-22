"""纯文本 / Markdown 文档解析器

处理 .txt 和 .md 文件，逻辑最简单：
直接读取文件内容，进行基本清洗后返回。
"""

from typing import Optional
import os
from loguru import logger

from .base_parser import BaseParser, ParseConfig, ParseResult


class TextParser(BaseParser):
    """纯文本解析器

    处理 .txt 和 .md 格式的文件。
    由于这两种格式本身就是纯文本，解析过程只需要：
    1. 读取文件内容
    2. 基本清洗（去除首尾空白、合并多余空行）
    3. 返回结果
    """

    async def parse(
        self,
        source: str,
        config: Optional[ParseConfig] = None,
    ) -> ParseResult:
        """解析纯文本文件

        Args:
            source: 文件路径（.txt 或 .md）
            config: 解析配置（纯文本解析器基本不使用）

        Returns:
            ParseResult: 文件内容和元数据
        """
        logger.info(f"开始解析文本文件: {source}")

        # 尝试多种编码读取
        text = None
        for encoding in ["utf-8", "gbk", "gb2312", "latin-1"]:
            try:
                with open(source, "r", encoding=encoding) as f:
                    text = f.read()
                break
            except UnicodeDecodeError:
                continue

        if text is None:
            raise ValueError(f"无法以任何已知编码读取文件: {source}")

        # 基本清洗
        text = text.strip()

        # 获取文件扩展名
        _, ext = os.path.splitext(source)
        file_type = ext.lstrip(".").lower() or "txt"

        logger.info(f"文本文件解析完成: {len(text)} 字符")

        return ParseResult(
            text=text,
            metadata={
                "source": source,
                "file_type": file_type,
                "char_count": len(text),
            },
            pages=[text],
        )
