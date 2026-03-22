"""应用配置"""
from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    """应用配置类"""
    
    # 应用基础配置
    app_name: str = "EasyExam"
    app_version: str = "0.1.0"
    debug: bool = True
    host: str = "0.0.0.0"
    port: int = 8000
    
    # OpenAI 配置
    openai_api_key: str
    openai_api_base: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4.1"
    openai_max_tokens: int = 8192  # 最大输出 token 数（美团限制：gpt-4.1 最大 4K）
    openai_temperature: float = 0.7  # 生成温度
    
    # MySQL 配置
    mysql_host: str = "localhost"
    mysql_port: int = 3306
    mysql_user: str = "root"
    mysql_password: str = ""
    mysql_database: str = "forewish"
    mysql_charset: str = "utf8mb4"
    
    @property
    def mysql_url(self) -> str:
        """构建 MySQL 异步连接 URL"""
        return (
            f"mysql+aiomysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
            f"?charset={self.mysql_charset}"
        )
    
    @property
    def mysql_sync_url(self) -> str:
        """构建 MySQL 同步连接 URL（用于迁移等）"""
        return (
            f"mysql+pymysql://{self.mysql_user}:{self.mysql_password}"
            f"@{self.mysql_host}:{self.mysql_port}/{self.mysql_database}"
            f"?charset={self.mysql_charset}"
        )
    
    # 图像生成配置（题目配图）
    enable_illustration: bool = True  # 是否启用题目配图功能（默认关闭）
    image_api_base: str = ""  # 图像 API Base URL
    image_api_key: str = ""  # 图像生成 API Key（Friday 申请的 AppId）
    image_model: str = "dall-e-3"  # 图像模型名称
    image_size: str = "1024x1024"  # 图像尺寸

    # Redis 配置
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0
    redis_password: str = ""
    
    # 日志配置
    log_level: str = "INFO"
    log_file: str = "logs/app.log"

    # SERPAPI 配置（联网搜索）
    serpapi_key: str = ""  # SerpAPI Key（注册地址: https://serpapi.com/）

    # MCP 配置
    use_mcp: bool = True  # 是否使用 MCP 模式（True=MCP, False=bind_tools 直连）

    # 后台任务配置
    enable_background_task: bool = False  # 是否启用后台任务机制（Agent 可将耗时工具放到后台执行）
    background_task_timeout: int = 300  # 后台任务超时时间（秒）

    # RAG / Embedding 配置
    embedding_api_base: str = ""  # Embedding API 地址（留空则使用 openai_api_base）
    embedding_api_key: str = ""   # Embedding API Key（留空则使用 openai_api_key）
    embedding_model: str = "text-embedding-ada-002"  # 默认 Embedding 模型

    # ChromaDB 配置
    chroma_persist_dir: str = "./chroma_data"  # ChromaDB 持久化目录

    # RAG 文件管理配置
    rag_upload_dir: str = "./uploaded_docs"    # 上传文件存储目录
    rag_default_chunk_size: int = 500          # 默认分段长度
    rag_default_chunk_overlap: int = 50        # 默认分段重叠

    class Config:
        env_file = ".env"
        case_sensitive = False


@lru_cache()
def get_settings() -> Settings:
    """获取配置单例"""
    return Settings()

