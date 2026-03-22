.PHONY: install run test clean

# 安装依赖
install:
	pip install -r requirements.txt

# 运行应用
run:
	python -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 运行测试
test:
	pytest tests/ -v

# 清理缓存
clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type d -name "*.egg-info" -exec rm -rf {} +
	find . -type d -name ".pytest_cache" -exec rm -rf {} +
	rm -rf build/ dist/

# 格式化代码
format:
	black app/ tests/
	isort app/ tests/

# 检查代码质量
lint:
	flake8 app/ tests/
	mypy app/

# 创建虚拟环境
venv:
	python -m venv venv
	@echo "激活虚拟环境: source venv/bin/activate"

