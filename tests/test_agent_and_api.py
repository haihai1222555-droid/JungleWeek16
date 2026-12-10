from app import create_app
from board.agent import run_agent
from conftest import say, use


def test_repeated_call_is_blocked(db, llm):
    llm.jsons = [{"request_type": "board_qa"}]
    query = {"query": "프로세스와 스레드"}
    llm.replies = [use("semantic_search", query), use("semantic_search", query), say("끝")]
    result = run_agent(db, llm, "프로세스 글 찾아줘")
    assert [s["blocked"] for s in result["steps"]] == [False, True]
    assert result["used_tools"] == ["semantic_search"]
    assert len(db.recent_tool_logs()) == 1


def test_required_tool_is_forced_first(db, llm):
    llm.jsons = [{"request_type": "weekly_report"}]
    llm.replies = [use("topic_stats", {}), say("리포트")]
    run_agent(db, llm, "이번 주 주제 알려줘")
    assert llm.chat_calls[0]["tool_choice"] == {"type": "function", "function": {"name": "topic_stats"}}
    assert llm.chat_calls[1]["tool_choice"] == "auto"


def test_max_steps_forces_final_answer(db, llm):
    llm.jsons = [{"request_type": "board_qa"}]
    llm.replies = [use("search_posts", {"query": str(i)}) for i in range(3)] + [say("정리")]
    result = run_agent(db, llm, "찾아줘", max_steps=3)
    assert result["stop_reason"] == "max_steps"
    assert result["answer"] == "정리"
    assert llm.chat_calls[-1]["tools"] is None


def test_tool_failure_appears_in_answer_and_is_saved(db, llm):
    llm.jsons = [{"request_type": "summarize_comments"}]
    llm.replies = [use("summarize_thread", {"post_id": 99}), say("요약하지 못했습니다")]
    result = run_agent(db, llm, "99번 댓글 정리해줘")
    assert "[실패한 작업]" in result["answer"] and "99번이 없습니다" in result["answer"]
    assert db.recent_agent_runs()[0]["result"]["answer"] == result["answer"]


def test_summary_searches_before_summarizing_unknown_post(db, llm):
    llm.jsons = [{"request_type": "summarize_comments"}, {"summary": "요약", "key_points": [], "open_questions": []}]
    llm.replies = [use("search_posts", {"query": "스레드"}), use("summarize_thread", {"post_id": 1}), say("[#1] 정리")]
    result = run_agent(db, llm, "스레드 글의 댓글 흐름을 정리해줘")
    forced = [c["tool_choice"] for c in llm.chat_calls[:2]]
    assert [c["function"]["name"] for c in forced] == ["search_posts", "summarize_thread"]
    assert result["references"] == [{"id": 1, "title": "프로세스와 스레드 차이"}]


def test_draft_check_scenario(db, llm):
    draft = {"title": "프로세스와 스레드 차이 질문", "body": "프로세스와 스레드의 문맥 교환 비용이 헷갈립니다."}
    llm.jsons = [{"tags": ["OS"], "reason": "운영체제"}]
    llm.replies = [
        use("detect_duplicate", draft),
        use("get_post", {"post_id": 1}),
        use("suggest_tags", draft),
        say("1번 글에 댓글을 권합니다"),
        say(
            '{"duplicate_level":"high","duplicate_reason":"같은 주제","recommendation":"comment","target_post_id":1,'
            '"suggested_title":"문맥 교환 비용 질문","suggested_tags":["OS"],"related_post_ids":[1,777],"answer":"댓글을 권합니다"}'
        ),
    ]
    result = run_agent(db, llm, "올려도 될까요?", {"draft": draft})
    assert result["request_type"] == "duplicate_check"  # 분류 호출 없이 정해진다
    assert result["used_tools"] == ["detect_duplicate", "get_post", "suggest_tags"]
    assert result["suggestion"]["target_post_id"] == 1
    assert result["suggestion"]["related_posts"] == [{"id": 1, "title": "프로세스와 스레드 차이"}]


def test_api_board_flow_and_validation(db, llm):
    client = create_app(db=db, llm=llm).test_client()
    created = client.post("/api/posts", json={"title": "새 글", "body": "본문", "author": "me", "tags": "a, #b"})
    assert created.status_code == 201 and created.json["tags"] == ["a", "b"]
    post_id = created.json["id"]
    commented = client.post(f"/api/posts/{post_id}/comments", json={"author": "x", "body": "댓글"})
    assert commented.status_code == 201 and len(commented.json["comments"]) == 1
    assert client.get("/api/posts").json[0]["id"] == post_id
    assert client.get("/api/posts/999").status_code == 404
    assert client.post("/api/posts", json={"title": " ", "body": "b", "author": "a"}).status_code == 400
    assert client.post("/api/posts", data="x").status_code == 400
    assert client.post("/api/rag/ask", json={}).status_code == 400
    assert client.post("/api/agent/run", json={"request": "요약", "post_id": 999}).status_code == 404
    assert client.get("/").status_code == 200


def test_missing_api_key_is_reported(db, monkeypatch):
    from board import config
    from board.llm import BazeLLM

    monkeypatch.setattr(config, "BAZE_API_KEY", "")
    client = create_app(db=db, llm=BazeLLM()).test_client()
    response = client.post("/api/rag/ask", json={"question": "스레드"})
    assert response.status_code == 503 and "BAZE_API_KEY" in response.json["error"]
