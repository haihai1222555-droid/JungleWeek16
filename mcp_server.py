"""게시판 tool을 MCP(stdio)로 노출한다.

    python mcp_server.py

stdout은 MCP 프로토콜이 쓰므로 로그는 stderr로 보낸다.
"""
import json
import logging
import sys

import anyio
from mcp import types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from board import config
from board.db import Database
from board.llm import BazeLLM
from board.tools import TOOLS, call_tool


def build_server(db, llm):
    async def list_tools(ctx, params):
        return types.ListToolsResult(
            tools=[
                types.Tool(name=name, description=spec["description"], input_schema=spec["input_schema"])
                for name, spec in TOOLS.items()
            ]
        )

    async def run_tool(ctx, params):
        # tool은 동기 코드(SQLite, LLM 호출)라 별도 스레드에서 실행한다.
        response = await anyio.to_thread.run_sync(
            call_tool, db, llm, params.name, params.arguments or {}, "mcp"
        )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(response, ensure_ascii=False))],
            is_error=not response["ok"],
        )

    return Server("board", on_list_tools=list_tools, on_call_tool=run_tool)


async def main():
    server = build_server(Database(config.DB_PATH), BazeLLM())
    async with stdio_server() as (read, write):
        await server.run(read, write, server.create_initialization_options())


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(asctime)s %(name)s %(message)s")
    anyio.run(main)
