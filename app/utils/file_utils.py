"""文件操作工具"""

import os
from datetime import datetime
from typing import Optional
from pathlib import Path


class ExamFileManager:
    """试卷文件管理器"""

    def __init__(self, base_dir: str = "generated_exams"):
        """初始化文件管理器

        Args:
            base_dir: 试卷保存的基础目录（相对于项目根目录）
        """
        # 获取项目根目录
        self.project_root = Path(__file__).parent.parent.parent
        self.base_dir = self.project_root / base_dir

        # 确保目录存在
        self.base_dir.mkdir(exist_ok=True, parents=True)

    def generate_filename(
        self, topic: Optional[str] = None, exam_type: str = "exam"
    ) -> str:
        """生成文件名

        Args:
            topic: 试卷主题
            exam_type: 试卷类型

        Returns:
            文件名（不含路径）
        """
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        if topic:
            # 清理主题名称，移除非法字符
            safe_topic = "".join(
                c for c in topic if c.isalnum() or c in (" ", "-", "_")
            )
            safe_topic = safe_topic.replace(" ", "_")[:30]  # 限制长度
            filename = f"{exam_type}_{safe_topic}_{timestamp}.md"
        else:
            filename = f"{exam_type}_{timestamp}.md"

        return filename

    def save_exam(
        self, content: str, topic: Optional[str] = None, filename: Optional[str] = None
    ) -> str:
        """保存试卷到文件

        Args:
            content: 试卷内容
            topic: 试卷主题
            filename: 自定义文件名（可选）

        Returns:
            保存的文件完整路径
        """
        # 生成文件名
        if filename is None:
            filename = self.generate_filename(topic=topic)

        # 完整路径
        filepath = self.base_dir / filename

        # 写入文件
        with open(filepath, "w", encoding="utf-8") as f:
            f.write(content)

        return str(filepath)

    def get_saved_exams(self) -> list[str]:
        """获取所有已保存的试卷文件列表

        Returns:
            试卷文件路径列表
        """
        if not self.base_dir.exists():
            return []

        exam_files = list(self.base_dir.glob("*.doc"))
        return [str(f) for f in sorted(exam_files, reverse=True)]

    def read_exam(self, filename: str) -> Optional[str]:
        """读取试卷内容

        Args:
            filename: 文件名或完整路径

        Returns:
            试卷内容，如果文件不存在则返回None
        """
        filepath = Path(filename)

        # 如果不是绝对路径，在base_dir中查找
        if not filepath.is_absolute():
            filepath = self.base_dir / filename

        if not filepath.exists():
            return None

        with open(filepath, "r", encoding="utf-8") as f:
            return f.read()

    def delete_exam(self, filename: str) -> bool:
        """删除试卷文件

        Args:
            filename: 文件名或完整路径

        Returns:
            是否成功删除
        """
        filepath = Path(filename)

        # 如果不是绝对路径，在base_dir中查找
        if not filepath.is_absolute():
            filepath = self.base_dir / filename

        if filepath.exists():
            filepath.unlink()
            return True

        return False


# 全局单例
_file_manager = None


def get_file_manager() -> ExamFileManager:
    """获取文件管理器单例"""
    global _file_manager
    if _file_manager is None:
        _file_manager = ExamFileManager()
    return _file_manager
