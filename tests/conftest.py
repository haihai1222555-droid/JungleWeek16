import json
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from board.db import Database  # noqa: E402
from board.llm import parse_json  # noqa: E402


class FakeLLM:
    """API 없이 흐름만 검증하는 대역. embed는 글자 2개 단위 해시 벡터라 겹치는 단어가 많을수록 가깝다."""

    def __init__(self):
        self.replies = []  # chat()이 순서대로 돌려줄 응답
        self.jsons = []  # chat_json()이 순서대로 돌려줄 객체
        self.embedded = []
        self.chat_calls = []

    def embed(self, texts):
        self.embedded.extend(texts)
        vectors = []
        for text in texts:
            vector = [0.0] * 256
            for i in range(len(text) - 1):
                vector[zlib.crc32(text[i : i + 2].lower().encode()) % 256] += 1
            vectors.append(vector)
        return vectors

    def chat(self, messages, tools=None, tool_choice=None, schema=None):
        self.chat_calls.append({"messages": list(messages), "tools": tools, "tool_choice": tool_choice, "schema": schema})
        return self.replies.pop(0)

    def chat_json(self, system, user, schema):
        value = self.jsons.pop(0)
        return parse_json(value) if isinstance(value, str) else value


def say(text):
    return {"content": text, "tool_calls": []}


def use(name, arguments, call_id="c1"):
    return {"content": "", "tool_calls": [{"id": call_id, "name": name, "arguments": json.dumps(arguments)}]}


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path / "test.db")
    first = database.create_post(
        "프로세스와 스레드 차이", "프로세스는 주소 공간을 따로 쓰고 스레드는 공유합니다.", "a", ["OS", "thread"], "2026-01-05T10:00:00"
    )
    database.add_comment(first, "b", "문맥 교환 비용도 다릅니다.")
    database.create_post("TCP handshake", "SYN, SYN-ACK, ACK 순서입니다.", "c", ["network"], "2026-02-01T10:00:00")
    return database
