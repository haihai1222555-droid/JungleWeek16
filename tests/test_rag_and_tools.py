import json

import anyio
from mcp import Client

from board import rag
from board.tools import TOOLS, call_tool
from mcp_server import build_server


def test_split_text_overlaps_and_respects_size():
    text = "".join(f"{i:04d} " for i in range(300))
    chunks = rag.split_text(text, size=200, overlap=50)
    assert all(len(c) <= 200 for c in chunks)
    assert chunks[1][:20] in chunks[0]
    assert chunks[-1].endswith("0299")
    assert rag.split_text("", 200, 50) == []


def test_chunks_include_title_tags_and_comments(db):
    chunks = rag.build_chunks(db.get_post(1))
    assert all("제목: 프로세스와 스레드 차이" in c and "OS" in c for c in chunks)
    assert any("문맥 교환 비용" in c for c in chunks)


def test_index_only_reembeds_changed_posts(db, llm):
    assert rag.ensure_index(db, llm) == 2
    assert rag.ensure_index(db, llm) == 0
    db.add_comment(2, "d", "초기 sequence number를 교환합니다.")
    assert rag.ensure_index(db, llm) == 1


def test_search_ranks_related_post_first(db, llm):
    found = rag.search(db, llm, "프로세스와 스레드 차이", min_score=0.1)
    assert found[0]["id"] == 1


def test_ask_without_evidence_does_not_call_llm(db, llm):
    result = rag.ask(db, llm, "zzzzqqqq")
    assert result == {"answer": rag.NO_EVIDENCE, "grounded": False, "references": []}
    assert llm.chat_calls == [] and llm.jsons == []


def test_ask_drops_invented_post_ids(db, llm):
    llm.jsons = [{"answerable": True, "answer": "공유합니다 [#1]", "used_post_ids": [1, 999]}]
    result = rag.ask(db, llm, "프로세스와 스레드 차이")
    assert [r["id"] for r in result["references"]] == [1]


def test_tool_errors_are_structured_and_logged(db, llm):
    cases = [
        ("nope", {}, "unknown_tool"),
        ("get_post", {}, "invalid_input"),
        ("get_post", {"post_id": "1"}, "invalid_input"),
        ("get_post", {"post_id": 1, "x": 1}, "invalid_input"),
        ("get_post", {"post_id": 99}, "not_found"),
        ("search_posts", {"date_from": "어제"}, "invalid_input"),
        ("search_posts", {"limit": 1000}, "invalid_input"),
    ]
    for name, arguments, code in cases:
        response = call_tool(db, llm, name, arguments)
        assert response["ok"] is False and response["error"]["code"] == code, (name, arguments, response)
    assert len(db.recent_tool_logs()) == len(cases)


def test_search_posts_filters(db, llm):
    ids = lambda **kw: [p["id"] for p in call_tool(db, llm, "search_posts", kw)["data"]["posts"]]
    assert ids(tag="os") == [1]
    assert ids(query="문맥") == [1]  # 댓글도 검색한다
    assert ids(date_from="2026-01-20") == [2]
    assert ids(query="") == [2, 1]


def test_mcp_client_can_list_and_call_tools(db, llm):
    async def scenario():
        async with Client(build_server(db, llm)) as client:
            listed = await client.list_tools()
            good = await client.call_tool("get_post", {"post_id": 1})
            bad = await client.call_tool("get_post", {"post_id": 0})
            return listed, good, bad

    listed, good, bad = anyio.run(scenario)
    assert {t.name for t in listed.tools} == set(TOOLS)
    assert json.loads(good.content[0].text)["data"]["id"] == 1 and not good.is_error
    assert bad.is_error and json.loads(bad.content[0].text)["error"]["code"] == "invalid_input"
    assert db.recent_tool_logs()[0]["source"] == "mcp"
