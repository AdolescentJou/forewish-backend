"""Google 联网搜索工具

使用 SerpAPI 实现 Google 搜索，为 Agent 提供实时联网信息。
SerpAPI 免费额度：100 次/月，足够开发和轻量使用。

注册地址：https://serpapi.com/
"""

import httpx
from langchain_core.tools import tool
from loguru import logger

from app.config import get_settings


@tool
async def google_search(query: str) -> str:
    """搜索 Google 获取实时信息。

    当你需要查询最新资讯、热点话题、实时数据、不确定的知识点时，调用此工具。
    例如：最新高考政策、某个时事热点、最新技术动态等。

    Args:
        query: 搜索关键词（建议使用中文或英文关键词）

    Returns:
        搜索结果摘要，包含标题、链接和内容片段
    """
    settings = get_settings()

    if not settings.serpapi_key:
        logger.warning("⚠️  SERPAPI_KEY 未配置，跳过联网搜索")
        return "联网搜索功能未配置，无法获取实时信息。"

    logger.info(f"🔍 Google 搜索: {query}")

    url = "https://serpapi.com/search.json"
    params = {
        "q": query,
        "api_key": settings.serpapi_key,
        "engine": "google",
        "num": 5,  # 返回 5 条结果
        "hl": "zh-cn",  # 中文结果优先
        "gl": "cn",  # 中国地区
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()

        # ---- 提取搜索结果 ----
        results = []

        # 1) 精选摘要（Answer Box）
        answer_box = data.get("answer_box")
        if answer_box:
            snippet = answer_box.get("snippet") or answer_box.get("answer", "")
            if snippet:
                results.append(f"【精选摘要】{snippet}")

        # 2) 知识图谱（Knowledge Graph）
        knowledge = data.get("knowledge_graph")
        if knowledge:
            desc = knowledge.get("description", "")
            if desc:
                results.append(f"【知识卡片】{knowledge.get('title', '')}: {desc}")

        # 3) 自然搜索结果（Organic Results）
        for item in data.get("organic_results", [])[:5]:
            title = item.get("title", "")
            snippet = item.get("snippet", "")
            link = item.get("link", "")
            if title and snippet:
                results.append(f"• {title}\n  {snippet}\n  来源: {link}")

        if not results:
            logger.info("🔍 搜索无结果")
            return f"Google 搜索 '{query}' 未找到相关结果。"

        result_text = "\n\n".join(results)
        logger.info(f"🔍 搜索完成，获取 {len(results)} 条结果")
        return result_text

    except httpx.HTTPStatusError as e:
        logger.error(f"🔍 搜索 API 错误 {e.response.status_code}: {e.response.text[:200]}")
        return f"搜索失败（HTTP {e.response.status_code}）"
    except Exception as e:
        logger.error(f"🔍 搜索出错: {str(e)}")
        return f"搜索失败: {str(e)}"

