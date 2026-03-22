---
name: exam_generation
description: 智能试卷生成技能，使用 LangGraph 多 Agent 协作自动生成考试试卷。支持单选题、填空题、解答题三种题型的并行生成，可自动配图和联网搜索增强。当用户需要出题、生成试卷、生成练习题、模拟考试等时调用此技能。
---

# 试卷生成技能 (exam_generation)

## 概述

智能试卷生成技能，使用 LangGraph 多 Agent 协作自动生成考试试卷。支持单选题、填空题、解答题三种题型的并行生成，可自动配图和联网搜索增强。

## 何时调用

当用户的意图涉及以下场景时，应调用此技能：

- 明确要求"出题"、"生成试卷"、"做一套题"
- 要求生成"练习题"、"模拟考试"、"考试题目"
- 要求某个科目或知识点的"习题"、"测试"
- 指定了题型数量（如"5道选择题"、"3道解答题"）
- 要求生成特定难度或范围的试题

## 不应调用

以下场景**不应该**调用此技能：

- 用户询问知识点、概念解释、学习方法
- 用户要求解题思路或解答某道具体的题目
- 用户闲聊、打招呼、问好
- 用户咨询非出题相关的教育问题

## 能力

- **多题型支持**：单选题、填空题、解答题
- **并行生成**：三种题型通过 LangGraph Send 机制并行生成，提升效率
- **联网搜索增强**：通过 MCP 工具搜索最新知识，确保题目内容准确
- **自动配图**：为标注了"需要配图"的题目自动生成相关插图
- **结构化分析**：两阶段分析架构（Tool-calling + 结构化输出），精确理解出题需求
- **流式输出**：支持 SSE 实时流式返回生成进度

## Scripts

可执行脚本位于 `scripts/` 目录下：

### `scripts/generate_exam.py`

试卷生成的核心工作流脚本，基于 LangGraph 编排多个 Agent 协作完成试卷生成。

**入口函数：**
- `execute(context)` — 非流式执行，返回 `{"response": "...", "saved_file_path": "..."}`
- `execute_stream(context)` — 流式执行，逐步 yield 事件字典

**内部工作流：**

```
用户请求
   │
   ▼
AnalyzerAgent（需求分析 + 联网搜索）
   │
   ├─ Send ──▶ MultipleChoiceAgent（单选题）─┐
   ├─ Send ──▶ FillBlankAgent（填空题）──────┼─▶ IllustrationAgent（配图）
   └─ Send ──▶ EssayAgent（解答题）─────────┘         │
                                                       ▼
                                              AggregatorAgent（汇总保存）
                                                       │
                                                       ▼
                                                  返回试卷结果
```

**涉及的 Agent：**

| Agent | 职责 |
|-------|------|
| AnalyzerAgent | 分析出题需求（两阶段：Tool-calling + 结构化输出） |
| MultipleChoiceAgent | 生成单选题 |
| FillBlankAgent | 生成填空题 |
| EssayAgent | 生成解答题 |
| IllustrationAgent | 为标注了"需要配图"的题目生成插图 |
| AggregatorAgent | 汇总整合 + 保存文件 + 写入数据库 |

## 输入

此技能通过 MainAgent 传入的 context 获取信息：

| 字段 | 类型 | 说明 |
|------|------|------|
| messages | List[Dict] | 消息列表（含历史 + 当前用户消息） |
| summary | str | 历史对话摘要 |
| context | Dict | 额外上下文（如 force_exam_generation） |

## 输出

| 字段 | 类型 | 说明 |
|------|------|------|
| response | str | 生成的试卷内容（Markdown 格式） |
| saved_file_path | str \| None | 保存的文件路径（如有） |

## 示例触发语句

- "帮我出一套高中数学试卷，10道选择题5道填空题3道解答题"
- "生成一份初中英语模拟考试"
- "出5道关于Python列表的选择题"
- "来一套难度较高的物理力学练习题"
- "给我做一份小学三年级数学期末考试卷"
