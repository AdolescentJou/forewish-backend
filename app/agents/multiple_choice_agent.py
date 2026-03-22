"""单选题生成Agent"""

from typing import Dict, Any
from langchain_core.prompts import ChatPromptTemplate
from .base_agent import BaseAgent
from loguru import logger


class MultipleChoiceAgent(BaseAgent):
    """单选题生成Agent"""

    def __init__(self):
        super().__init__(name="multiple_choice", description="生成单选题")
        logger.info("✅ MultipleChoiceAgent 已初始化")

        self.generation_prompt = ChatPromptTemplate.from_messages(
            [
                (
                    "system",
                    """你是一个专业的单选题生成专家。

请根据要求生成高质量的单选题，格式如下：

1. [题目内容]
   [需要配图: 简要描述需要画什么图]（如需要）
   A. [选项A]
   B. [选项B]
   C. [选项C]
   D. [选项D]
   答案：[正确答案]
   解析：[答案解析]

要求：
- 题目清晰明确，没有歧义
- 选项设计合理，干扰项有效
- 必须提供正确答案和详细解析
- 难度符合要求

配图标注规则（非常重要，请严格遵守）：
{illustration_rule}

主题：{topic}
数量：{count}道
难度：{difficulty}
{additional_req}
{rag_reference}""",
                ),
                ("user", "请生成单选题"),
            ]
        )

    # 用户明确要求配图时的规则
    ILLUSTRATION_RULE_REQUIRED = """用户明确要求所有题目都需要配图！你必须为【每一道题】都添加配图标记。
- 在每道题的题目文字末尾（选项之前）另起一行添加标记：[需要配图: 简要描述需要画什么图]
- 描述要具体、清晰，便于画图工具理解并生成准确的图片
- 示例：[需要配图: 直角坐标系中画出二次函数y=x²-2x+1的图像，标注顶点和与x轴的交点]
- 每道题都必须有这个标记，不允许省略"""

    # 用户未要求配图时的规则（LLM自行判断）
    ILLUSTRATION_RULE_OPTIONAL = """如果某道题涉及图形、图表、坐标系、电路图、化学结构、示意图等需要配图才能更好理解的内容，请在该题题目文字末尾（选项之前）另起一行添加标记：[需要配图: 简要描述需要画什么图]
- 示例：[需要配图: 直角坐标系中标注点A(1,2)和点B(3,4)以及连线段AB]
- 如果题目是纯文字、不需要图示，则不要添加此标记"""

    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """生成单选题"""
        logger.info("=" * 60)
        logger.info("🔄 [MultipleChoiceAgent] 开始执行")
        logger.info("=" * 60)

        analysis = state.get("analysis_result", {})
        requirements = analysis.get("requirements") or {}

        topic = requirements.get("topic", "通用知识")
        count = requirements.get("multiple_choice_count", 0)
        difficulty = requirements.get("difficulty", "中等")
        need_illustration = requirements.get("need_illustration", False)
        additional_requirements = requirements.get("additional_requirements") or ""

        logger.info(f"📝 生成参数:")
        logger.info(f"   主题: {topic}")
        logger.info(f"   数量: {count} 道")
        logger.info(f"   难度: {difficulty}")
        logger.info(f"   配图: {'✅ 需要' if need_illustration else '❌ 不需要'}")

        # 如果不需要生成单选题，直接返回
        if count == 0:
            logger.info("⏭️  无需生成单选题，跳过")
            logger.info("✅ [MultipleChoiceAgent] 执行完成\n")
            # 🔥 只返回修改的字段，不返回整个 state
            return {"multiple_choice_questions": ""}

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
            logger.info(f"📚 [MultipleChoiceAgent] 使用 RAG 参考资料出题")

        # 使用LLM生成单选题
        logger.info(f"🤖 调用 LLM 生成 {count} 道单选题...")
        chain = self.generation_prompt | self.llm
        response = await chain.ainvoke({
            "topic": topic,
            "count": count,
            "difficulty": difficulty,
            "illustration_rule": illustration_rule,
            "additional_req": additional_req,
            "rag_reference": rag_reference,
        })

        logger.info(f"✅ 单选题生成完成 (字数: {len(response.content)})")
        logger.info("✅ [MultipleChoiceAgent] 执行完成\n")

        # 🔥 只返回修改的字段，不返回整个 state
        return {"multiple_choice_questions": response.content}

    def should_continue(self, state: Dict[str, Any]) -> bool:
        """生成完成后继续"""
        return True
