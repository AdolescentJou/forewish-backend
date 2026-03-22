"""API 使用示例"""

import httpx
import asyncio
import json


BASE_URL = "http://localhost:8000/api/v1"


async def example_1_simple_chat():
    """示例1：简单对话"""
    print("\n" + "=" * 50)
    print("示例1：简单对话")
    print("=" * 50)

    async with httpx.AsyncClient() as client:
        response = await client.post(
            f"{BASE_URL}/chat", json={"message": "你好，你能做什么？", "history": []}
        )
        
        # 检查响应状态
        if response.status_code != 200:
            print(f"❌ 请求失败 (状态码: {response.status_code})")
            print(f"错误详情: {response.text}")
            return

        result = response.json()
        print(f"用户：你好，你能做什么？")
        print(f"助手：{result['response']}")


async def example_2_generate_exam_natural():
    """示例2：自然语言生成试卷"""
    print("\n" + "=" * 50)
    print("示例2：自然语言生成试卷")
    print("=" * 50)

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{BASE_URL}/chat",
            json={
                "message": "请帮我生成5道Python基础的单选题，3道填空题，2道解答题，难度中等",
                "history": [],
            },
        )
        
        # 检查响应状态
        if response.status_code != 200:
            print(f"❌ 请求失败 (状态码: {response.status_code})")
            print(f"错误详情: {response.text}")
            return

        result = response.json()
        print(f"用户：请帮我生成5道Python基础的单选题，3道填空题，2道解答题，难度中等")
        print(f"\n助手回复（前500字）：\n{result['response'][:500]}...")
        print(
            f"\n元数据：{json.dumps(result['metadata'], indent=2, ensure_ascii=False)}"
        )


async def example_3_generate_exam_structured():
    """示例3：结构化API生成试卷"""
    print("\n" + "=" * 50)
    print("示例3：结构化API生成试卷")
    print("=" * 50)

    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            f"{BASE_URL}/generate-exam",
            json={
                "topic": "数据结构与算法",
                "multiple_choice_count": 3,
                "fill_blank_count": 2,
                "essay_count": 1,
                "difficulty": "困难",
                "additional_requirements": "重点考查树和图的遍历算法",
            },
        )

        result = response.json()
        print(f"生成主题：数据结构与算法")
        print(f"题目数量：3道单选题，2道填空题，1道解答题")
        print(f"\n试卷内容（前500字）：\n{result['response'][:500]}...")
        print(
            f"\n元数据：{json.dumps(result['metadata'], indent=2, ensure_ascii=False)}"
        )


async def example_4_conversation_with_history():
    """示例4：带历史记录的对话"""
    print("\n" + "=" * 50)
    print("示例4：带历史记录的多轮对话")
    print("=" * 50)

    history = []

    async with httpx.AsyncClient(timeout=60.0) as client:
        # 第一轮对话
        print("\n第1轮：")
        response1 = await client.post(
            f"{BASE_URL}/chat", json={"message": "我想学Python", "history": history}
        )
        result1 = response1.json()
        print(f"用户：我想学Python")
        print(f"助手：{result1['response']}")

        # 更新历史
        history.append({"role": "user", "content": "我想学Python"})
        history.append({"role": "assistant", "content": result1["response"]})

        # 第二轮对话
        print("\n第2轮：")
        response2 = await client.post(
            f"{BASE_URL}/chat",
            json={"message": "给我出几道题测试一下", "history": history},
        )
        result2 = response2.json()
        print(f"用户：给我出几道题测试一下")
        print(f"助手：{result2['response'][:300]}...")


async def example_5_health_check():
    """示例5：健康检查"""
    print("\n" + "=" * 50)
    print("示例5：健康检查")
    print("=" * 50)

    async with httpx.AsyncClient() as client:
        response = await client.get(f"{BASE_URL}/health")
        
        # 检查响应状态
        if response.status_code != 200:
            print(f"❌ 请求失败 (状态码: {response.status_code})")
            print(f"错误详情: {response.text}")
            return
            
        result = response.json()
        print(f"系统状态：{json.dumps(result, indent=2, ensure_ascii=False)}")


async def check_service():
    """检查服务是否运行"""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(f"{BASE_URL}/health")
            return response.status_code == 200
    except Exception:
        return False


async def main():
    """运行所有示例"""
    print("\n" + "🚀 EasyExam API 使用示例".center(50, "="))
    print("\n⚠️  确保服务已启动：python -m uvicorn app.main:app --reload")
    print("⚠️  确保已配置 OPENAI_API_KEY\n")

    # 先检查服务是否运行
    print("🔍 检查服务状态...")
    if not await check_service():
        print("\n" + "=" * 60)
        print("❌ 错误：无法连接到服务器")
        print("=" * 60)
        print("\n服务未启动！请按以下步骤操作：\n")
        print("1️⃣  在新终端中启动服务：")
        print("   cd /Users/oujie/Documents/dev/easy_exam")
        print("   python -m uvicorn app.main:app --reload\n")
        print("2️⃣  等待服务启动成功（看到 'Application startup complete'）\n")
        print("3️⃣  重新运行此示例：")
        print("   python examples.py\n")
        print("=" * 60)
        return

    print("✅ 服务正常运行\n")

    try:
        # 运行各种示例
        await example_5_health_check()
        await example_1_simple_chat()

        # 生成试卷的示例（需要更长时间）
        print("\n⏳ 以下示例需要调用LLM，可能需要较长时间...")

        # 你可以选择运行哪些示例
        # await example_2_generate_exam_natural()
        # await example_3_generate_exam_structured()
        # await example_4_conversation_with_history()

        print("\n" + "=" * 50)
        print("✅ 所有示例运行完成！")
        print("=" * 50)

    except httpx.ConnectError as e:
        print("\n" + "=" * 60)
        print("❌ 错误：连接失败")
        print("=" * 60)
        print(f"详细信息：{str(e)}")
        print("\n请确保服务已启动：")
        print("python -m uvicorn app.main:app --reload")
        print("=" * 60)
    except Exception as e:
        print("\n" + "=" * 60)
        print(f"❌ 错误：{type(e).__name__}")
        print("=" * 60)
        print(f"详细信息：{str(e)}")
        print("=" * 60)


if __name__ == "__main__":
    asyncio.run(main())
