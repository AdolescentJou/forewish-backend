# RAG 模块设计文档

基于检索增强生成（Retrieval-Augmented Generation）的知识库管理模块，为前端提供知识库创建、文档录入、智能检索的完整能力。

## 模块总览

```
app/rag/
├── models/                          # 数据模型层
│   ├── knowledge_base.py            # 知识库 ORM（MySQL）
│   ├── document.py                  # 文档 & 分段 ORM（MySQL）
│   └── schemas.py                   # Pydantic 请求/响应模型
│
├── services/                        # 业务服务层
│   ├── knowledge_base_service.py    # 知识库 CRUD
│   ├── document_service.py          # 文档上传 & 处理编排
│   ├── embedding_service.py         # 向量化服务
│   ├── retrieval_service.py         # 检索服务（语义搜索 + 混合检索）
│   │
│   ├── parser/                      # 文档解析器
│   │   ├── base_parser.py           # 解析器抽象基类
│   │   ├── pdf_parser.py            # PDF 解析（支持图片/表格提取）
│   │   ├── docx_parser.py           # Word 文档解析
│   │   ├── web_parser.py            # 网页抓取 & 正文提取
│   │   └── text_parser.py           # 纯文本 / Markdown 解析
│   │
│   └── chunker/                     # 切片策略
│       ├── base_chunker.py          # 切片器抽象基类
│       ├── auto_chunker.py          # 自动分段与清洗（默认推荐）
│       ├── custom_chunker.py        # 自定义分段（可调 chunk_size/overlap）
│       ├── faq_chunker.py           # 自动生成 FAQ 型分段
│       └── parent_child_chunker.py  # 父子分段（父段召回、子段检索）
│
├── api/                             # API 路由层
│   ├── knowledge_base_routes.py     # 知识库管理接口
│   ├── document_routes.py           # 文档管理接口
│   └── retrieval_routes.py          # 检索接口
│
└── vector_store/                    # 向量存储层
    ├── base_store.py                # 向量存储抽象基类
    └── chroma_store.py              # ChromaDB 实现
```

## 数据模型

### knowledge_bases 表

知识库是文档的容器，每个知识库有独立的解析/切片/向量化配置。

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int | 自增主键 |
| kb_id | varchar(36) | 知识库唯一标识（UUID） |
| name | varchar(255) | 知识库名称 |
| description | text | 知识库描述 |
| embedding_model | varchar(100) | 向量化模型（如 text-embedding-miffy-002） |
| chunk_strategy | enum | 切片策略：auto / custom / faq / parent_child |
| chunk_size | int | 分段长度（custom 模式生效） |
| chunk_overlap | int | 分段重叠（custom 模式生效） |
| parse_image | bool | 是否提取图片 |
| parse_image_text | bool | 是否提取图片文字（OCR） |
| parse_table | bool | 是否提取表格 |
| document_count | int | 文档数量（冗余计数） |
| status | enum | 状态：active / inactive |
| created_by | varchar(100) | 创建者 |

### documents 表

记录每份上传/录入的文档及其处理状态。

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int | 自增主键 |
| doc_id | varchar(36) | 文档唯一标识（UUID） |
| kb_id | varchar(36) | 所属知识库 ID |
| name | varchar(255) | 文档名称 |
| file_type | enum | 类型：pdf / docx / txt / md / url |
| file_path | varchar(500) | 文件存储路径 |
| source_url | varchar(1000) | 来源 URL（网页类型） |
| file_size | int | 文件大小（字节） |
| chunk_count | int | 分段数量 |
| token_count | int | 总 token 数 |
| status | enum | 状态：pending / processing / completed / failed |
| error_message | text | 处理失败的错误信息 |
| metadata_info | json | 额外元数据 |

### document_chunks 表

文档经过切片后的最小检索单元，关联向量存储中的 embedding。

| 字段 | 类型 | 说明 |
|------|------|------|
| id | int | 自增主键 |
| chunk_id | varchar(36) | 分段唯一标识（UUID） |
| doc_id | varchar(36) | 所属文档 ID |
| kb_id | varchar(36) | 所属知识库 ID |
| content | text | 分段文本内容 |
| chunk_index | int | 在文档中的序号 |
| chunk_type | enum | 类型：text / faq_question / faq_answer / parent / child |
| parent_chunk_id | varchar(36) | 父分段 ID（父子分段模式） |
| token_count | int | 该段 token 数 |
| metadata_info | json | 元数据（页码、标题层级等） |

> embedding 向量存储在 ChromaDB 中，通过 chunk_id 与 MySQL 中的 chunk 记录关联。

## 处理流程

```
用户上传文档 / 录入网页 URL
        │
        ▼
┌──────────────────┐
│  DocumentService  │  ← 编排整个处理流程
└────────┬─────────┘
         │
    ①  解析原文
         │
         ▼
┌──────────────────┐
│     Parser        │  ← 根据 file_type 选择对应解析器
│  (PDF/DOCX/Web)   │     提取纯文本 + 元数据（页码、标题等）
└────────┬─────────┘
         │
    ②  文本切片
         │
         ▼
┌──────────────────┐
│     Chunker       │  ← 根据知识库配置选择切片策略
│  (Auto/Custom/    │     输出 Chunk 列表
│   FAQ/ParentChild)│
└────────┬─────────┘
         │
    ③  向量化
         │
         ▼
┌──────────────────┐
│ EmbeddingService  │  ← 调用 Embedding 模型生成向量
└────────┬─────────┘
         │
    ④  存储
         │
         ▼
┌──────────────────┐
│  VectorStore      │  ← 写入 ChromaDB（向量 + 元数据）
│  (ChromaDB)       │     同时写入 MySQL（chunk 记录）
└──────────────────┘
```

## 检索流程

```
用户查询
  │
  ▼
EmbeddingService  →  将查询文本向量化
  │
  ▼
VectorStore       →  在 ChromaDB 中做相似度搜索（Top-K）
  │
  ▼
RetrievalService  →  从 MySQL 补充 chunk 的完整元数据
  │                   支持混合检索（向量 + 关键词）
  ▼
返回相关文档片段
```

## 切片策略说明

### 1. 自动分段与清洗（auto）— 默认推荐

- 使用 RecursiveCharacterTextSplitter
- 按段落、句子、词等层级递归分割
- 自动清洗空白、特殊字符
- 适用于大部分文档，开箱即用

### 2. 自定义分段与清洗（custom）

- 用户可配置 chunk_size（分段长度）和 chunk_overlap（重叠长度）
- 可选分隔符
- 适用于对分段粒度有特殊要求的场景

### 3. 自动生成 FAQ（faq）

- 通过 LLM 从长文本中提取问答对
- 每个 FAQ 作为独立 chunk（question + answer）
- 适用于客服知识库、帮助文档

### 4. 父子分段（parent_child）

- 子段：较小粒度，用于精准检索
- 父段：较大粒度，用于完整上下文召回
- 检索时匹配子段，返回时返回父段
- 适用于需要保持上下文完整性的场景

## API 接口

### 知识库管理

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/v1/knowledge-bases | 创建知识库 |
| GET | /api/v1/knowledge-bases | 获取知识库列表 |
| GET | /api/v1/knowledge-bases/{kb_id} | 获取知识库详情 |
| PUT | /api/v1/knowledge-bases/{kb_id} | 更新知识库配置 |
| DELETE | /api/v1/knowledge-bases/{kb_id} | 删除知识库 |

### 文档管理

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/v1/knowledge-bases/{kb_id}/documents/upload | 上传文档 |
| POST | /api/v1/knowledge-bases/{kb_id}/documents/web | 从网页录入 |
| GET | /api/v1/knowledge-bases/{kb_id}/documents | 获取文档列表 |
| GET | /api/v1/knowledge-bases/{kb_id}/documents/{doc_id} | 获取文档详情 |
| GET | /api/v1/knowledge-bases/{kb_id}/documents/{doc_id}/chunks | 获取文档分段 |
| DELETE | /api/v1/knowledge-bases/{kb_id}/documents/{doc_id} | 删除文档 |
| POST | /api/v1/knowledge-bases/{kb_id}/documents/{doc_id}/reprocess | 重新处理文档 |

### 检索

| 方法 | 路径 | 说明 |
|------|------|------|
| POST | /api/v1/knowledge-bases/{kb_id}/search | 在指定知识库中检索 |
| POST | /api/v1/knowledge-bases/search | 跨知识库检索 |

## 前端操作台配置项

创建/编辑知识库时，前端需展示以下配置面板：

### 文档解析策略

- **图片提取**（toggle）— 是否从文档中提取图片
- **图片文字提取**（toggle）— 是否对图片做 OCR 识别
- **表格提取**（toggle）— 是否将表格转为结构化文本

### 切片方式（单选）

- **自动分段与清洗** — 默认选中，适合不了解参数的用户
- **自定义分段与清洗** — 展开额外配置：chunk_size、chunk_overlap、分隔符
- **自动生成 FAQ** — 通过 LLM 提取 FAQ 型分段
- **父子分段** — 子段用于检索，父段用于召回

### 向量化模型

- **Embedding 模型**（下拉选择）— 选择 embedding 模型进行向量化

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| EMBEDDING_API_BASE | 同 OPENAI_API_BASE | Embedding API 地址 |
| EMBEDDING_API_KEY | 同 OPENAI_API_KEY | Embedding API Key |
| EMBEDDING_MODEL | text-embedding-ada-002 | 默认 Embedding 模型 |
| CHROMA_PERSIST_DIR | ./chroma_data | ChromaDB 持久化目录 |
| CHROMA_COLLECTION_PREFIX | kb_ | ChromaDB collection 前缀 |
| RAG_UPLOAD_DIR | ./uploaded_docs | 上传文件存储目录 |
| RAG_DEFAULT_CHUNK_SIZE | 500 | 默认分段长度 |
| RAG_DEFAULT_CHUNK_OVERLAP | 50 | 默认分段重叠 |
