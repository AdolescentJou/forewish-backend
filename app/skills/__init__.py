"""Skills 模块 - 技能注册中心

每个 Skill 是一个独立目录，标准结构：
- SKILL.md: 技能规格说明文档（必需，含 YAML frontmatter，供 MainAgent 读取）
- scripts/: 运行脚本（含 execute/execute_stream 函数即为可执行技能）

技能发现机制：
- discover_skills() 扫描 app/skills/ 下的子目录
- 有 SKILL.md → 注册为技能
- scripts/ 下有含 execute() 的 .py 脚本 → 标记为可执行，自动适配 BaseSkill 接口
"""
from .base_skill import BaseSkill

__all__ = ["BaseSkill"]
