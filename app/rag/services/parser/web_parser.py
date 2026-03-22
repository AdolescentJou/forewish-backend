"""网页解析器

使用 httpx 抓取网页，BeautifulSoup 提取正文内容。
支持：
  - 抓取网页 HTML
  - 提取正文文本（去除导航、广告等噪声）
  - 提取网页标题
  - 提取表格（转为 Markdown 格式）

依赖：pip install httpx beautifulsoup4
"""

from typing import Optional
from loguru import logger

from .base_parser import BaseParser, ParseConfig, ParseResult


class WebParser(BaseParser):
    """网页内容解析器

    通过 HTTP 请求抓取网页，使用 BeautifulSoup 解析 HTML，
    提取有意义的正文内容，过滤掉导航栏、侧边栏、脚注等噪声。
    """

    # 需要移除的 HTML 标签（通常是导航、广告等非正文内容）
    NOISE_TAGS = [
        "script", "style", "nav", "header", "footer",
        "aside", "iframe", "noscript", "form",
    ]

    # 正文容器的常见 CSS 类名/ID（优先从这些区域提取）
    CONTENT_SELECTORS = [
        "article",
        "[role='main']",
        ".main-content",
        ".post-content",
        ".article-content",
        ".entry-content",
        "#content",
        "main",
    ]

    async def parse(
        self,
        source: str,
        config: Optional[ParseConfig] = None,
    ) -> ParseResult:
        """解析网页内容

        Args:
            source: 网页 URL
            config: 解析配置

        Returns:
            ParseResult: 提取的文本和元数据
        """
        config = config or ParseConfig()

        try:
            import httpx
            from bs4 import BeautifulSoup
        except ImportError:
            raise ImportError(
                "网页解析需要 httpx 和 beautifulsoup4，"
                "请运行: pip install httpx beautifulsoup4"
            )

        logger.info(f"开始抓取网页: {source}")

        # 抓取网页
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=30.0,
        ) as client:
            response = await client.get(
                source,
                headers={
                    "User-Agent": (
                        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                        "AppleWebKit/537.36 (KHTML, like Gecko) "
                        "Chrome/120.0.0.0 Safari/537.36"
                    )
                },
            )
            response.raise_for_status()
            html = response.text

        # 解析 HTML
        soup = BeautifulSoup(html, "html.parser")

        # 提取标题
        title = ""
        title_tag = soup.find("title")
        if title_tag:
            title = title_tag.get_text(strip=True)

        # 移除噪声标签
        for tag_name in self.NOISE_TAGS:
            for tag in soup.find_all(tag_name):
                tag.decompose()

        # 尝试从正文容器中提取内容（优先级从高到低）
        content_element = None
        for selector in self.CONTENT_SELECTORS:
            content_element = soup.select_one(selector)
            if content_element:
                break

        # 如果没找到正文容器，使用 body
        if content_element is None:
            content_element = soup.find("body") or soup

        # 提取文本
        content_parts = []

        # 提取表格（如果启用）
        if config.parse_table:
            for table in content_element.find_all("table"):
                table_text = self._html_table_to_markdown(table)
                if table_text:
                    content_parts.append(table_text)
                table.decompose()

        # 提取正文段落
        text = content_element.get_text(separator="\n", strip=True)
        # 清洗：合并多个空行为一个
        lines = [line.strip() for line in text.split("\n") if line.strip()]
        text = "\n\n".join(lines)
        content_parts.insert(0, text)

        full_text = "\n\n".join(content_parts)

        logger.info(f"网页解析完成: {title}, {len(full_text)} 字符")

        return ParseResult(
            text=full_text,
            metadata={
                "source": source,
                "file_type": "url",
                "title": title,
                "url": source,
            },
            pages=[full_text],
        )

    @staticmethod
    def _html_table_to_markdown(table) -> str:
        """将 HTML table 元素转换为 Markdown 格式"""
        rows = []
        for tr in table.find_all("tr"):
            cells = []
            for td in tr.find_all(["td", "th"]):
                cells.append(td.get_text(strip=True).replace("\n", " "))
            if cells:
                rows.append(cells)

        if not rows:
            return ""

        lines = []
        col_count = max(len(row) for row in rows)
        # 表头
        header = rows[0] + [""] * (col_count - len(rows[0]))
        lines.append("| " + " | ".join(header) + " |")
        lines.append("| " + " | ".join(["---"] * col_count) + " |")
        # 数据行
        for row in rows[1:]:
            row = row + [""] * (col_count - len(row))
            lines.append("| " + " | ".join(row[:col_count]) + " |")

        return "\n".join(lines)
