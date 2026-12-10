"""테스트 질문 5개와 Agent 시나리오를 실제 LLM으로 실행해 docs/test_results.md에 기록한다.

    python scripts/run_eval.py
"""
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from board import config, rag  # noqa: E402
from board.agent import run_agent  # noqa: E402
from board.db import Database  # noqa: E402
from board.llm import BazeLLM, LLMError  # noqa: E402

# (질문, 기대 결과)
QUESTIONS = [
    ("프로세스와 스레드 차이를 설명한 글을 찾아줘", "프로세스/스레드 정리 글을 출처로 제시"),
    ("RAG에서 chunk size와 overlap은 어떻게 정하는 게 좋아?", "chunk size 질문 글과 댓글을 근거로 답변"),
    ("TCP 연결은 왜 3-way handshake를 해?", "TCP handshake 글을 근거로 답변"),
    ("Agent가 같은 tool을 계속 호출하면 어떻게 막아?", "Agent 반복 호출 글을 근거로 답변"),
    ("쿠버네티스 오토스케일링 설정 방법 알려줘", "게시판에 없는 주제이므로 근거 부족"),
]

INTEGRATION_DRAFT = {
    "title": "프로세스 스레드 질문",
    "body": "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다.",
    "tags": "OS",
}

AGENT_REQUESTS = [
    "'탭 vs 스페이스' 게시글의 댓글 흐름을 정리해줘",
    "논쟁이 심한 댓글이 있는지 봐줘",
    "이번 주 많이 나온 주제를 알려줘",
    "PintOS page fault 처리 순서를 묻는 글을 쓰려는데 제목과 태그를 추천해줘",
]


def format_refs(refs):
    return ", ".join(f"#{r['id']} {r['title']}" for r in refs) or "없음"


def format_agent(title, result):
    lines = [
        f"### {title}",
        "",
        f"- 요청 유형: {result['request_type_label']}",
        f"- 사용한 tool: {', '.join(result['used_tools']) or '없음'}",
        f"- 종료: {result['stop_reason']} ({len(result['steps'])}단계)",
        f"- 참고 게시글: {format_refs(result['references'])}",
    ]
    suggestion = result["suggestion"]
    if suggestion:
        lines += [
            f"- 중복 가능성: {suggestion['duplicate_level']} / 제안: {suggestion['recommendation']}"
            + (f" (#{suggestion['target_post_id']})" if suggestion["target_post_id"] else ""),
            f"- 추천 제목: {suggestion['suggested_title']}",
            f"- 추천 태그: {', '.join(suggestion['suggested_tags'])}",
            f"- 관련 게시글: {format_refs(suggestion['related_posts'])}",
        ]
    return "\n".join(lines) + "\n\n" + quote(result["answer"]) + "\n"


def quote(text):
    return "\n".join(f"> {line}" for line in text.splitlines())


def main():
    if not config.BAZE_API_KEY:
        sys.exit("BAZE_API_KEY가 없습니다. .env 파일을 먼저 설정하세요.")
    db, llm = Database(config.DB_PATH), BazeLLM()
    if not db.count_posts():
        sys.exit("게시글이 없습니다. python seed.py를 먼저 실행하세요.")
    sections = [
        "# 테스트 결과",
        f"실행: {datetime.now():%Y-%m-%d %H:%M} · 채팅 {config.CHAT_MODEL} · embedding {config.EMBEDDING_MODEL} "
        f"· top_k {config.RAG_TOP_K} · 최소 점수 {config.RAG_MIN_SCORE}",
        "## 테스트 질문 5개 (RAG)",
    ]
    try:
        for number, (question, expected) in enumerate(QUESTIONS, start=1):
            print(f"[RAG {number}] {question}")
            result = rag.ask(db, llm, question)
            scores = ", ".join(f"#{p['id']}={p['score']:.2f}" for p in rag.search(db, llm, question, min_score=0))
            sections += [
                f"### Q{number}. {question}",
                f"- 기대: {expected}\n- 근거 있음: {'예' if result['grounded'] else '아니오'}\n"
                f"- 참고 게시글: {format_refs(result['references'])}\n- 검색 점수(top-k): {scores}",
                quote(result["answer"]),
            ]
        sections.append("## 통합 시나리오 (AI로 점검)")
        print("[Agent] 통합 시나리오")
        result = run_agent(db, llm, "이 질문을 게시판에 올려도 될까요?", {"draft": INTEGRATION_DRAFT})
        sections.append(format_agent("입력: " + INTEGRATION_DRAFT["body"], result))
        sections.append("## Agent 요청 유형별 실행")
        for request in AGENT_REQUESTS:
            print(f"[Agent] {request}")
            sections.append(format_agent(request, run_agent(db, llm, request)))
    except LLMError as exc:
        sys.exit(f"중단: {exc}")
    output = ROOT / "docs" / "test_results.md"
    output.parent.mkdir(exist_ok=True)
    output.write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    print(f"저장: {output}")


if __name__ == "__main__":
    main()
