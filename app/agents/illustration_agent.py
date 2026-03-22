"""试题配图Agent - 为需要配图的题目生成插图"""

import re
import httpx
from typing import Dict, Any
from langchain_core.prompts import ChatPromptTemplate
from .base_agent import BaseAgent
from loguru import logger


class IllustrationAgent(BaseAgent):
    """试题配图Agent

    工作流程：
    1. 扫描 state 中三类题目文本里的 [需要配图: 描述] 标记
    2. 对每个标记，用 LLM 将中文描述转成英文画图 Prompt
    3. 通过 images/generations 接口调用图像生成模型得到图片 URL
    4. 将标记替换为 [IMG: url]，写回 state

    接口格式（公司 AIGC 平台 OpenAI 代理）：
    POST {base_url}/images/generations
    Authorization: Bearer {api_key}
    Body: { "model": "...", "prompt": "...", "n": 1, "size": "...", "quality": "standard" }
    Response: { "data": [{ "url": "..." }] }
    """

    # 匹配标记：[需要配图: 描述文字] 或 [需要配图：描述文字]
    MARKER_PATTERN = r"\[需要配图[：:]\s*(.+?)\]"

    # URL 提取正则（从模型返回内容中提取图片 URL）
    URL_PATTERN = re.compile(
        r"https?://[^\s\)\]\"']+\.(?:png|jpg|jpeg|webp|gif|bmp|svg)[^\s\)\]\"']*",
        re.IGNORECASE,
    )

    def __init__(self):
        super().__init__(name="illustration", description="为试题生成配图")
        logger.info("✅ IllustrationAgent 已初始化")

        # ---- 解析 image_size → width / height ----
        try:
            w, h = self.settings.image_size.lower().split("x")
            self.image_width = int(w)
            self.image_height = int(h)
        except (ValueError, AttributeError):
            self.image_width = 1024
            self.image_height = 1024

        if self.settings.enable_illustration and self.settings.image_api_base:
            logger.info(
                f"🎨 图像生成已启用: base_url={self.settings.image_api_base}, "
                f"model={self.settings.image_model}, "
                f"size={self.image_width}x{self.image_height}"
            )

        # ---- 配图提示词生成 Prompt ----
        self.prompt_gen = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    """你是一个试卷配图生成专家。
根据题目内容和配图描述，输出一段英文的图像生成提示词。

要求：
- 极简、学术风格、白色背景
- 线条清晰、干净、适合印刷在试卷上
- **必须保留所有数学/科学标注**，包括但不限于：
  · 坐标轴标签（X轴、Y轴、O原点）
  · 关键点的标注（如 A、B、C 点及其坐标值）
  · 函数表达式 / 方程（如 y=x², y=2x+1）
  · 刻度数值（坐标轴上的关键数值）
  · 几何图形的顶点、边长、角度标注
  · 向量、力的方向箭头和大小标注
  · 化学分子式、物理单位等学科符号
- 不要添加与题目无关的装饰性文字或水印
- 在提示词中明确写出需要标注的具体内容（坐标、点名、方程等）

只返回英文配图提示词，不要任何解释。""",
                ),
                ("user", "题目内容：{question}\n配图描述：{description}"),
            ]
        )

        # ---- 固定的正向修饰词 ----
        self.positive_suffix = (
            "simple clean educational illustration, white background, "
            "minimalist line art, exam paper style, "
            "clearly labeled axes and key points, "
            "include all mathematical annotations such as axis labels X Y, "
            "coordinate values, point labels, function equations, tick marks, "
            "no watermark, no decorative text, high detail, professional academic diagram"
        )

    # ------------------------------------------------------------------
    # 主入口
    # ------------------------------------------------------------------
    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """扫描所有题目，为带标记的题目生成配图"""
        logger.info("=" * 60)
        logger.info("🔄 [IllustrationAgent] 开始执行")
        logger.info("=" * 60)

        if not self.settings.enable_illustration:
            logger.info("⏭️  配图功能已关闭 (ENABLE_ILLUSTRATION=false)，跳过")
            logger.info("✅ [IllustrationAgent] 执行完成\n")
            return {}

        if not self.settings.image_api_base:
            logger.warning("⚠️  IMAGE_API_BASE 为空，跳过配图")
            logger.info("✅ [IllustrationAgent] 执行完成\n")
            return {}

        # 依次处理三类题目
        updated: Dict[str, Any] = {}
        question_fields = [
            "multiple_choice_questions",
            "fill_blank_questions",
            "essay_questions",
        ]

        for field in question_fields:
            content = state.get(field, "")
            if not content:
                continue
            processed = await self._process_questions(content, field)
            if processed != content:
                updated[field] = processed

        if not updated:
            logger.info("⏭️  没有需要配图的题目")

        logger.info("✅ [IllustrationAgent] 执行完成\n")
        # 🔥 只返回修改的字段
        return updated

    # ------------------------------------------------------------------
    # 处理单类题目
    # ------------------------------------------------------------------
    async def _process_questions(self, content: str, field_name: str) -> str:
        """处理一类题目中的所有 [需要配图: ...] 标记"""
        markers = list(re.finditer(self.MARKER_PATTERN, content))
        if not markers:
            return content

        logger.info(f"🖼️  [{field_name}] 发现 {len(markers)} 个配图标记")

        # 从后往前替换，保证坐标不偏移
        result = content
        for match in reversed(markers):
            description = match.group(1).strip()

            # 取标记前面至多 200 字作为题目上下文
            ctx_start = max(0, match.start() - 200)
            question_context = content[ctx_start : match.start()].strip()

            try:
                # 1) LLM → 英文配图 Prompt
                logger.info(f"   🤖 生成配图提示词: {description[:50]}...")
                chain = self.prompt_gen | self.llm
                resp = await chain.ainvoke(
                    {"question": question_context, "description": description}
                )
                illustration_prompt = resp.content.strip()

                # 2) 调用画图模型
                logger.info("   🎨 调用画图模型...")
                image_url = await self._generate_image(illustration_prompt)

                if image_url:
                    replacement = f"[IMG: {image_url}]"
                    result = result[: match.start()] + replacement + result[match.end() :]
                    logger.info(f"   ✅ 配图生成成功: {image_url[:80]}...")
                else:
                    # 生成失败，保留原标记不影响试卷内容
                    logger.warning("   ⚠️ 配图生成失败，保留原标记")

            except Exception as e:
                logger.error(f"   ❌ 配图处理出错: {str(e)}")

        return result

    # ------------------------------------------------------------------
    # 调用图像生成模型（httpx → images/generations 接口）
    # ------------------------------------------------------------------
    async def _generate_image(self, prompt: str) -> str | None:
        """通过 httpx 调用公司 AIGC 平台的 images/generations 接口

        请求格式严格对齐 curl 样例：
        POST {base_url}/images/generations
        Authorization: Bearer {api_key}
        Body: { model, prompt, n, size, quality }

        响应格式：
        { "data": [{ "url": "https://..." }] }

        Returns:
            图片 URL 或 None
        """
        positive_prompt = f"{prompt}, {self.positive_suffix}"
        url = f"{self.settings.image_api_base.rstrip('/')}/images/generations"

        # ⚡ 请求体严格对齐 curl 样例，不添加任何多余字段
        payload = {
            "model": self.settings.image_model,
            "prompt": positive_prompt,
            "n": 1,
            "size": self.settings.image_size,
            "quality": "auto",
        }

        headers = {
            "Authorization": f"Bearer {self.settings.image_api_key}",
            "Content-Type": "application/json",
        }

        logger.info(f"📤 请求 URL: {url}")
        logger.info(f"📤 请求头: {headers}")
        logger.info(f"📤 请求体: {payload}")

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                response = await client.post(
                    url,
                    headers=headers,
                    json=payload,
                )

                logger.info(f"📥 响应状态码: {response.status_code}")
                logger.info(f"📥 响应体: {response.text[:500]}")

                response.raise_for_status()
                data = response.json()

            # 从 images/generations 响应中提取图片 URL
            # 响应格式: { "data": [{ "url": "https://..." }] }
            image_data = data.get("data", [])
            if image_data and len(image_data) > 0:
                image_url = image_data[0].get("url", "")
                if image_url:
                    return image_url

            logger.warning(f"图像模型返回了空结果: {data}")
            return None

        except httpx.HTTPStatusError as e:
            logger.error(
                f"图像 API HTTP {e.response.status_code}: "
                f"{e.response.text[:300]}"
            )
            return None
        except Exception as e:
            logger.error(f"图像生成模型调用失败: {str(e)}")
            return None

    @staticmethod
    def _extract_image_url(content: str) -> str | None:
        """从模型返回内容中提取图片 URL

        兼容多种返回格式：
        - 纯 URL 字符串: "https://xxx/image.png"
        - Markdown 图片: "![alt](https://xxx/image.png)"
        - 带其他文字的混合内容
        """
        content = content.strip()

        # 1) 内容本身就是一个干净的 URL
        if content.startswith("http"):
            return content.split()[0]  # 取第一行/第一个空格前

        # 2) 正则提取图片 URL
        match = IllustrationAgent.URL_PATTERN.search(content)
        if match:
            return match.group(0)

        # 3) 内容可能本身就是可用的 URL（不以常见图片后缀结尾）
        if content.startswith("http") or "://" in content:
            return content.split()[0]

        logger.warning(f"无法从模型返回内容中提取图片 URL: {content[:200]}")
        return None

    def should_continue(self, state: Dict[str, Any]) -> bool:
        return True
