"""历史聊天记录汇总 & 上下文压缩 Agent

参考 context-compact.ts 的设计，支持：
1. 可配置的压缩参数（token 阈值、保留消息数等）
2. 双策略：截断（truncate）和 总结（summarize）
3. 结构化摘要 Prompt（任务/进度/待办/关键信息，200 字以内）
4. 消息分割机制（旧消息参与总结，近期消息保留原文）
5. 近期消息作为上下文参考，提升摘要质量
6. Token 阈值检测
7. 错误降级处理
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, Any, List, Literal, Optional

from langchain_core.prompts import ChatPromptTemplate
from loguru import logger

from .base_agent import BaseAgent


# ======================================================================
# 配置
# ======================================================================


class CompactStrategy(str, Enum):
    """上下文压缩策略"""
    TRUNCATE = "truncate"
    SUMMARIZE = "summarize"


@dataclass
class CompactConfig:
    """上下文压缩配置

    Attributes:
        token_threshold: Token 阈值，超过则触发压缩
        strategy: 压缩策略（截断 / 总结）
        keep_last_messages: 截断时保留的最新消息数量
        preserve_recent_messages: 总结时保留的近期消息数量（不参与总结，但作为上下文参考）
        max_summary_length: 摘要最大字数
    """
    token_threshold: int = 60000
    strategy: CompactStrategy = CompactStrategy.SUMMARIZE
    keep_last_messages: int = 10
    preserve_recent_messages: int = 4
    max_summary_length: int = 200


# ======================================================================
# 结构化摘要 Prompt
# ======================================================================

COMPACT_SYSTEM_PROMPT = """你是一名专业的对话信息压缩专家。你的任务是对用户和AI的对话历史进行精准总结，以便在上下文长度受限时保留最关键的信息。

## 总结要求

请围绕以下四个核心维度进行总结，控制在 {max_summary_length} 字以内：

### 1. 任务目标（之前在做什么）
- 用户最初提出的核心需求是什么？
- 当前正在进行什么类型的任务？（如：代码开发、文件操作、数据分析、问题排查等）

### 2. 当前进度（进度如何）
- 已经完成了哪些关键步骤？
- 目前处于什么阶段？（刚开始/进行中/接近尾声）
- 有哪些中间成果或产出？

### 3. 待办事项（接下来还要做什么）
- 明确列出下一步需要执行的操作
- 还有哪些子任务待完成？
- 用户还有哪些未满足的需求？

### 4. 关键上下文（哪些关键信息与接下来的事情相关联）
- 重要的文件路径、变量名、配置项
- 已确认的技术方案或决策
- 需要记住的约束条件或特殊要求
- 之前出现的错误及解决方案

## 输出格式

请按以下格式输出：

【任务】简要描述正在进行的核心任务（1句话）
【进度】已完成...，当前...（1-2句话）
【待办】下一步需要：1. ... 2. ...（列出关键步骤）
【关键信息】需要注意：...（保留技术细节、路径、决策等）

## 注意事项

- 省略礼貌用语、重复确认、示例代码等冗余内容
- 保留具体的文件路径、命令、参数等技术细节
- 确保总结后的信息足以让AI继续协助完成任务
"""


class SummaryAgent(BaseAgent):
    """历史聊天记录汇总 & 上下文压缩 Agent

    支持两种使用方式：
    1. process(state)   — 兼容原有接口，生成摘要字符串放入 state["summary"]
    2. compact(messages) — 新接口，返回压缩后的消息列表 + 摘要
    """

    def __init__(self, config: Optional[CompactConfig] = None):
        super().__init__(
            name="summary",
            description="汇总最近的聊天记录，提取关键信息；支持上下文压缩"
        )
        self.config = config or CompactConfig()
        logger.info(
            f"✅ SummaryAgent 已初始化 "
            f"(strategy={self.config.strategy.value}, "
            f"threshold={self.config.token_threshold}, "
            f"keep_last={self.config.keep_last_messages}, "
            f"preserve_recent={self.config.preserve_recent_messages})"
        )

        # 结构化摘要 prompt
        self.summary_prompt = ChatPromptTemplate.from_messages([
            ("system", COMPACT_SYSTEM_PROMPT),
            ("user", "{user_prompt}")
        ])

    # ==================================================================
    # Token 阈值检测
    # ==================================================================

    def should_compact(self, token_count: int) -> bool:
        """检查是否需要压缩（不执行压缩）

        Args:
            token_count: 当前消息列表的 token 数

        Returns:
            是否超过阈值
        """
        return token_count > self.config.token_threshold

    # ==================================================================
    # 消息分割
    # ==================================================================

    @staticmethod
    def _split_messages(
        messages: List[Dict[str, str]],
        n: int,
    ) -> tuple[List[Dict[str, str]], List[Dict[str, str]]]:
        """将消息列表拆分为旧消息和近期消息

        从末尾往前数，直到 user/assistant 消息达到 n 条为止。

        Args:
            messages: 完整消息列表
            n: 需要保留的近期 user/assistant 消息条数

        Returns:
            (pre_messages, post_messages)
            pre_messages: 需要被总结/截断的旧消息
            post_messages: 保留原文的近期消息
        """
        pre_messages = list(messages)
        post_messages: List[Dict[str, str]] = []
        counted = 0

        while counted < n and pre_messages:
            msg = pre_messages.pop()
            post_messages.insert(0, msg)
            role = msg.get("role", "")
            if role in ("user", "assistant"):
                counted += 1

        return pre_messages, post_messages

    # ==================================================================
    # 摘要生成（核心）
    # ==================================================================

    async def _generate_summary(
        self,
        messages: List[Dict[str, str]],
        recent_messages: Optional[List[Dict[str, str]]] = None,
    ) -> str:
        """调用 LLM 生成结构化摘要

        Args:
            messages: 需要被总结的消息
            recent_messages: 近期消息（作为上下文参考，不参与总结）

        Returns:
            摘要文本
        """
        # 构建 user prompt
        history_text = "\n\n".join(
            f"{m.get('role', 'user')}: {m.get('content', '')}"
            for m in messages
        )
        user_prompt = f"请对以下对话历史进行简洁的总结，提取关键信息和上下文：\n{history_text}"

        if recent_messages:
            recent_text = "\n\n".join(
                f"{m.get('role', 'user')}: {m.get('content', '')}"
                for m in recent_messages
            )
            user_prompt += (
                f"\n\n以下为最新的对话记录，无需总结，作为你提取关键信息的参考:\n{recent_text}"
            )

        try:
            chain = self.summary_prompt | self.llm
            response = await chain.ainvoke({
                "user_prompt": user_prompt,
                "max_summary_length": self.config.max_summary_length,
            })
            summary = response.content.strip()
            # 截断到最大长度
            if len(summary) > self.config.max_summary_length:
                summary = summary[:self.config.max_summary_length]
            return summary
        except Exception as e:
            logger.warning(f"⚠️ 摘要生成失败，使用降级方案: {e}")
            return f"[对话历史已压缩，包含 {len(messages)} 条消息]"

    # ==================================================================
    # 截断策略
    # ==================================================================

    def _execute_truncate(
        self, messages: List[Dict[str, str]]
    ) -> List[Dict[str, str]]:
        """截断策略：只保留最近 N 条消息

        Args:
            messages: 完整消息列表（不含 system）

        Returns:
            截断后的消息列表
        """
        _, post_messages = self._split_messages(
            messages, self.config.keep_last_messages
        )
        return post_messages

    # ==================================================================
    # 总结策略
    # ==================================================================

    async def _execute_summarize(
        self, messages: List[Dict[str, str]]
    ) -> tuple[str, List[Dict[str, str]]]:
        """总结策略：对旧消息生成摘要，保留近期消息

        Args:
            messages: 完整消息列表（不含 system）

        Returns:
            (summary, preserved_messages)
        """
        pre_messages, post_messages = self._split_messages(
            messages, self.config.preserve_recent_messages
        )

        if pre_messages:
            summary = await self._generate_summary(pre_messages, post_messages)
        else:
            # 没有旧消息，直接对所有消息总结
            summary = await self._generate_summary(post_messages)

        return summary, post_messages

    # ==================================================================
    # 公共接口: compact（新接口，返回压缩后消息列表）
    # ==================================================================

    async def compact(
        self, messages: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """压缩上下文（新接口）

        根据策略压缩消息列表，返回压缩后的消息和摘要。

        Args:
            messages: 完整消息列表

        Returns:
            {
                "summary": "结构化摘要",
                "messages": [压缩后的消息列表],
                "compacted": True/False（是否执行了压缩）
            }
        """
        logger.info("=" * 60)
        logger.info("🔄 [SummaryAgent] compact 开始执行")
        logger.info(f"📊 消息总数: {len(messages)}")
        logger.info(f"📐 策略: {self.config.strategy.value}")
        logger.info("=" * 60)

        # 消息太少，不需要压缩
        if len(messages) < 2:
            logger.info("⏭️  消息数量不足，跳过压缩")
            return {"summary": "", "messages": messages, "compacted": False}

        strategy = self.config.strategy

        try:
            if strategy == CompactStrategy.TRUNCATE:
                truncated = self._execute_truncate(messages)
                logger.info(f"✂️  截断完成: {len(messages)} → {len(truncated)} 条")
                return {
                    "summary": "",
                    "messages": truncated,
                    "compacted": True,
                }

            elif strategy == CompactStrategy.SUMMARIZE:
                summary, preserved = await self._execute_summarize(messages)
                # 构建压缩后的消息列表：摘要消息 + 保留的近期消息
                summary_msg = {
                    "role": "user",
                    "content": f"[历史对话摘要] {summary}",
                }
                compressed = [summary_msg] + preserved
                logger.info(
                    f"📝 总结完成: {len(messages)} → 1(摘要) + {len(preserved)}(保留) 条"
                )
                logger.info(f"📋 摘要: {summary[:100]}...")
                return {
                    "summary": summary,
                    "messages": compressed,
                    "compacted": True,
                }

            else:
                logger.warning(f"⚠️ 未知策略: {strategy}，跳过压缩")
                return {"summary": "", "messages": messages, "compacted": False}

        except Exception as e:
            logger.error(f"❌ 压缩失败，返回原消息: {e}")
            return {"summary": "", "messages": messages, "compacted": False}

    # ==================================================================
    # 兼容接口: process（原有接口）
    # ==================================================================

    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """处理并汇总历史记录（兼容原有接口）

        使用总结策略生成结构化摘要。
        """
        logger.info("=" * 60)
        logger.info("🔄 [SummaryAgent] 开始执行")
        logger.info("=" * 60)

        messages = state.get("messages", [])
        logger.info(f"📊 历史消息总数: {len(messages)}")

        # 如果消息少于 2 条，不需要汇总
        if len(messages) < 2:
            logger.info("⏭️  消息数量少于2条，跳过汇总")
            state["summary"] = ""
            logger.info("✅ [SummaryAgent] 执行完成\n")
            return state

        # 分割消息：旧消息参与总结，近期消息保留作为参考
        pre_messages, post_messages = self._split_messages(
            messages, self.config.preserve_recent_messages
        )

        logger.info(
            f"📝 消息分割: {len(pre_messages)} 条旧消息 + "
            f"{len(post_messages)} 条近期消息"
        )

        # 使用 LLM 生成结构化摘要
        logger.info("🤖 调用 LLM 生成结构化摘要...")
        if pre_messages:
            summary = await self._generate_summary(pre_messages, post_messages)
        else:
            summary = await self._generate_summary(post_messages)

        # 截断到最大长度
        if len(summary) > self.config.max_summary_length:
            summary = summary[:self.config.max_summary_length]

        logger.info(f"📋 生成摘要 ({len(summary)} 字): {summary[:100]}...")

        state["summary"] = summary
        logger.info("✅ [SummaryAgent] 执行完成\n")
        return state

    def should_continue(self, state: Dict[str, Any]) -> bool:
        """汇总完成后继续"""
        return True
