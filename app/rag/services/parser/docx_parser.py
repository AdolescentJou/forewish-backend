"""Word (DOCX) 文档解析器

使用 python-docx 提取 Word 文档中的文本内容。
支持：
  - 段落文本提取
  - 表格提取（转为 Markdown 格式）
  - 保留标题层级信息

依赖：pip install python-docx
"""

from typing import Optional
from loguru import logger

from .base_parser import BaseParser, ParseConfig, ParseResult


class DOCXParser(BaseParser):
    """Word 文档解析器

    逐段落解析 DOCX 文件，提取文本和表格。
    标题段落会标记其层级（Heading 1-6），
    便于后续切片器利用标题结构进行智能分段。
    """

    async def parse(
        self,
        source: str,
        config: Optional[ParseConfig] = None,
    ) -> ParseResult:
        """解析 DOCX 文件

        Args:
            source: DOCX 文件路径
            config: 解析配置

        Returns:
            ParseResult: 提取的文本和元数据
        """
        config = config or ParseConfig()

        try:
            from docx import Document
        except ImportError:
            raise ImportError("DOCX 解析需要 python-docx，请运行: pip install python-docx")

        logger.info(f"开始解析 DOCX: {source}")

        doc = Document(source)
        content_parts = []

        # 遍历文档中的所有段落
        for para in doc.paragraphs:
            text = para.text.strip()
            if not text:
                continue

            # 如果是标题段落，添加 Markdown 风格的标题标记
            # 这样后续切片器可以利用标题层级来智能分段
            if para.style.name.startswith("Heading"):
                try:
                    level = int(para.style.name.replace("Heading ", ""))
                    text = f"{'#' * level} {text}"
                except ValueError:
                    pass

            content_parts.append(text)

        # 提取表格（如果启用）
        if config.parse_table:
            for table in doc.tables:
                table_text = self._table_to_markdown(table)
                if table_text:
                    content_parts.append(table_text)

        full_text = "\n\n".join(content_parts)

        # 提取文档属性作为元数据
        metadata = {
            "source": source,
            "file_type": "docx",
            "paragraph_count": len(doc.paragraphs),
            "table_count": len(doc.tables),
        }
        if doc.core_properties.title:
            metadata["title"] = doc.core_properties.title
        if doc.core_properties.author:
            metadata["author"] = doc.core_properties.author

        logger.info(f"DOCX 解析完成: {len(doc.paragraphs)} 段落, {len(full_text)} 字符")

        return ParseResult(
            text=full_text,
            metadata=metadata,
            pages=[full_text],  # DOCX 没有明确的页概念，整体作为一页
        )

    @staticmethod
    def _table_to_markdown(table) -> str:
        """将 python-docx 的 Table 对象转换为 Markdown 格式"""
        rows = []
        for row in table.rows:
            cells = [cell.text.replace("\n", " ").strip() for cell in row.cells]
            rows.append(cells)

        if not rows:
            return ""

        lines = []
        # 表头
        lines.append("| " + " | ".join(rows[0]) + " |")
        lines.append("| " + " | ".join(["---"] * len(rows[0])) + " |")
        # 数据行
        for row in rows[1:]:
            while len(row) < len(rows[0]):
                row.append("")
            lines.append("| " + " | ".join(row[:len(rows[0])]) + " |")

        return "\n".join(lines)
