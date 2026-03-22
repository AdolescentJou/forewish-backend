"""API 调试脚本 - 帮助诊断问题"""
import httpx
import asyncio
import json


BASE_URL = "http://localhost:8000/api/v1"


async def debug_chat_api():
    """调试聊天API"""
    print("\n" + "="*60)
    print("🔍 调试 /chat 接口")
    print("="*60)
    
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            print("\n📤 发送请求...")
            print(f"URL: {BASE_URL}/chat")
            print(f"请求体: {json.dumps({'message': '你好', 'history': []}, ensure_ascii=False, indent=2)}")
            
            response = await client.post(
                f"{BASE_URL}/chat",
                json={"message": "你好", "history": []}
            )
            
            print(f"\n📥 响应状态码: {response.status_code}")
            print(f"响应头: {dict(response.headers)}")
            
            if response.status_code == 200:
                print("\n✅ 请求成功")
                result = response.json()
                print(f"\n响应数据结构:")
                print(f"  - 键: {list(result.keys())}")
                print(f"\n完整响应:")
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"\n❌ 请求失败")
                print(f"响应内容: {response.text}")
                
                # 尝试解析JSON错误
                try:
                    error_detail = response.json()
                    print(f"\n错误详情:")
                    print(json.dumps(error_detail, ensure_ascii=False, indent=2))
                except:
                    pass
                    
    except httpx.ConnectError:
        print("\n❌ 无法连接到服务器")
        print("请确保服务已启动: python -m uvicorn app.main:app --reload")
    except Exception as e:
        print(f"\n❌ 发生错误: {type(e).__name__}")
        print(f"详细信息: {str(e)}")
        import traceback
        print("\n完整错误堆栈:")
        traceback.print_exc()


async def debug_health_api():
    """调试健康检查API"""
    print("\n" + "="*60)
    print("🔍 调试 /health 接口")
    print("="*60)
    
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            print("\n📤 发送请求...")
            print(f"URL: {BASE_URL}/health")
            
            response = await client.get(f"{BASE_URL}/health")
            
            print(f"\n📥 响应状态码: {response.status_code}")
            
            if response.status_code == 200:
                print("✅ 健康检查成功")
                result = response.json()
                print(f"\n系统状态:")
                print(json.dumps(result, ensure_ascii=False, indent=2))
            else:
                print(f"❌ 健康检查失败")
                print(f"响应: {response.text}")
                
    except Exception as e:
        print(f"\n❌ 错误: {str(e)}")


async def check_service():
    """检查服务是否运行"""
    print("\n" + "="*60)
    print("🔍 检查服务状态")
    print("="*60)
    
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            response = await client.get("http://localhost:8000/")
            print(f"\n✅ 服务正在运行")
            print(f"响应: {response.json()}")
            return True
    except httpx.ConnectError:
        print("\n❌ 服务未运行")
        print("\n请在另一个终端启动服务:")
        print("  cd /Users/oujie/Documents/dev/easy_exam")
        print("  python -m uvicorn app.main:app --reload")
        return False
    except Exception as e:
        print(f"\n⚠️  检查时出错: {str(e)}")
        return False


async def test_full_workflow():
    """测试完整工作流"""
    print("\n" + "="*60)
    print("🧪 测试完整工作流")
    print("="*60)
    
    # 1. 健康检查
    print("\n1️⃣  健康检查...")
    await debug_health_api()
    
    # 2. 简单对话
    print("\n2️⃣  简单对话测试...")
    await debug_chat_api()


async def main():
    """主函数"""
    print("\n" + "🐛 EasyExam API 调试工具".center(60, "="))
    
    # 先检查服务
    if not await check_service():
        return
    
    # 运行测试
    await test_full_workflow()
    
    print("\n" + "="*60)
    print("✅ 调试完成")
    print("="*60)


if __name__ == "__main__":
    asyncio.run(main())

