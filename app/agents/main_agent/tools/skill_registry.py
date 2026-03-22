"""技能注册与自动发现

包含：
- SkillInfo: 技能注册信息数据类
- ScriptSkillAdapter: 脚本适配器（将 scripts/ 模块适配为 BaseSkill）
- discover_skills(): 扫描 app/skills/ 自动发现技能
- extract_brief(): 从 SKILL.md 提取简短描述
- build_skill_briefs(): 构建技能概览文本
"""

from __future__ import annotations

import importlib
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, AsyncGenerator, Dict, Optional

from loguru import logger

from app.skills.base_skill import BaseSkill


# ======================================================================
# 数据类
# ======================================================================


@dataclass
class SkillInfo:
    """技能注册信息（自动发现时构建）"""

    name: str
    brief: str
    dir_path: Path
    full_doc: str
    has_executable: bool = False
    skill_instance: Optional[BaseSkill] = None


class ScriptSkillAdapter(BaseSkill):
    """将 scripts/ 目录下的脚本模块适配为 BaseSkill 接口"""

    def __init__(
        self,
        name: str,
        description: str,
        script_module: ModuleType,
    ):
        self._execute_fn = script_module.execute
        self._execute_stream_fn = getattr(script_module, "execute_stream", None)
        super().__init__(name=name, description=description)

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        return await self._execute_fn(context)

    async def execute_stream(
        self, context: Dict[str, Any]
    ) -> AsyncGenerator[Dict[str, Any], None]:
        if self._execute_stream_fn:
            async for chunk in self._execute_stream_fn(context):
                yield chunk
        else:
            async for chunk in super().execute_stream(context):
                yield chunk


# ======================================================================
# 技能自动发现
# ======================================================================


def discover_skills() -> Dict[str, SkillInfo]:
    """扫描 app/skills/ 下的子目录，自动发现技能"""
    skills_dir = Path(__file__).parent.parent.parent.parent / "skills"
    registry: Dict[str, SkillInfo] = {}

    if not skills_dir.exists():
        logger.warning("⚠️  Skills 目录不存在，跳过自动发现")
        return registry

    logger.info(f"🔍 扫描 Skills 目录: {skills_dir}")

    for item in sorted(skills_dir.iterdir()):
        if not item.is_dir() or item.name.startswith("_"):
            continue

        skill_md = item / "SKILL.md"
        if not skill_md.exists():
            continue

        full_doc = skill_md.read_text(encoding="utf-8")
        brief = extract_brief(full_doc)

        skill_instance = None
        has_executable = False
        scripts_dir = item / "scripts"

        if scripts_dir.is_dir():
            for script_file in sorted(scripts_dir.glob("*.py")):
                if script_file.name.startswith("_"):
                    continue
                module_name = (
                    f"app.skills.{item.name}.scripts.{script_file.stem}"
                )
                try:
                    module = importlib.import_module(module_name)
                    if hasattr(module, "execute") and callable(module.execute):
                        skill_instance = ScriptSkillAdapter(
                            name=item.name,
                            description=brief,
                            script_module=module,
                        )
                        has_executable = True
                        logger.info(
                            f"   🔗 {item.name}: 发现可执行脚本 {script_file.name}"
                        )
                        break
                except Exception as e:
                    logger.debug(
                        f"   ⚠️  {item.name}: 导入脚本 {script_file.name} 失败: {e}"
                    )

        registry[item.name] = SkillInfo(
            name=item.name,
            brief=brief,
            dir_path=item,
            full_doc=full_doc,
            has_executable=has_executable,
            skill_instance=skill_instance,
        )

        status = "✅ 可执行" if has_executable else "📄 仅文档"
        logger.info(f"   {status} {item.name}: {brief[:60]}...")

    logger.info(f"📦 技能自动发现完成，共 {len(registry)} 个技能")
    return registry


def extract_brief(skill_md_content: str) -> str:
    """从 SKILL.md 提取简短描述"""
    lines = skill_md_content.strip().split("\n")

    frontmatter_desc = ""
    if lines and lines[0].strip() == "---":
        for i, line in enumerate(lines[1:], 1):
            if line.strip() == "---":
                break
            if line.strip().startswith("description:"):
                frontmatter_desc = line.split(":", 1)[1].strip()

    if frontmatter_desc:
        return frontmatter_desc

    title = ""
    for line in lines:
        if line.startswith("#") and not line.startswith("##"):
            title = line.lstrip("#").strip()
            break

    brief_lines = []
    in_overview = False
    for line in lines:
        stripped = line.strip()
        if stripped.lower().startswith("## 概述") or stripped.lower().startswith(
            "## overview"
        ):
            in_overview = True
            continue
        if in_overview:
            if stripped.startswith("##"):
                break
            if stripped:
                brief_lines.append(stripped)
            elif brief_lines:
                break

    overview = " ".join(brief_lines) if brief_lines else ""

    if title and overview:
        return f"{title} — {overview}"
    return title or overview or "无描述"


def build_skill_briefs(registry: Dict[str, SkillInfo]) -> str:
    """构建技能概览文本（只有简短描述，不含完整文档）"""
    if not registry:
        return "（暂无可用技能）"

    lines = []
    for i, (name, info) in enumerate(registry.items(), 1):
        tag = "可执行" if info.has_executable else "仅文档"
        lines.append(f"{i}. **{name}**（{tag}）: {info.brief}")
    return "\n".join(lines)

