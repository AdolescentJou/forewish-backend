"""技能基类定义

BaseSkill 是所有可执行技能的接口基类。
ScriptSkillAdapter（在 tools.py 中）会自动将 scripts/ 下的脚本适配为 BaseSkill 接口。
MainAgent 会在 Agent Loop 中通过 execute_skill 工具调用可执行技能。

注意：不是每个技能都需要可执行脚本。技能的最低要求是一个目录 + SKILL.md 文件。
- 有可执行脚本的技能：LLM 可通过 execute_skill 工具自动执行
- 无可执行脚本的技能：LLM 阅读 SKILL.md 后自行决定如何处理
"""

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Any, AsyncGenerator

from loguru import logger


class BaseSkill(ABC):
    """Skill 基类 — 可执行技能的统一接口

    每个 Skill 代表一种独立的能力，例如"生成试卷"、"处理 PDF"等。

    技能目录结构（标准）：
        app/skills/<skill_name>/
        ├── SKILL.md          ← 技能规格说明（必需，含 YAML frontmatter）
        └── scripts/          ← 运行脚本（含 execute 函数即为可执行技能）
            └── xxx.py        ← 脚本需提供 async def execute(context) 入口

    SKILL.md 文件包含：
    - YAML frontmatter（name, description）
    - 技能的功能概述
    - 何时应该调用 / 不应调用
    - Scripts 部分：描述各脚本的作用和入口函数
    - 输入/输出格式
    - 示例触发语句
    """

    def __init__(self, name: str, description: str):
        self.name = name
        self.description = description

        # 自动加载 SKILL.md
        self._skill_doc: str = ""
        self._load_skill_md()

    def _load_skill_md(self) -> None:
        """从 Skill 目录中加载 SKILL.md 文件

        查找路径：app/skills/<skill_name>/SKILL.md
        """
        try:
            skill_dir = Path(__file__).parent / self.name
            skill_md = skill_dir / "SKILL.md"

            if skill_md.exists():
                self._skill_doc = skill_md.read_text(encoding="utf-8")
                logger.info(
                    f"📄 [{self.name}] 已加载 SKILL.md ({len(self._skill_doc)} 字符)"
                )
            else:
                logger.warning(
                    f"⚠️  [{self.name}] 未找到 SKILL.md: {skill_md}"
                )
        except Exception as e:
            logger.warning(f"⚠️  [{self.name}] 加载 SKILL.md 失败: {e}")

    @property
    def skill_doc(self) -> str:
        """获取 SKILL.md 内容"""
        return self._skill_doc

    @abstractmethod
    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        """执行技能

        Args:
            context: 执行上下文，包含:
                - messages: 消息列表（含历史 + 当前用户消息）
                - summary: 历史对话摘要（由 MainAgent 生成）
                - context: 额外上下文信息（如 force_exam_generation 等）

        Returns:
            执行结果，至少包含:
                - response: 响应内容（str）
                - saved_file_path: 保存的文件路径（可选）
        """
        pass

    async def execute_stream(
        self, context: Dict[str, Any]
    ) -> AsyncGenerator[Dict[str, Any], None]:
        """流式执行技能

        默认实现：调用 execute() 并一次性返回结果。
        子类可覆盖此方法以实现真正的流式输出。

        Yields:
            流式事件字典，格式:
                - {"type": "status", "content": "..."}       — 状态提示
                - {"type": "token", "node": "...", "content": "..."} — 逐字内容
                - {"type": "done", "saved_file_path": "...", "final_response": "..."} — 完成
                - {"type": "error", "content": "..."}        — 错误
        """
        try:
            result = await self.execute(context)
            response = result.get("response", "")
            if response:
                yield {"type": "token", "node": self.name, "content": response}
            yield {
                "type": "done",
                "saved_file_path": result.get("saved_file_path"),
                "final_response": response,
            }
        except Exception as e:
            yield {"type": "error", "content": str(e)}

    def get_schema(self) -> Dict[str, str]:
        """返回技能的描述信息，供 MainAgent 构建提示词使用

        如果有 SKILL.md，优先使用 SKILL.md 的内容；
        否则回退到 name + description。
        """
        return {
            "name": self.name,
            "description": self.description,
            "has_doc": bool(self._skill_doc),
        }
