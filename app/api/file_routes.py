"""文件管理相关的API路由"""
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from typing import List
from pydantic import BaseModel
from app.utils import get_file_manager
from pathlib import Path

router = APIRouter()


class ExamFile(BaseModel):
    """试卷文件信息"""
    filename: str
    filepath: str
    created_at: str


@router.get("/exams/list", response_model=List[str])
async def list_saved_exams():
    """获取所有已保存的试卷列表"""
    try:
        file_manager = get_file_manager()
        exams = file_manager.get_saved_exams()
        return exams
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"获取试卷列表失败: {str(e)}")


@router.get("/exams/download/{filename}")
async def download_exam(filename: str):
    """下载试卷文件
    
    Args:
        filename: 文件名（不含路径）
    """
    try:
        file_manager = get_file_manager()
        filepath = file_manager.base_dir / filename
        
        if not filepath.exists():
            raise HTTPException(status_code=404, detail="文件不存在")
        
        return FileResponse(
            path=str(filepath),
            filename=filename,
            media_type="text/markdown"
        )
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"下载文件失败: {str(e)}")


@router.get("/exams/read/{filename}")
async def read_exam(filename: str):
    """读取试卷内容
    
    Args:
        filename: 文件名（不含路径）
    """
    try:
        file_manager = get_file_manager()
        content = file_manager.read_exam(filename)
        
        if content is None:
            raise HTTPException(status_code=404, detail="文件不存在")
        
        return {
            "filename": filename,
            "content": content
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"读取文件失败: {str(e)}")


@router.delete("/exams/delete/{filename}")
async def delete_exam(filename: str):
    """删除试卷文件
    
    Args:
        filename: 文件名（不含路径）
    """
    try:
        file_manager = get_file_manager()
        success = file_manager.delete_exam(filename)
        
        if not success:
            raise HTTPException(status_code=404, detail="文件不存在")
        
        return {"message": "文件删除成功", "filename": filename}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"删除文件失败: {str(e)}")

