# EasyExam 架构设计文档

## 🏗️ 系统架构

### 整体架构图

```
┌─────────────────────────────────────────────────────────────┐
│                         FastAPI Layer                        │
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │   /chat      │  │/generate-exam│  │   /health    │      │
│  └──────┬───────┘  └──────┬───────┘  └──────────────┘      │
└─────────┼──────────────────┼──────────────────────────────────┘
          │                  │
          └────────┬─────────┘
                   ▼
         ┌─────────────────────┐
         │   Graph Service     │
         │  (LangGraph 编排)    │
         └─────────┬───────────┘
                   │
    ┌──────────────┼──────────────┐
    ▼              ▼              ▼
┌─────────┐  ┌──────────┐  ┌──────────┐
│ Summary │  │ Analyzer │  │Aggregator│
│  Agent  │  │  Agent   │  │  Agent   │
└─────────┘  └────┬─────┘  └──────────┘
                  │
        ┌─────────┼─────────┐
        ▼         ▼         ▼
    ┌────────┐┌────────┐┌────────┐
    │Multiple││  Fill  ││ Essay  │
    │ Choice ││ Blank  ││ Agent  │
    │ Agent  ││ Agent  ││        │
    └────────┘└────────┘└────────┘
```

## 🔄 工作流程详解

### 1. 标准对话流程

```mermaid
graph TD
    A[用户输入] --> B[SummaryAgent]
    B --> C[AnalyzerAgent]
    C --> D{问题类型?}
    D -->|普通问题| E[AggregatorAgent]
    D -->|生成试卷| F[题目生成流程]
    E --> G[返回响应]
    F --> G
```

### 2. 试卷生成流程

```
1. 用户输入："生成5道Python单选题"
   ↓
2. SummaryAgent
   - 读取最近6条历史消息
   - 生成摘要（≤50字）
   - 输出：{"summary": "用户想学Python..."}
   ↓
3. AnalyzerAgent
   - 分析用户意图
   - 提取参数（题型、数量、难度等）
   - 输出：{
       "type": "generate_exam",
       "requirements": {
         "topic": "Python",
         "multiple_choice_count": 5,
         "fill_blank_count": 0,
         "essay_count": 0,
         "difficulty": "中等"
       }
     }
   ↓
4. 路由判断：type == "generate_exam"
   ↓
5. 顺序执行题目生成
   ├─→ MultipleChoiceAgent（生成5道单选题）
   ├─→ FillBlankAgent（跳过，count=0）
   └─→ EssayAgent（跳过，count=0）
   ↓
6. AggregatorAgent
   - 整合所有题目
   - 添加试卷格式（标题、分类、评分）
   - 输出完整试卷
   ↓
7. 返回用户
```

## 🧩 Agent 详细设计

### BaseAgent（基类）

```python
class BaseAgent(ABC):
    - name: str              # Agent名称
    - description: str       # Agent描述
    - llm: ChatOpenAI       # LLM实例
    
    @abstractmethod
    async def process(state: Dict) -> Dict:
        """处理状态，返回更新后的状态"""
        pass
    
    @abstractmethod
    def should_continue(state: Dict) -> bool:
        """判断是否继续执行"""
        pass
```

### 状态（State）结构

```python
{
    "messages": [              # 消息历史
        {"role": "user", "content": "..."},
        {"role": "assistant", "content": "..."}
    ],
    "summary": str,            # 历史摘要
    "analysis_result": {       # 分析结果
        "type": "general|generate_exam",
        "response": str,       # 直接回复（general类型）
        "requirements": {      # 需求参数（generate_exam类型）
            "topic": str,
            "multiple_choice_count": int,
            "fill_blank_count": int,
            "essay_count": int,
            "difficulty": str
        }
    },
    "multiple_choice_questions": str,  # 单选题
    "fill_blank_questions": str,       # 填空题
    "essay_questions": str,            # 解答题
    "final_response": str,             # 最终响应
    "context": dict                    # 额外上下文
}
```

## 📊 数据流

### 输入（Input）

```json
{
  "message": "生成5道Python单选题",
  "history": [
    {"role": "user", "content": "你好"},
    {"role": "assistant", "content": "你好！"}
  ],
  "context": {}
}
```

### 中间状态（State）

每个Agent处理后更新状态：

```json
// 经过 SummaryAgent
{
  "messages": [...],
  "summary": "用户想学习Python"
}

// 经过 AnalyzerAgent
{
  "messages": [...],
  "summary": "用户想学习Python",
  "analysis_result": {
    "type": "generate_exam",
    "requirements": {...}
  }
}

// 经过 MultipleChoiceAgent
{
  "messages": [...],
  "summary": "用户想学习Python",
  "analysis_result": {...},
  "multiple_choice_questions": "1. Python是...\nA. ..."
}

// 经过 AggregatorAgent
{
  "messages": [...],
  "final_response": "# Python基础测试\n\n一、单选题\n..."
}
```

### 输出（Output）

```json
{
  "session_id": "uuid",
  "response": "# Python基础测试\n\n一、单选题\n...",
  "metadata": {
    "message_length": 20,
    "response_length": 1000,
    "history_count": 2
  }
}
```

## 🔧 技术选型

### 核心技术栈

| 技术 | 版本 | 作用 |
|-----|------|-----|
| FastAPI | 0.109.0 | Web框架 |
| LangChain | 0.1.6 | LLM应用框架 |
| LangGraph | 0.0.20 | 多Agent编排 |
| OpenAI | latest | LLM服务 |
| Pydantic | 2.5.3 | 数据验证 |
| Uvicorn | 0.27.0 | ASGI服务器 |

### 为什么选择 LangGraph？

1. **状态管理**：自动管理Agent间的状态传递
2. **可视化**：工作流清晰可见
3. **灵活路由**：支持条件分支和并行执行
4. **错误处理**：内置重试和容错机制
5. **可扩展**：易于添加新的Agent和流程

## 🚀 性能优化

### 1. 并行执行（计划中）

```python
# 当前：顺序执行
multiple_choice → fill_blank → essay

# 优化：并行执行
      ┌─→ multiple_choice ─┐
      ├─→ fill_blank      ─┤→ aggregator
      └─→ essay           ─┘
```

### 2. 缓存策略

- **历史摘要缓存**：相同历史不重复汇总
- **LLM响应缓存**：相同问题返回缓存结果
- **模板缓存**：Prompt模板预编译

### 3. 流式响应（计划中）

使用 SSE（Server-Sent Events）实现流式输出：

```python
@router.post("/chat/stream")
async def chat_stream(request: ConversationRequest):
    async def generate():
        # 逐步返回Agent的处理结果
        yield f"data: {json.dumps({'agent': 'summary', 'status': 'processing'})}\n\n"
        # ...
    
    return StreamingResponse(generate(), media_type="text/event-stream")
```

## 🔐 安全考虑

1. **输入验证**：Pydantic模型验证所有输入
2. **API密钥**：环境变量存储，不提交代码
3. **速率限制**：防止API滥用（计划中）
4. **错误信息**：不泄露敏感信息
5. **CORS配置**：生产环境限制来源

## 📈 扩展计划

### 短期（1-2周）

- [ ] 添加判断题生成Agent
- [ ] 实现Agent并行执行
- [ ] 添加Redis缓存
- [ ] 流式响应支持

### 中期（1-2月）

- [ ] 用户认证系统
- [ ] 试卷历史记录
- [ ] 题目库管理
- [ ] 难度自适应

### 长期（3-6月）

- [ ] 多模态支持（图片题目）
- [ ] 自动评分系统
- [ ] 学习路径推荐
- [ ] 多语言支持

