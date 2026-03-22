from __future__ import annotations

import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack
from typing import Any, Optional, Dict, List

import aiohttp
from loguru import logger

import websockets
from websockets.exceptions import WebSocketException

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import (
        CallToolRequest,
        CallToolResult,
        ListToolsRequest,
        ListToolsResult,
        InitializeRequest,
        InitializeResult,
    )

    MCP_AVAILABLE = True
except ImportError:
    MCP_AVAILABLE = False
    logger.warning("⚠️  mcp 包未安装，MCP 模式不可用。请运行: pip install 'mcp[cli]'")


def load_mcp_config(config_path: str | None = None) -> dict:
    """加载 MCP 配置文件（mcp.json），兼容所有类型的配置格式"""
    if config_path is None:
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        config_path = os.path.join(project_root, "mcp.json")

    if not os.path.exists(config_path):
        logger.warning(f"⚠️  MCP 配置文件不存在: {config_path}")
        return {"mcpServers": {}}

    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    servers = config.get("mcpServers", {})
    logger.info(f"📋 [MCP] 加载配置文件: {config_path}，发现 {len(servers)} 个 Server")
    for name in servers:
        server_info = servers[name]
        logger.info(f"   📦 {name}: {server_info}")

    return config


class MCPClient:
    """增强版 MCP Client 封装类 - 支持所有连接类型"""
    
    # 支持的连接类型
    SUPPORTED_TYPES = ["local", "remote", "ws", "wss", "http", "https", "sse"]
    
    def __init__(
        self,
        command: str = "",
        args: list[str] = None,
        env: dict | None = None,
        name: str = "",
        url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout: int = 30,
        type: str = "",
    ):
        """
        初始化 MCP Client（增强版）
        
        Args:
            command: 启动 Server 的命令（如 "python"、"npx"、"node"）
            args: 命令参数列表
            env: 额外环境变量
            name: Server 名称
            url: 远程 Server 的 URL
            api_key: 远程 Server 认证密钥
            timeout: 连接/请求超时时间
            type: 服务类型（自动推断或显式指定）
        """
        # 初始化默认值
        self.args = args or []
        self.env = env
        self.name = name
        self.url = url
        self.api_key = api_key
        self.timeout = timeout
        
        # 处理 command（兼容 python 自动替换）
        if command in ("python", "python3"):
            self.command = sys.executable
        else:
            self.command = command or ""
        
        # 自动推断类型（优先级：显式指定 > URL 协议 > command 存在）
        self.type = self._infer_type(type)
        
        # 连接状态
        self._session: Optional[ClientSession] = None
        self._connected = False
        self._exit_stack = AsyncExitStack()
        
        # 远程连接相关属性
        self._http_client: Optional[aiohttp.ClientSession] = None
        self._http_session_id: Optional[str] = None
        self._websocket = None
        self._sse_response = None
        self._protocol_version = "0.1.0"

    def _infer_type(self, specified_type: str) -> str:
        """自动推断连接类型"""
        # 1. 显式指定类型
        if specified_type and specified_type in self.SUPPORTED_TYPES:
            return specified_type
        
        # 2. 通过 URL 协议推断
        if self.url:
            url_lower = self.url.lower()
            if url_lower.startswith(("ws://", "wss://")):
                return "remote"  # 统一归为 remote，内部再区分 ws/http
            elif url_lower.startswith(("http://", "https://")):
                if "sse" in url_lower or specified_type == "sse":
                    return "sse"
                return "remote"
        
        # 3. 有 command 则为 local
        if self.command:
            return "local"
        
        # 4. 默认 remote（兜底）
        return "remote"

    @classmethod
    def from_config(cls, config: dict) -> list["MCPClient"]:
        """从配置批量创建 Client - 支持所有配置格式"""
        clients: list["MCPClient"] = []
        servers = config.get("mcpServers", {})

        for server_name, server_config in servers.items():
            # 提取所有配置项（兼容各种写法）
            kwargs = {
                "name": server_name,
                "command": server_config.get("command", ""),
                "args": server_config.get("args", []),
                "env": server_config.get("env"),
                "url": server_config.get("url"),
                "api_key": server_config.get("apiKey") or server_config.get("api_key"),
                "timeout": server_config.get("timeout", 30),
                "type": server_config.get("type", ""),
            }

            # 创建 Client 实例（自动推断类型）
            client = cls(** kwargs)
            
            # 日志输出类型信息
            logger.info(
                f"[MCP] 创建 Client: {server_name} "
                f"(类型: {client.type}, "
                f"地址: {client.url or f'{client.command} {client.args}'})"
            )
            
            clients.append(client)

        return clients

    @property
    def connected(self) -> bool:
        return self._connected

    async def connect(self) -> None:
        """统一连接入口 - 支持所有类型"""
        if self._connected:
            logger.debug(f"[MCP] {self.name} 已连接，跳过")
            return

        if not MCP_AVAILABLE:
            raise RuntimeError("mcp 包未安装，请运行: pip install 'mcp[cli]'")

        display_name = self.name or "unknown"
        
        # 根据类型选择连接方式
        if self.type == "local":
            await self._connect_local()
        elif self.type == "sse":
            await self._connect_sse()
        elif self.type == "remote":
            if self.url and self.url.lower().startswith(("ws://", "wss://")):
                await self._connect_remote_ws()
            else:
                await self._connect_remote_http()
        else:
            raise ValueError(f"不支持的连接类型: {self.type}")

    async def close(self) -> None:
        """关闭所有类型的连接"""
        if not self._connected:
            return

        display_name = self.name or "unknown"

        # 关闭 MCP 会话
        if self._session:
            try:
                await self._session.close()
            except:
                pass
            self._session = None

        # 关闭 WebSocket
        if hasattr(self, "_websocket") and self._websocket:
            try:
                await self._websocket.close()
            except:
                pass
            self._websocket = None

        # 关闭 HTTP 客户端
        if self._http_client:
            try:
                await self._http_client.close()
            except:
                pass
            self._http_client = None

        # 关闭 SSE 响应
        if self._sse_response:
            try:
                self._sse_response.close()
            except:
                pass
            self._sse_response = None

        # 关闭 exit stack
        try:
            await self._exit_stack.aclose()
        except:
            pass

        self._connected = False
        logger.info(f"✅ [MCP] 连接已关闭: {display_name}")

    def _ensure_connected(self) -> None:
        if not self._connected:
            raise RuntimeError("MCPClient 尚未连接。请先调用 await client.connect()")

    async def _connect_local(self) -> None:
        """连接本地 Server（python/npx/node 等）"""
        display_name = self.name or self.args[0] if self.args else "unknown"
        logger.info(f"🔌 [MCP] 连接本地 Server: {display_name}")

        # 处理相对路径
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        resolved_args = []
        for arg in self.args:
            if not arg.startswith("-") and ("/" in arg or "\\" in arg):
                resolved_args.append(os.path.join(project_root, arg))
            else:
                resolved_args.append(arg)

        # 创建 Server 参数
        server_params = StdioServerParameters(
            command=self.command,
            args=resolved_args,
            env=self.env,
        )

        # 启动子进程并建立连接
        streams = await self._exit_stack.enter_async_context(
            stdio_client(server_params)
        )
        self._session = await self._exit_stack.enter_async_context(
            ClientSession(*streams)
        )
        await self._session.initialize()

        self._connected = True
        logger.info(f"✅ [MCP] 本地 Server 连接成功: {display_name}")

    async def _connect_remote_ws(self) -> None:
        """连接 WebSocket 远程 Server"""
        display_name = self.name or "unknown"
        logger.info(f"🔌 [MCP] 连接 WebSocket Server: {display_name} ({self.url})")

        try:
            # 构建请求头
            headers = {}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            # 建立 WebSocket 连接
            websocket = await asyncio.wait_for(
                websockets.connect(
                    self.url,
                    additional_headers=headers,
                    ping_interval=10,
                    ping_timeout=5,
                ),
                timeout=self.timeout,
            )
            self._websocket = await self._exit_stack.enter_async_context(websocket)

            # 封装 WebSocket 为 MCP 流
            class WebSocketStream:
                def __init__(self, ws):
                    self.ws = ws

                async def read(self) -> bytes:
                    return (await self.ws.recv()).encode("utf-8")

                async def write(self, data: bytes) -> None:
                    await self.ws.send(data.decode("utf-8"))

            # 创建 MCP 会话
            stream = WebSocketStream(self._websocket)
            self._session = await self._exit_stack.enter_async_context(
                ClientSession(stream, stream)
            )
            await self._session.initialize()

            self._connected = True
            logger.info(f"✅ [MCP] WebSocket 连接成功: {display_name}")

        except Exception as e:
            await self.close()
            raise RuntimeError(f"WebSocket 连接失败: {str(e)}") from e

    async def _connect_remote_http(self) -> None:
        """连接 HTTP/HTTPS 远程 Server"""
        display_name = self.name or "unknown"
        logger.info(f"🔌 [MCP] 连接 HTTP Server: {display_name} ({self.url})")

        try:
            # 创建 HTTP 客户端
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._http_client = aiohttp.ClientSession(timeout=timeout)
            await self._exit_stack.enter_async_context(self._http_client)

            # 生成 Session ID
            self._http_session_id = f"mcp-{id(self)}-{int(asyncio.get_event_loop().time() * 1000)}"

            # 构建请求头
            headers = {
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
                "mcp-session-id": self._http_session_id,
            }
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            # 初始化请求
            init_request = {
                "jsonrpc": "2.0",
                "method": "initialize",
                "params": {
                    "protocolVersion": self._protocol_version,
                    "capabilities": {"tools": {"list": True, "call": True}},
                    "clientInfo": {"name": "MCP-Client", "version": "0.1.0"},
                    "sessionId": self._http_session_id,
                },
                "id": self._http_session_id,
            }

            async with self._http_client.post(
                self.url, json=init_request, headers=headers
            ) as response:
                if not response.ok:
                    response_text = await response.text()
                    raise ConnectionError(f"HTTP {response.status}: {response_text}")

            self._connected = True
            logger.info(f"✅ [MCP] HTTP 连接成功: {display_name}")

        except Exception as e:
            await self.close()
            raise RuntimeError(f"HTTP 连接失败: {str(e)}") from e

    async def _connect_sse(self) -> None:
        """连接 SSE (Server-Sent Events) Server"""
        display_name = self.name or "unknown"
        logger.info(f"🔌 [MCP] 连接 SSE Server: {display_name} ({self.url})")

        try:
            # 创建 HTTP 客户端
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            self._http_client = aiohttp.ClientSession(timeout=timeout)
            await self._exit_stack.enter_async_context(self._http_client)

            # 构建请求头
            headers = {
                "Accept": "text/event-stream",
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            }
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            # 建立 SSE 连接
            self._sse_response = await self._http_client.get(
                self.url, headers=headers
            )

            if not self._sse_response.ok:
                response_text = await self._sse_response.text()
                raise ConnectionError(f"SSE 连接失败: HTTP {self._sse_response.status} - {response_text}")

            self._connected = True
            logger.info(f"✅ [MCP] SSE 连接成功: {display_name}")

        except Exception as e:
            await self.close()
            raise RuntimeError(f"SSE 连接失败: {str(e)}") from e

    async def list_tools(self) -> List[Dict[str, Any]]:
        """统一的工具列表获取方法 - 适配所有连接类型"""
        self._ensure_connected()

        # Local/WS 使用 MCP Session
        if self._session:
            response = await self._session.list_tools()
            return [
                {
                    "name": tool.name,
                    "description": tool.description or "",
                    "inputSchema": tool.inputSchema,
                }
                for tool in response.tools
            ]

        # HTTP/SSE 使用 HTTP 请求
        if not (self._http_client and self._http_session_id):
            raise RuntimeError("HTTP 客户端未初始化")

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "mcp-session-id": self._http_session_id,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        list_request = {
            "jsonrpc": "2.0",
            "method": "tools/list",
            "params": {"protocolVersion": self._protocol_version},
            "sessionId": self._http_session_id,
            "id": f"list-{self._http_session_id}",
        }

        try:
            async with self._http_client.post(
                self.url, json=list_request, headers=headers
            ) as response:
                if not response.ok:
                    raise RuntimeError(f"HTTP {response.status}: {await response.text()}")
                
                response_data = await response.json()
                if "error" in response_data:
                    raise RuntimeError(f"JSON-RPC 错误: {response_data['error']}")

            tools_data = response_data.get("result", {}).get("tools", [])
            return [
                {
                    "name": tool.get("name", ""),
                    "description": tool.get("description", ""),
                    "inputSchema": tool.get("input_schema", tool.get("inputSchema", {})),
                }
                for tool in tools_data
            ]

        except Exception as e:
            raise RuntimeError(f"获取工具列表失败: {str(e)}") from e

    async def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> str:
        """统一的工具调用方法 - 适配所有连接类型"""
        self._ensure_connected()

        # Local/WS 使用 MCP Session
        if self._session:
            result = await self._session.call_tool(tool_name, arguments)
            return result.content or result.result or ""

        # HTTP/SSE 使用 HTTP 请求
        if not (self._http_client and self._http_session_id):
            raise RuntimeError("HTTP 客户端未初始化")

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "mcp-session-id": self._http_session_id,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        call_request = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "protocolVersion": self._protocol_version,
                "toolName": tool_name,
                "arguments": arguments,
            },
            "sessionId": self._http_session_id,
            "id": f"call-{self._http_session_id}-{int(asyncio.get_event_loop().time() * 1000)}",
        }

        try:
            async with self._http_client.post(
                self.url, json=call_request, headers=headers
            ) as response:
                if not response.ok:
                    raise RuntimeError(f"HTTP {response.status}: {await response.text()}")
                
                response_data = await response.json()
                if "error" in response_data:
                    raise RuntimeError(f"JSON-RPC 错误: {response_data['error']}")

            result = response_data.get("result", {})
            return result.get("content", result.get("result", ""))

        except Exception as e:
            raise RuntimeError(f"调用工具 {tool_name} 失败: {str(e)}") from e


# ====================== 使用示例 ======================
async def main():
    """使用示例 - 加载配置并连接所有 Server"""
    # 加载配置
    config = load_mcp_config()
    
    # 从配置创建所有 Client
    clients = MCPClient.from_config(config)
    
    # 连接所有 Client
    for client in clients:
        try:
            await client.connect()
            logger.info(f"🔗 {client.name} 连接成功")
            
            # 列出工具
            tools = await client.list_tools()
            logger.info(f"🔧 {client.name} 可用工具: {[t['name'] for t in tools]}")
            
        except Exception as e:
            logger.error(f"❌ {client.name} 连接失败: {e}")
        finally:
            await client.close()

if __name__ == "__main__":
    asyncio.run(main())