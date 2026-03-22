"""解答题生成Agent"""

from typing import Dict, Any
from langchain_core.prompts import ChatPromptTemplate
from .base_agent import BaseAgent
from loguru import logger


class EssayAgent(BaseAgent):
    """解答题生成Agent"""

    def __init__(self):
        super().__init__(name="essay", description="生成解答题")
        logger.info("✅ EssayAgent 已初始化")

        self.generation_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    """你是一个专业的解答题生成专家。

请根据要求生成高质量的解答题，格式如下：

1. [题目内容，要求详细描述问题]
   [需要配图: 简要描述需要画什么图]（如需要）
   参考答案：
   [详细的参考答案]
   
   评分要点：
   - [要点1]
   - [要点2]
   - [要点3]

要求：
- 题目开放性强，考查综合能力
- 提供详细的参考答案
- 列出明确的评分要点
- 难度符合要求

配图标注规则（非常重要，请严格遵守）：
{illustration_rule}

主题：{topic}
数量：{count}道
难度：{difficulty}
{additional_req}
{rag_reference}""",
                ),
                ("user", "请生成解答题"),
            ]
        )

    # 用户明确要求配图时的规则
    ILLUSTRATION_RULE_REQUIRED = """用户明确要求所有题目都需要配图！你必须为【每一道题】都添加配图标记。
- 在每道题的题目文字末尾（参考答案之前）另起一行添加标记：[需要配图: 简要描述需要画什么图]
- 描述要具体、清晰，便于画图工具理解并生成准确的图片
- 示例：[需要配图: 一个简单的串联电路，包含电池、开关和两个电阻R1和R2]
- 每道题都必须有这个标记，不允许省略"""

    # 用户未要求配图时的规则（LLM自行判断）
    ILLUSTRATION_RULE_OPTIONAL = """如果某道题涉及图形、图表、坐标系、电路图、化学结构、实验装置、流程图等需要配图才能更好理解的内容，请在该题题目文字末尾（参考答案之前）另起一行添加标记：[需要配图: 简要描述需要画什么图]
- 示例：[需要配图: 一个简单的串联电路，包含电池、开关和两个电阻R1和R2]
- 如果题目是纯文字、不需要图示，则不要添加此标记"""

    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """生成解答题"""
        logger.info("=" * 60)
        logger.info("🔄 [EssayAgent] 开始执行")
        logger.info("=" * 60)
        
        analysis = state.get("analysis_result", {})
        requirements = analysis.get("requirements") or {}

        topic = requirements.get("topic", "通用知识")
        count = requirements.get("essay_count", 0)
        difficulty = requirements.get("difficulty", "中等")
        need_illustration = requirements.get("need_illustration", False)
        additional_requirements = requirements.get("additional_requirements") or ""

        logger.info(f"📝 生成参数:")
        logger.info(f"   主题: {topic}")
        logger.info(f"   数量: {count} 道")
        logger.info(f"   难度: {difficulty}")
        logger.info(f"   配图: {'✅ 需要' if need_illustration else '❌ 不需要'}")

        # 如果不需要生成解答题，直接返回
        if count == 0:
            logger.info("⏭️  无需生成解答题，跳过")
            logger.info("✅ [EssayAgent] 执行完成\n")
            # 🔥 只返回修改的字段
            return {"essay_questions": ""}

        # 根据是否需要配图选择不同的规则
        illustration_rule = (
            self.ILLUSTRATION_RULE_REQUIRED if need_illustration
            else self.ILLUSTRATION_RULE_OPTIONAL
        )

        additional_req = f"额外要求：{additional_requirements}" if additional_requirements else ""

        # RAG 知识库参考资料
        rag_context = state.get("rag_context", "")
        rag_reference = ""
        if rag_context:
            rag_reference = (
                "\n【知识库参考资料】\n"
                "以下是从用户指定的知识库中检索到的相关内容，请基于这些资料出题，"
                "确保题目内容与资料中的知识点紧密相关：\n"
                + rag_context
            )
            logger.info(f"📚 [EssayAgent] 使用 RAG 参考资料出题")

        # 使用LLM生成解答题
        logger.info(f"🤖 调用 LLM 生成 {count} 道解答题...")
        chain = self.generation_prompt | self.llm
        response = await chain.ainvoke({
            "topic": topic,
            "count": count,
            "difficulty": difficulty,
            "illustration_rule": illustration_rule,
            "additional_req": additional_req,
            "rag_reference": rag_reference,
        })

        logger.info(f"✅ 解答题生成完成 (字数: {len(response.content)})")
        logger.info("✅ [EssayAgent] 执行完成\n")

        # 🔥 只返回修改的字段
        return {"essay_questions": response.content}

    def should_continue(self, state: Dict[str, Any]) -> bool:
        """生成完成后继续"""
        return True
