#!/bin/bash

# EasyExam 服务启动脚本

echo "🚀 EasyExam 服务启动脚本"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# 检查是否在项目根目录
if [ ! -f "app/main.py" ]; then
    echo "❌ 错误：请在项目根目录运行此脚本"
    echo "   cd /Users/oujie/Documents/dev/easy_exam"
    exit 1
fi

# 检查虚拟环境
if [ -d ".venv" ]; then
    echo "✅ 发现虚拟环境，正在激活..."
    source .venv/bin/activate
elif [ -d "venv" ]; then
    echo "✅ 发现虚拟环境，正在激活..."
    source venv/bin/activate
else
    echo "⚠️  未找到虚拟环境"
fi

# 检查 .env 文件
if [ ! -f ".env" ]; then
    echo "⚠️  警告: 未找到 .env 文件"
    echo "   请从 env.example 复制并配置："
    echo "   cp env.example .env"
    echo ""
fi

# 检查依赖
if ! python -c "import fastapi" 2>/dev/null; then
    echo "❌ 错误: 依赖未安装"
    echo "   请先安装依赖："
    echo "   pip install -r requirements.txt"
    exit 1
fi

# 检查端口是否被占用
if lsof -i :8000 > /dev/null 2>&1; then
    echo "⚠️  端口 8000 已被占用"
    echo "   正在使用的进程："
    lsof -i :8000
    echo ""
    read -p "是否杀死该进程并继续？(y/n) " -n 1 -r
    echo ""
    if [[ $REPLY =~ ^[Yy]$ ]]; then
        PID=$(lsof -t -i :8000)
        kill -9 $PID
        echo "✅ 进程已终止"
    else
        echo "❌ 取消启动"
        exit 1
    fi
fi

echo ""
echo "🎯 启动服务..."
echo "   地址: http://localhost:8000"
echo "   文档: http://localhost:8000/docs"
echo ""
echo "📝 提示："
echo "   - 按 Ctrl+C 停止服务"
echo "   - 在新终端运行: python examples.py"
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# 启动服务
python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

