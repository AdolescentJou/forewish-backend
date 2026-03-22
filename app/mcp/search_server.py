"""
MCP Server —— 联网工具集
========================

【什么是这个文件？】
这是一个 MCP Server（工具提供方），它通过 MCP 协议暴露多个远程工具。
任何 MCP Client（比如你的 AnalyzerAgent、Cursor、Claude Desktop）都可以连接过来调用。

【当前提供的工具】
1. google_search  —— Google 搜索，获取实时信息（需要 SERPAPI_KEY）
2. wikipedia_search —— 维基百科搜索，获取学科知识详解（免费，无需 Key）
3. fetch_webpage  —— 抓取指定 URL 的网页正文（免费，无需 Key）

【它是怎么运行的？】
1. MCP Client（AnalyzerAgent）以 子进程 的方式启动本脚本
2. 本脚本启动后，进入一个事件循环，持续监听 stdin
3. Client 通过 stdin 发送 JSON-RPC 请求（比如 "list_tools" 或 "call_tool"）
4. Server 处理请求，通过 stdout 返回 JSON-RPC 响应

【通信示意图】
                      管道 (stdin/stdout)
    ┌──────────────┐ ◄────────────────────► ┌──────────────────────┐
    │ MCP Client   │                         │ MCP Server           │
    │ (Agent进程)  │  → "list_tools"         │ (本脚本,子进程)       │
    │              │  ← [google_search,      │                      │
    │              │      wikipedia_search,   │                      │
    │              │      fetch_webpage]      │                      │
    │              │                         │                      │
    │              │  → "call_tool"          │                      │
    │              │     name=任意工具名      │  → 执行对应函数       │
    │              │     args={...}          │  ← 返回结果           │
    │              │  ← "结果文本"            │                      │
    └──────────────┘                         └──────────────────────┘

【你不需要手动启动它！】
MCP Client 会自动启动本脚本作为子进程。
但你可以手动测试：python -m app.mcp.search_server
"""

import os
import sys

# ============================================================================
# 路径处理：确保子进程能正确导入项目模块
# ============================================================================
# 当 MCP Client 以子进程方式启动本脚本时，Python 的模块搜索路径可能不包含项目根目录
# 这里手动把项目根目录加到 sys.path，确保 import 正常工作
_project_root = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

# 加载 .env 文件中的环境变量（如 SERPAPI_KEY）
from dotenv import load_dotenv

load_dotenv()

import re
from html.parser import HTMLParser

import httpx
from mcp.server.fastmcp import FastMCP


# ============================================================================
# 第一步：创建 MCP Server 实例
# ============================================================================
# FastMCP 是 Anthropic 官方提供的 MCP Server 框架
# 它帮你处理了所有 MCP 协议细节（JSON-RPC 解析、消息路由等）
# 你只需要用 @mcp.tool() 装饰函数，它就自动变成一个 MCP 工具
#
# 参数是 Server 的名称，Client 连接时可以看到
mcp = FastMCP("EasyExam Tools")


# ============================================================================
# 第二步：定义 MCP 工具
# ============================================================================
# @mcp.tool() 装饰器的作用：
#   1. 把这个 Python 函数注册为一个 MCP 工具
#   2. 自动从 函数名 → 工具名称
#   3. 自动从 docstring → 工具描述（LLM 会看到这段描述来决定是否调用）
#   4. 自动从 类型注解 → 参数 schema（如 query: str → {"type": "string"}）
#
# 注意：MCP 工具函数建议用 同步函数（def，不是 async def）
#       因为 FastMCP 内部有自己的事件循环来处理 stdio 通信


@mcp.tool()
def google_search(query: str) -> str:
    """搜索 Google 获取实时信息。

    当需要查询最新资讯、热点话题、实时数据、不确定的知识点时使用此工具。
    例如：最新高考政策、某个时事热点、最新技术动态等。

    Args:
        query: 搜索关键词（中文或英文均可）

    Returns:
        搜索结果摘要文本，包含标题、链接和内容片段
    """
    # 从环境变量读取 SerpAPI Key
    # 注意：不能用 app.config.get_settings()，因为本脚本是独立子进程，
    # 环境可能不完整，直接读环境变量最可靠
    serpapi_key = os.getenv("SERPAPI_KEY", "")

    if not serpapi_key:
        return "联网搜索功能未配置（SERPAPI_KEY 为空），无法获取实时信息。"

    url = "https://serpapi.com/search.json"
    params = {
        "q": query,
        "api_key": serpapi_key,
        "engine": "google",
        "num": 5,       # 返回 5 条结果
        "hl": "zh-cn",  # 中文结果优先
        "gl": "cn",     # 中国地区
    }

    try:
        # 注意：这里用 同步的 httpx.Client（不是 AsyncClient）
        # 因为 MCP 工具函数是同步的
        with httpx.Client(timeout=15.0) as client:
            response = client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        # ---- 提取搜索结果 ----
        results = []

        # 1) 精选摘要（Answer Box）—— Google 页面顶部的直接答案
        answer_box = data.get("answer_box")
        if answer_box:
            snippet = answer_box.get("snippet") or answer_box.get("answer", "")
            if snippet:
                results.append(f"【精选摘要】{snippet}")

        # 2) 知识图谱（Knowledge Graph）—— 右侧知识卡片
        knowledge = data.get("knowledge_graph")
        if knowledge:
            desc = knowledge.get("description", "")
            if desc:
                results.append(
                    f"【知识卡片】{knowledge.get('title', '')}: {desc}"
                )

        # 3) 自然搜索结果（Organic Results）—— 常规搜索结果列表
        for item in data.get("organic_results", [])[:5]:
            title = item.get("title", "")
            snippet = item.get("snippet", "")
            link = item.get("link", "")
            if title and snippet:
                results.append(f"• {title}\n  {snippet}\n  来源: {link}")

        if not results:
            return f"Google 搜索 '{query}' 未找到相关结果。"

        return "\n\n".join(results)

    except httpx.HTTPStatusError as e:
        return f"搜索失败（HTTP {e.response.status_code}）"
    except Exception as e:
        return f"搜索失败: {str(e)}"


# ============================================================================
# 工具二：维基百科搜索
# ============================================================================
# 【为什么需要这个工具？】
# Google 搜索返回的是摘要片段，适合了解"最新动态"。
# 但出题时往往需要系统性的学科知识（概念解释、公式推导、历史背景等），
# 维基百科是更好的来源——内容结构化、权威性高、覆盖面广。
#
# 【API 说明】
# 使用的是维基百科官方免费 API，无需申请 Key：
#   https://zh.wikipedia.org/w/api.php?action=query&...
# 返回的是 JSON 格式，包含页面标题、摘要、正文等。
#
# 【添加新工具只需要做一件事】
# 写一个函数，加上 @mcp.tool() 装饰器，就完成了！
# FastMCP 会自动：
#   - 用 函数名 作为工具名（如 wikipedia_search）
#   - 用 docstring 作为工具描述（LLM 看到这个来决定是否调用）
#   - 用 参数类型注解 生成参数 schema


@mcp.tool()
def wikipedia_search(keyword: str, language: str = "zh") -> str:
    """搜索维基百科获取详细的学科知识。

    当需要查询某个知识点的详细解释、概念定义、公式推导、历史背景时使用此工具。
    适合获取系统性的学科知识，如数学定理、物理定律、化学反应、历史事件等。

    注意：此工具返回的是百科全书式的稳定知识，不适合查询时事新闻（时事请用 google_search）。

    Args:
        keyword: 要查询的关键词，如"二次函数"、"牛顿第三定律"、"勾股定理"
        language: 语言代码，默认"zh"（中文），也支持"en"（英文）

    Returns:
        维基百科词条的摘要内容，包含定义和关键信息
    """
    # ---- 维基百科 API 参数说明 ----
    # action=query      : 查询操作
    # list=search       : 先搜索，找到最匹配的词条
    # srsearch          : 搜索关键词
    # srlimit=1         : 只取最匹配的 1 个结果
    # utf8=1            : 返回 UTF-8 编码
    # format=json       : 返回 JSON 格式
    api_url = f"https://{language}.wikipedia.org/w/api.php"

    try:
        with httpx.Client(timeout=15.0) as client:
            # ---- 第一步：搜索词条 ----
            # 先通过搜索 API 找到最匹配的词条标题
            # （因为用户输入的关键词可能不是精确的词条名）
            search_resp = client.get(api_url, params={
                "action": "query",
                "list": "search",
                "srsearch": keyword,
                "srlimit": 1,
                "utf8": 1,
                "format": "json",
            })
            search_resp.raise_for_status()
            search_data = search_resp.json()

            results = search_data.get("query", {}).get("search", [])
            if not results:
                return f"维基百科中未找到与 '{keyword}' 相关的词条。"

            # 取最匹配的词条标题
            page_title = results[0]["title"]

            # ---- 第二步：获取词条内容 ----
            # 用 extracts API 获取词条的纯文本摘要
            # exintro=true    : 只获取引言部分（通常是最精华的概述）
            # explaintext=true: 返回纯文本（不是 HTML）
            # exsectionformat=plain: 段落格式为纯文本
            content_resp = client.get(api_url, params={
                "action": "query",
                "titles": page_title,
                "prop": "extracts",
                "exintro": True,
                "explaintext": True,
                "exsectionformat": "plain",
                "format": "json",
            })
            content_resp.raise_for_status()
            content_data = content_resp.json()

            # API 返回格式: {"query": {"pages": {"12345": {"extract": "..."}}}}
            # 页面 ID 是动态的，所以用 values() 取第一个
            pages = content_data.get("query", {}).get("pages", {})
            page = next(iter(pages.values()), {})
            extract = page.get("extract", "")

            if not extract:
                return f"找到词条 '{page_title}'，但内容为空。"

            # 截取前 2000 字符，避免返回过长内容
            if len(extract) > 2000:
                extract = extract[:2000] + "...(内容过长已截断)"

            wiki_url = f"https://{language}.wikipedia.org/wiki/{page_title}"
            return f"【{page_title}】\n\n{extract}\n\n来源: {wiki_url}"

    except httpx.HTTPStatusError as e:
        return f"维基百科查询失败（HTTP {e.response.status_code}）"
    except Exception as e:
        return f"维基百科查询失败: {str(e)}"


# ============================================================================
# 工具三：网页正文抓取
# ============================================================================
# 【为什么需要这个工具？】
# google_search 只返回搜索结果的简短摘要（snippet），信息量有限。
# 当 LLM 发现某个搜索结果的链接很有价值时（比如一份考试大纲、一篇教学文章），
# 可以用 fetch_webpage 抓取完整正文，获得更详细的信息。
#
# 【典型使用场景】
# Round 1: LLM 调用 google_search("2025高考数学考试大纲")
#          → 返回几个链接，其中一个是教育部官网的大纲页面
# Round 2: LLM 调用 fetch_webpage("https://xxx.gov.cn/gaokao/dagang.html")
#          → 返回大纲全文
# Round 3: LLM 利用大纲内容出题
#
# 【注意多参数工具的写法】
# 这个工具有两个参数（url + max_length），展示了如何定义多参数工具：
# - 必填参数：直接写类型注解  url: str
# - 可选参数：给默认值        max_length: int = 5000
# FastMCP 会自动把它们转换为 JSON Schema：
#   {"properties": {"url": {"type": "string"}, "max_length": {"type": "integer"}},
#    "required": ["url"]}


class _HTMLTextExtractor(HTMLParser):
    """简易 HTML 文本提取器

    将 HTML 转换为纯文本，去除标签但保留文字内容。
    使用 Python 标准库 html.parser，不需要安装额外依赖。

    【工作原理】
    HTMLParser 是一个事件驱动的解析器：
    - 遇到 <script>、<style> 标签 → 忽略其中的内容
    - 遇到 <p>、<br> 等标签    → 换行
    - 遇到普通文本            → 收集起来
    """

    def __init__(self):
        super().__init__()
        self._pieces: list[str] = []  # 收集的文本片段
        self._skip = False            # 是否在 <script>/<style> 内部（需跳过）

    def handle_starttag(self, tag: str, attrs):
        # <script> 和 <style> 里的内容不是正文，标记跳过
        if tag in ("script", "style", "noscript"):
            self._skip = True
        # 块级标签前加换行，让输出更易读
        if tag in ("p", "br", "div", "h1", "h2", "h3", "h4", "li", "tr"):
            self._pieces.append("\n")

    def handle_endtag(self, tag: str):
        if tag in ("script", "style", "noscript"):
            self._skip = False

    def handle_data(self, data: str):
        # 只收集非 script/style 区域的文本
        if not self._skip:
            self._pieces.append(data)

    def get_text(self) -> str:
        """获取提取的纯文本，合并多余空行"""
        raw = "".join(self._pieces)
        # 把连续多个空行压缩为一个
        return re.sub(r"\n{3,}", "\n\n", raw).strip()


@mcp.tool()
def fetch_webpage(url: str, max_length: int = 5000) -> str:
    """抓取指定 URL 的网页正文内容。

    当你从搜索结果中发现一个有价值的链接，想获取更详细的内容时使用此工具。
    例如：获取考试大纲全文、阅读教学文章、查看官方公告等。

    注意：此工具会提取网页的纯文本内容（去除 HTML 标签、脚本和样式），
    不适合获取需要 JavaScript 渲染的页面（如单页应用）。

    Args:
        url: 要抓取的网页 URL（必须以 http:// 或 https:// 开头）
        max_length: 返回内容的最大字符数，默认 5000（避免返回过长内容）

    Returns:
        网页的纯文本内容
    """
    # ---- 参数校验 ----
    if not url.startswith(("http://", "https://")):
        return f"无效的 URL: {url}（必须以 http:// 或 https:// 开头）"

    try:
        with httpx.Client(
            timeout=15.0,
            # 设置 User-Agent，有些网站会拒绝默认的 python-httpx UA
            headers={
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            },
            # 允许自动跟随重定向（很多网页会 301/302 跳转）
            follow_redirects=True,
        ) as client:
            response = client.get(url)
            response.raise_for_status()

            # 获取响应的文本内容
            html = response.text

        # ---- 用 HTMLParser 提取纯文本 ----
        extractor = _HTMLTextExtractor()
        extractor.feed(html)
        text = extractor.get_text()

        if not text:
            return f"成功访问 {url}，但未提取到有效文本内容。"

        # 截取指定长度
        if len(text) > max_length:
            text = text[:max_length] + f"\n\n...(内容过长，已截取前 {max_length} 字符)"

        return f"【网页内容】{url}\n\n{text}"

    except httpx.HTTPStatusError as e:
        return f"网页请求失败（HTTP {e.response.status_code}）: {url}"
    except httpx.ConnectError:
        return f"无法连接到 {url}，请检查 URL 是否正确。"
    except Exception as e:
        return f"网页抓取失败: {str(e)}"


# ============================================================================
# 第三步：启动 MCP Server
# ============================================================================
# 当 MCP Client 以子进程启动本脚本时（python app/mcp/search_server.py），
# 会进入这个入口。
#
# mcp.run(transport="stdio") 做了什么：
#   1. 启动一个事件循环
#   2. 持续从 stdin 读取 JSON-RPC 消息（来自 MCP Client）
#   3. 根据消息类型分发处理：
#      - "initialize"  → 返回 Server 信息和能力
#      - "tools/list"  → 返回所有 @mcp.tool() 注册的工具列表
#      - "tools/call"  → 执行对应的工具函数并返回结果
#   4. 通过 stdout 返回 JSON-RPC 响应
#   5. 循环直到 stdin 关闭（Client 断开连接）
#
# transport 参数说明：
#   - "stdio"  : 通过 stdin/stdout 通信（本地子进程，最简单）
#   - "sse"    : 通过 HTTP Server-Sent Events 通信（支持远程）
#   - "streamable-http" : 通过 HTTP 流式通信（最新标准，支持无状态部署）

if __name__ == "__main__":
    mcp.run(transport="stdio")

