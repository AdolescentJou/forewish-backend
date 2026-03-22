"""PDF 文档解析器

使用 pdfplumber 提取 PDF 中的文本内容。
支持：
  - 逐页提取文本
  - 表格提取（转为 Markdown 格式的表格文本）
  - 记录页码元数据

依赖：pip install pdfplumber
"""

from typing import Optional
from loguru import logger

from .base_parser import BaseParser, ParseConfig, ParseResult


class PDFParser(BaseParser):
    """PDF 文档解析器

    使用 pdfplumber 逐页解析 PDF 文件，
    可选择性地提取表格并转换为可读的文本格式。
    """

    async def parse(
        self,
        source: str,
        config: Optional[ParseConfig] = None,
    ) -> ParseResult:
        """解析 PDF 文件

        Args:
            source: PDF 文件路径
            config: 解析配置

        Returns:
            ParseResult: 提取的文本和元数据
        """
        config = config or ParseConfig()

        try:
            import pdfplumber
        except ImportError:
            raise ImportError("PDF 解析需要 pdfplumber，请运行: pip install pdfplumber")

        pages_text = []
        total_pages = 0

        logger.info(f"开始解析 PDF: {source}")

        with pdfplumber.open(source) as pdf:
            total_pages = len(pdf.pages)

            for i, page in enumerate(pdf.pages):
                page_content_parts = []

                # 提取页面文本
                text = page.extract_text()
                if text:
                    page_content_parts.append(text.strip())

                # 提取表格（如果启用）
                if config.parse_table:
                    tables = page.extract_tables()
                    for table in tables:
                        table_text = self._table_to_markdown(table)
                        if table_text:
                            page_content_parts.append(table_text)

                page_text = "\n\n".join(page_content_parts)
                if page_text:
                    pages_text.append(page_text)

        full_text = "\n\n".join(pages_text)

        logger.info(f"PDF 解析完成: {total_pages} 页, {len(full_text)} 字符")

        return ParseResult(
            text=full_text,
            metadata={
                "total_pages": total_pages,
                "source": source,
                "file_type": "pdf",
            },
            pages=pages_text,
        )

    @staticmethod
    def _table_to_markdown(table: list) -> str:
        """将 pdfplumber 提取的表格转换为 Markdown 格式

        Args:
            table: pdfplumber 提取的二维列表

        Returns:
            Markdown 格式的表格文本
        """
        if not table or not table[0]:
            return ""

        lines = []
        # 清洗单元格内容：None → 空字符串，去除换行
        cleaned_table = []
        for row in table:
            cleaned_row = [(cell or "").replace("\n", " ").strip() for cell in row]
            cleaned_table.append(cleaned_row)

        # 表头
        header = cleaned_table[0]
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * len(header)) + " |")

        # 数据行
        for row in cleaned_table[1:]:
            # 确保列数与表头一致
            while len(row) < len(header):
                row.append("")
            lines.append("| " + " | ".join(row[:len(header)]) + " |")

        return "\n".join(lines)
