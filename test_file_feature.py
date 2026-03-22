"""测试文件保存功能"""
import asyncio
import httpx
import json


async def test_file_save_feature():
    """测试试卷保存功能"""
    base_url = "http://localhost:8000/api/v1"
    
    print("=" * 60)
    print("测试试卷文件保存功能")
    print("=" * 60)
    
    async with httpx.AsyncClient(timeout=120.0) as client:
        # 1. 生成试卷（自动保存）
        print("\n1️⃣  生成试卷并自动保存...")
        response = await client.post(
            f"{base_url}/generate-exam",
            json={
                "topic": "Python基础",
                "multiple_choice_count": 2,
                "fill_blank_count": 1,
                "essay_count": 1,
                "difficulty": "简单",
                "save_to_file": True
            }
        )
        
        if response.status_code == 200:
            result = response.json()
            print(f"✅ 试卷生成成功")
            print(f"📝 内容预览: {result['response'][:200]}...")
            if result.get('saved_file_path'):
                print(f"💾 文件已保存: {result['saved_file_path']}")
            print(f"📊 元数据: {json.dumps(result['metadata'], indent=2, ensure_ascii=False)}")
        else:
            print(f"❌ 失败: {response.text}")
            return
        
        # 2. 获取所有保存的试卷列表
        print("\n2️⃣  获取已保存的试卷列表...")
        response = await client.get(f"{base_url}/exams/list")
        
        if response.status_code == 200:
            exams = response.json()
            print(f"✅ 找到 {len(exams)} 份试卷:")
            for exam in exams[:5]:  # 只显示前5个
                print(f"   - {exam}")
        else:
            print(f"❌ 失败: {response.text}")
        
        # 3. 读取最新的试卷
        if exams:
            print("\n3️⃣  读取最新的试卷内容...")
            import os
            latest_exam = os.path.basename(exams[0])
            response = await client.get(f"{base_url}/exams/read/{latest_exam}")
            
            if response.status_code == 200:
                exam_data = response.json()
                print(f"✅ 试卷内容:")
                print(f"   文件名: {exam_data['filename']}")
                print(f"   内容预览: {exam_data['content'][:300]}...")
            else:
                print(f"❌ 失败: {response.text}")
        
        # 4. 测试不保存文件的情况
        print("\n4️⃣  生成试卷但不保存文件...")
        response = await client.post(
            f"{base_url}/generate-exam",
            json={
                "topic": "数据结构",
                "multiple_choice_count": 1,
                "fill_blank_count": 1,
                "essay_count": 0,
                "difficulty": "中等",
                "save_to_file": False
            }
        )
        
        if response.status_code == 200:
            result = response.json()
            print(f"✅ 试卷生成成功")
            if result.get('saved_file_path'):
                print(f"⚠️  意外: 文件被保存了")
            else:
                print(f"✅ 正确: 文件未保存（符合预期）")
        else:
            print(f"❌ 失败: {response.text}")
    
    print("\n" + "=" * 60)
    print("测试完成！")
    print("=" * 60)


if __name__ == "__main__":
    print("\n⚠️  确保服务已启动: python -m uvicorn app.main:app --reload")
    print("⚠️  确保已配置 OPENAI_API_KEY\n")
    
    try:
        asyncio.run(test_file_save_feature())
    except httpx.ConnectError:
        print("\n❌ 错误：无法连接到服务器")
        print("请确保服务已启动：python -m uvicorn app.main:app --reload")
    except Exception as e:
        print(f"\n❌ 错误：{str(e)}")

