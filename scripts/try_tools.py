"""MCP 클라이언트로 mcp_server.py를 stdio로 띄워 tool 요청과 응답을 확인한다.

    python scripts/try_tools.py

BAZE_API_KEY가 없으면 LLM이 필요 없는 tool만 호출한다.
"""
import json
import os
import sys
from pathlib import Path

import anyio
from mcp import Client, StdioServerParameters

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from board import config  # noqa: E402

CALLS = [
    ("search_posts", {"query": "스레드", "limit": 3}),
    ("get_post", {"post_id": 1}),
    ("get_post", {"post_id": -1}),  # 입력 검증 오류
    ("get_post", {"post_id": 99999}),  # not_found 오류
]
LLM_CALLS = [
    ("suggest_tags", {"title": "스레드 동기화 질문", "body": "mutex를 어디에 걸어야 하는지 모르겠습니다."}),
    ("detect_duplicate", {"title": "프로세스와 스레드", "body": "문맥 교환 비용이 헷갈립니다."}),
    ("summarize_thread", {"post_id": 1}),
]


async def main():
    # MCP 클라이언트는 기본적으로 환경 변수를 일부만 넘기므로 명시해서 전달한다.
    server = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "mcp_server.py")], cwd=str(ROOT), env=dict(os.environ)
    )
    async with Client(server) as client:
        tools = await client.list_tools()
        print("tools:", ", ".join(t.name for t in tools.tools))
        for name, arguments in CALLS + (LLM_CALLS if config.BAZE_API_KEY else []):
            result = await client.call_tool(name, arguments)
            print(f"\n>>> {name} {json.dumps(arguments, ensure_ascii=False)}")
            print(f"<<< is_error={result.is_error} {result.content[0].text[:600]}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    anyio.run(main)
