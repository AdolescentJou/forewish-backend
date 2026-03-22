"""结果汇总Agent - 汇总所有Agent的结果"""
from typing import Dict, Any
from pathlib import Path
from langchain_core.prompts import ChatPromptTemplate
from .base_agent import BaseAgent
from app.utils import get_file_manager
from app.database import get_session_factory
from app.services.exam_service import get_exam_service
from loguru import logger


class AggregatorAgent(BaseAgent):
    """结果汇总Agent - 汇总所有子Agent的生成结果"""
    
    def __init__(self):
        super().__init__(
            name="aggregator",
            description="汇总所有Agent的结果并格式化输出"
        )
        
        # 初始化文件管理器
        self.file_manager = get_file_manager()
        
        # 试卷服务
        self.exam_service = get_exam_service()
        
        self.aggregation_prompt = ChatPromptTemplate.from_messages([
            ("system", """你是一个试卷整合专家。

你的任务是将各个Agent生成的题目整合成一份完整的试卷。

要求：
1. 保持所有题目的原始内容和格式
2. 添加试卷标题和说明
3. 按照：一、单选题 二、填空题 三、解答题 的顺序组织
4. 添加总分统计

请将以下内容整合成一份完整的试卷：

单选题：
{multiple_choice}

填空题：
{fill_blank}

解答题：
{essay}"""),
            ("user", "请整合以上内容，生成完整试卷")
        ])
    
    async def process(self, state: Dict[str, Any]) -> Dict[str, Any]:
        """汇总所有结果"""
        logger.info("=" * 60)
        logger.info("🔄 [AggregatorAgent] 开始执行")
        logger.info("=" * 60)
        
        analysis = state.get("analysis_result", {})
        
        # 如果是普通问题，直接返回回复
        if analysis.get("type") == "general":
            logger.info("📌 处理类型: 普通问题")
            response_text = analysis.get("response", "好的，我明白了。")
            logger.info(f"💬 直接回复: {response_text[:100]}...")
            state["messages"].append({
                "role": "assistant",
                "content": response_text
            })
            state["final_response"] = response_text
            logger.info("✅ [AggregatorAgent] 执行完成\n")
            return state
        
        # 如果是生成试卷，汇总所有题目
        logger.info("📌 处理类型: 生成试卷")
        multiple_choice = state.get("multiple_choice_questions", "")
        fill_blank = state.get("fill_blank_questions", "")
        essay = state.get("essay_questions", "")
        
        logger.info("📊 收集到的题目:")
        logger.info(f"   单选题: {'✅ 有' if multiple_choice else '❌ 无'} ({len(multiple_choice)} 字)")
        logger.info(f"   填空题: {'✅ 有' if fill_blank else '❌ 无'} ({len(fill_blank)} 字)")
        logger.info(f"   解答题: {'✅ 有' if essay else '❌ 无'} ({len(essay)} 字)")
        
        # 如果都为空，说明没有生成任何题目
        if not multiple_choice and not fill_blank and not essay:
            logger.warning("⚠️  未生成任何题目")
            response_text = "抱歉，我无法根据您的要求生成试卷。请提供更具体的要求。"
            state["messages"].append({
                "role": "assistant",
                "content": response_text
            })
            state["final_response"] = response_text
            logger.info("✅ [AggregatorAgent] 执行完成\n")
            return state
        
        # 使用LLM整合试卷
        logger.info("🤖 调用 LLM 整合试卷...")
        chain = self.aggregation_prompt | self.llm
        response = await chain.ainvoke({
            "multiple_choice": multiple_choice or "无",
            "fill_blank": fill_blank or "无",
            "essay": essay or "无"
        })
        
        final_response = response.content
        logger.info(f"✅ 试卷整合完成 (总字数: {len(final_response)})")
        
        # 保存试卷到文件
        saved_file_path = None
        context = state.get("context", {})
        
        # 检查是否需要保存文件（默认为True，可以通过context控制）
        save_to_file = context.get("save_to_file", True)
        
        # 从需求中获取主题和参数
        requirements = analysis.get("requirements") or {}
        topic = requirements.get("topic", "试卷")
        difficulty = requirements.get("difficulty", "中等")
        mc_count = requirements.get("multiple_choice_count", 0)
        fb_count = requirements.get("fill_blank_count", 0)
        es_count = requirements.get("essay_count", 0)
        additional_req = requirements.get("additional_requirements")

        if save_to_file:
            try:
                logger.info(f"💾 保存试卷到文件...")
                logger.info(f"   主题: {topic}")
                
                # 保存文件
                saved_file_path = self.file_manager.save_exam(
                    content=final_response,
                    topic=topic
                )
                
                logger.info(f"✅ 试卷已保存: {saved_file_path}")
                
                # 在响应中添加文件路径信息
                file_info = f"\n\n📁 **试卷已保存**\n文件路径: `{saved_file_path}`"
                final_response_with_path = final_response + file_info
                
                state["messages"].append({
                    "role": "assistant",
                    "content": final_response_with_path
                })
                state["final_response"] = final_response_with_path
                state["saved_file_path"] = saved_file_path
                
            except Exception as e:
                logger.error(f"❌ 保存试卷文件失败: {str(e)}")
                # 即使保存失败也返回试卷内容
                state["messages"].append({
                    "role": "assistant",
                    "content": final_response
                })
                state["final_response"] = final_response
        else:
            logger.info("⏭️  跳过文件保存 (save_to_file=False)")
            state["messages"].append({
                "role": "assistant",
                "content": final_response
            })
            state["final_response"] = final_response

        # 保存试卷到数据库
        await self._save_exam_to_db(
            topic=topic,
            difficulty=difficulty,
            multiple_choice_count=mc_count,
            fill_blank_count=fb_count,
            essay_count=es_count,
            content=final_response,
            multiple_choice_content=multiple_choice or "",
            fill_blank_content=fill_blank or "",
            essay_content=essay or "",
            file_path=saved_file_path,
            file_name=Path(saved_file_path).name if saved_file_path else None,
            additional_requirements=additional_req,
        )
        
        logger.info("✅ [AggregatorAgent] 执行完成\n")
        return state
    
    async def _save_exam_to_db(
        self,
        topic: str,
        difficulty: str,
        multiple_choice_count: int,
        fill_blank_count: int,
        essay_count: int,
        content: str,
        multiple_choice_content: str = "",
        fill_blank_content: str = "",
        essay_content: str = "",
        file_path: str = None,
        file_name: str = None,
        additional_requirements: str = None,
    ):
        """将生成的试卷保存到数据库"""
        try:
            session_factory = get_session_factory()
            async with session_factory() as db:
                await self.exam_service.create_exam_from_generation(
                    db=db,
                    topic=topic,
                    difficulty=difficulty,
                    multiple_choice_count=multiple_choice_count,
                    fill_blank_count=fill_blank_count,
                    essay_count=essay_count,
                    content=content,
                    multiple_choice_content=multiple_choice_content,
                    fill_blank_content=fill_blank_content,
                    essay_content=essay_content,
                    file_path=file_path,
                    file_name=file_name,
                    additional_requirements=additional_requirements,
                )
                await db.commit()
                logger.info("✅ 试卷已保存到数据库")
        except Exception as e:
            logger.error(f"❌ 保存试卷到数据库失败: {str(e)}")

    def should_continue(self, state: Dict[str, Any]) -> bool:
        """汇总完成后结束"""
        return False

