"""FAQ 自动生成切片器

通过 LLM 从长文本中提取问答对（FAQ），每个 Q&A 作为独立的检索单元。
适用于客服知识库、帮助文档等场景。

处理流程：
  1. 将长文本按段落初步分块（避免超过 LLM 上下文窗口）
  2. 每个分块发送给 LLM，提取其中的 FAQ
  3. 将所有 FAQ 汇总，每个 Q&A 生成两个 ChunkItem：
     - faq_question: 问题（用于向量检索匹配）
     - faq_answer:   答案（用于返回给用户）
"""

import json
from typing import Optional, List
from loguru import logger

from .base_chunker import BaseChunker, ChunkConfig, ChunkItem, estimate_token_count


class FAQChunker(BaseChunker):
    """FAQ 自动生成切片器

    调用 LLM 从文档文本中提取问答对。
    适合文档内容是知识性、说明性的文本。
    """

    # 发送给 LLM 的提示词模板
    FAQ_EXTRACTION_PROMPT = """请从以下文本中提取所有可能的问答对（FAQ）。
要求：
1. 每个问答对都应该是完整的、自包含的
2. 问题应该简洁明确
3. 答案应该准确、完整
4. 不要遗漏重要信息
5. 以 JSON 数组格式返回

输出格式（严格 JSON）：
[
  {{"question": "问题1", "answer": "答案1"}},
  {{"question": "问题2", "answer": "答案2"}}
]

文本内容：
{text}

请提取 FAQ（只返回 JSON 数组，不要其他内容）："""

    # 每次发送给 LLM 的文本块大小（避免超过上下文窗口）
    LLM_CHUNK_SIZE = 3000

    async def chunk(
        self,
        text: str,
        config: Optional[ChunkConfig] = None,
    ) -> List[ChunkItem]:
        """从文本中提取 FAQ 并生成分段

        Args:
            text:   待处理的文本
            config: 切片配置（FAQ 模式下主要使用 LLM，参数较少）

        Returns:
            ChunkItem 列表（每个 FAQ 生成 question + answer 两个 chunk）
        """
        if not text.strip():
            return []

        # 先按段落粗分，每块不超过 LLM_CHUNK_SIZE
        text_blocks = self._split_for_llm(text)

        # 逐块提取 FAQ
        all_faqs = []
        for block in text_blocks:
            faqs = await self._extract_faqs_from_block(block)
            all_faqs.extend(faqs)

        # 将 FAQ 转换为 ChunkItem
        items = []
        for i, faq in enumerate(all_faqs):
            question = faq.get("question", "").strip()
            answer = faq.get("answer", "").strip()

            if not question or not answer:
                continue

            # 问题 chunk（用于检索匹配）
            items.append(ChunkItem(
                content=question,
                chunk_index=len(items),
                chunk_type="faq_question",
                token_count=estimate_token_count(question),
                metadata={"faq_index": i, "answer": answer},
            ))

            # 答案 chunk（关联到问题）
            items.append(ChunkItem(
                content=answer,
                chunk_index=len(items),
                chunk_type="faq_answer",
                token_count=estimate_token_count(answer),
                metadata={"faq_index": i, "question": question},
            ))

        logger.info(f"FAQ 提取完成: 从 {len(text_blocks)} 个文本块中提取出 {len(all_faqs)} 个 FAQ")
        return items

    def _split_for_llm(self, text: str) -> List[str]:
        """将长文本按段落分成适合 LLM 处理的小块

        确保每块不超过 LLM_CHUNK_SIZE，但尽量在段落边界处分割。
        """
        paragraphs = text.split("\n\n")
        blocks = []
        current_block = ""

        for para in paragraphs:
            if len(current_block) + len(para) > self.LLM_CHUNK_SIZE and current_block:
                blocks.append(current_block.strip())
                current_block = para
            else:
                current_block += "\n\n" + para if current_block else para

        if current_block.strip():
            blocks.append(current_block.strip())

        return blocks

    async def _extract_faqs_from_block(self, text_block: str) -> List[dict]:
        """调用 LLM 从文本块中提取 FAQ

        Args:
            text_block: 文本块

        Returns:
            FAQ 列表 [{"question": "...", "answer": "..."}]
        """
        try:
            from langchain_openai import ChatOpenAI
            from app.config import get_settings

            settings = get_settings()
            llm = ChatOpenAI(
                model=settings.openai_model,
                api_key=settings.openai_api_key,
                base_url=settings.openai_api_base,
                temperature=0.1,
            )

            prompt = self.FAQ_EXTRACTION_PROMPT.format(text=text_block)
            response = await llm.ainvoke(prompt)

            # 尝试解析 JSON 响应
            content = response.content.strip()
            # 有些 LLM 会返回 markdown 代码块包裹的 JSON
            if content.startswith("```"):
                content = content.split("```")[1]
                if content.startswith("json"):
                    content = content[4:]
                content = content.strip()

            faqs = json.loads(content)
            if isinstance(faqs, list):
                return faqs

        except json.JSONDecodeError:
            logger.warning(f"FAQ 提取结果 JSON 解析失败，跳过该文本块")
        except Exception as e:
            logger.error(f"FAQ 提取失败: {e}")

        return []
