"""RAG（检索增强生成）模块

提供知识库管理、文档解析、向量化、语义检索等完整 RAG 能力。

主要组件：
- models/       数据模型（ORM + Pydantic）
- services/     业务逻辑（解析、切片、向量化、检索）
- api/          REST API 路由
- vector_store/ 向量数据库抽象层
"""
