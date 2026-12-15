# 정글 게시판 AI 도우미

작은 학습 게시판 위에 **RAG, MCP, Agent**를 붙인 프로젝트입니다. 게시글 데이터가 AI 검색의 근거가 되고, 게시판 기능이 tool이 되고, Agent가 그 tool을 골라 쓰는 흐름을 보여줍니다.

## 사용 기술

| 구분 | 선택 |
|---|---|
| Frontend | HTML, CSS, JavaScript (`fetch`, 프레임워크 없음) |
| Backend | Flask |
| Database | SQLite |
| LLM / Embedding | BAZE API Gateway (OpenAI 호환), `openai` SDK |
| 기본 모델 | 채팅 `gpt-6-luna`, embedding `text-embedding-3-small` |
| Vector Store | SQLite에 벡터 저장, 파이썬 cosine 유사도 전체 비교 |
| MCP | `mcp` Python SDK 2.x, stdio 서버 |

## 실행 방법과 환경 변수

Python 3.10 이상이 필요합니다. 아래는 Windows PowerShell 기준입니다.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env     # 이미 .env가 있으면 생략
# .env의 BAZE_API_KEY= 뒤에 키를 입력
python seed.py                  # 게시글 39개 (--reset 으로 다시 생성)
python app.py                   # http://127.0.0.1:5000
```

API 키는 BAZE에 로그인한 뒤 **API Gateway → API 키 생성**에서 만듭니다. **게이트웨이 주소는 기관마다 다를 수 있어** API Gateway 화면에 표시된 주소와 `BAZE_BASE_URL`이 다르면 `401 Invalid API key`가 납니다. 키가 없어도 게시판 기능은 동작하며, AI 기능만 `503`과 안내 메시지를 돌려줍니다.

| 환경 변수 | 기본값 | 설명 |
|---|---|---|
| `BAZE_API_KEY` | (필수) | BAZE API Gateway 키 |
| `CHAT_MODEL` | `gpt-6-luna` | tool calling과 structured output을 지원하는 모델 |
| `EMBEDDING_MODEL` | `text-embedding-3-small` | 바꾸면 자동으로 다시 인덱싱 |
| `BAZE_BASE_URL` | `https://factchat.mindlogic-kr-api.com/v1/gateway` | |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` | 500 / 100 | 글자 수 |
| `RAG_TOP_K` | 4 | 근거로 쓸 게시글 수 |
| `RAG_MIN_SCORE` | 0.20 | 이보다 낮으면 근거로 쓰지 않음 |
| `AGENT_MAX_STEPS` | 6 | Agent 최대 반복 횟수 |
| `LLM_MAX_TOKENS` | 2000 | 응답 최대 토큰 |
| `DB_PATH` | `data/board.db` | |

`.env`에 적은 값은 같은 이름의 OS 환경 변수보다 우선합니다.

### 테스트

```powershell
python -m pytest -q               # 키 없이 실행 (가짜 LLM 사용)
python scripts/try_tools.py       # MCP 클라이언트로 서버를 띄워 tool 요청/응답 확인
python scripts/run_eval.py        # 실제 LLM으로 테스트 질문 실행 → docs/test_results.md
```

## 웹 화면

| 화면 | 주소 | 기능 |
|---|---|---|
| 게시글 목록 | `#/` | 제목, 작성자, 태그, 작성일, 댓글 수, 필터 |
| 게시글 상세 | `#/posts/<id>` | 본문, 댓글 작성, **AI 요약**, Agent에게 묻기 |
| 게시글 작성 | `#/new` | 제목, 본문, 태그, 작성자 입력. **AI로 점검** 후 제안 적용, 저장 |
| AI 도우미 | `#/ai` | 질문 입력 → RAG 답변 또는 Agent 실행, 참고 게시글, 사용한 tool, 실행 과정 |

## API 목록

| Method | Path | 역할 |
|---|---|---|
| GET | `/api/posts?q=&tag=` | 게시글 목록 |
| GET | `/api/posts/<id>` | 게시글 상세와 댓글 |
| POST | `/api/posts` | 게시글 작성 `{title, body, author, tags}` |
| POST | `/api/posts/<id>/comments` | 댓글 작성 `{author, body}` |
| POST | `/api/posts/<id>/summary` | AI 요약 (`summarize_thread` 호출) |
| POST | `/api/rag/ask` | RAG 질문 답변 `{question}` |
| POST | `/api/agent/run` | Agent 실행 `{request, post_id?, draft?}` |
| GET | `/api/tools` | tool 목록과 입력 스키마 |
| GET | `/api/logs/tools`, `/api/logs/agent` | tool 호출 로그, Agent 실행 로그 |

## 데이터 구조

```
posts(id, title, body, author, created_at)
comments(id, post_id, author, body, created_at)
tags(id, name)  ──  post_tags(post_id, tag_id)
chunks(post_id, chunk_index, text, embedding, doc_hash)   -- RAG 인덱스
tool_logs(id, source, tool, arguments, ok, error, duration_ms, created_at)
agent_runs(id, request, request_type, result, created_at)
```

seed data(`seed_posts.json`)는 OS, 네트워크, 알고리즘, RAG/Agent, 회고, 팀 생활 주제의 게시글 39개입니다. 500자를 넘는 긴 글 2개(#38, #39)는 여러 chunk로 나뉘어 분할과 overlap을 확인할 수 있습니다. 작성일은 `days_ago`로 저장해 seed 시점 기준으로 계산하므로 "이번 주" 요청이 언제나 동작합니다.

## RAG 구현 방식 (`board/rag.py`)

```
게시글(제목·태그·본문·댓글) → 문서 → chunk → embedding 저장
질문 → embedding → cosine 비교 → 게시글 단위 top-k → context → LLM → 출처 있는 답변
```

- **chunk:** 본문과 댓글을 각각 500자, overlap 100자로 나눕니다. 문단, 줄, 문장 경계를 우선합니다. 뒤쪽 조각만 검색돼도 무슨 글인지 알 수 있게 모든 chunk에 제목과 태그를 붙입니다.
- **증분 인덱싱:** 게시글별 내용 해시를 저장해, 검색 시점에 새로 쓰였거나 댓글이 달린 글만 다시 embedding합니다.
- **검색:** 게시글 점수는 그 글의 chunk 중 최고 점수입니다. 한 글이 top-k를 독차지하지 않습니다.
- **근거 부족 처리:** (1) 최소 점수를 넘는 글이 없으면 LLM을 부르지 않고 근거 부족을 반환합니다. (2) LLM은 `answerable` 필드로 근거가 충분한지 답합니다.
- **출처:** 모델이 `used_post_ids`로 낸 번호 중 실제 검색 결과에 있는 것만 표시합니다.

## MCP tool 목록 (`board/tools.py`, `mcp_server.py`)

| Tool | 입력 | 역할 | LLM/embedding |
|---|---|---|---|
| `search_posts` | `query, tag, date_from, date_to, limit` | 키워드, 태그, 기간 검색 | |
| `semantic_search` | `query, top_k` | 의미 기반 검색 (RAG 검색 단계) | embedding |
| `get_post` | `post_id` | 본문과 댓글 조회 | |
| `summarize_thread` | `post_id` | 게시글과 댓글 요약 | LLM |
| `suggest_tags` | `title, body` | 태그 추천 (기존 태그 우선) | LLM |
| `detect_duplicate` | `title, body, top_k` | 유사 게시글 탐지 | embedding |
| `create_post_draft` | `notes` | 제목, 본문, 태그 초안 | LLM |
| `list_active_threads` | `date_from, limit` | 댓글 많은 글과 댓글 | |
| `topic_stats` | `date_from, date_to` | 태그 빈도와 제목 집계 | |

- **입력 검증:** 필수값, 타입, 범위, 길이, 날짜 형식, 알 수 없는 필드를 검사합니다.
- **오류 응답:** `{"ok": false, "error": {"code", "message"}}` 형태이며 코드는 `invalid_input`, `not_found`, `unknown_tool`, `llm_error`, `internal_error`입니다. MCP에서는 `is_error=true`로 전달합니다.
- **호출 로그:** 호출한 쪽(`mcp`/`agent`/`api`), 인자, 성공 여부, 소요 시간을 `tool_logs`와 콘솔에 남깁니다.

MCP 클라이언트에 연결하려면 다음처럼 등록합니다 (경로는 각자 환경에 맞게 수정).

```json
{
  "mcpServers": {
    "board": {
      "command": "C:/path/to/repo/.venv/Scripts/python.exe",
      "args": ["C:/path/to/repo/mcp_server.py"]
    }
  }
}
```

## Agent 처리 흐름 (`board/agent.py`)

```
요청 → ① 유형 분류(LLM) → ② 유형별 playbook 선택 → ③ LLM이 tool 선택
     → ④ 실행 → ⑤ 결과를 대화에 추가 → ③ 반복 → ⑥ 최종 답변 → 로그 저장
```

| 요청 유형 | 반드시 호출하는 tool |
|---|---|
| 게시판 질문 답변 | `semantic_search` |
| 중복 글 확인 | `detect_duplicate` → `get_post` → `suggest_tags` |
| 글쓰기 보조 | `suggest_tags` |
| 댓글 요약 | `summarize_thread` (게시글 번호를 모르면 `search_posts` 먼저) |
| 운영자 보조 | `list_active_threads` |
| 주간 리포트 | `topic_stats` |

- 필수 tool은 `tool_choice`로 지정해 호출하게 하고, 그 뒤의 선택은 모델에 맡깁니다. 읽을 게시글이 없으면 `get_post`는 강제하지 않습니다.
- **참고 게시글:** 답변이 `[#번호]`로 언급한 글만 표시합니다. 언급이 없으면 tool이 읽은 글 전부를 표시합니다.
- **최대 반복:** `AGENT_MAX_STEPS`(6)에 도달하면 tool 없이 지금까지의 결과로 답하게 합니다.
- **반복 방지:** 같은 tool을 같은 인자로 다시 부르거나, 한 tool을 3회 넘게 부르면 실행하지 않고 `blocked`를 돌려줍니다.
- **실패 반영:** 실패한 tool과 이유는 모델의 답과 별개로 최종 답변 끝에 코드가 덧붙입니다.
- **표시와 로그:** 사용한 tool, 참고 게시글, 단계별 실행 결과를 화면에 보여주고 `agent_runs`에 저장합니다.

Agent는 MCP 서버와 **같은 tool 레지스트리**를 프로세스 안에서 직접 호출합니다. MCP 프로토콜을 통한 호출은 `scripts/try_tools.py`와 테스트로 확인합니다.

## 통합 시나리오

1. 글 작성 화면에 "프로세스와 스레드 차이를 공부했는데 문맥 교환 비용이 아직 헷갈립니다." 입력
2. **AI로 점검** 클릭
3. `detect_duplicate`로 유사 게시글 검색
4. `get_post`로 관련 게시글 상세 조회, `suggest_tags`로 태그 추천
5. 중복 가능성, 새 글/댓글 제안, 개선 제목, 추천 태그, 참고 게시글, 사용한 tool 표시
6. **제목 적용**, **태그 적용** 후 저장

**실행 결과** (`gpt-6-luna`, 2026-12-10, 전문은 [docs/test_results.md](docs/test_results.md))

| 항목 | 결과 |
|---|---|
| 사용한 tool | `detect_duplicate` → `get_post` → `suggest_tags` (3단계) |
| 중복 가능성 | 높음 |
| 제안 | 새 글 대신 #13 「문맥 교환 비용은 정확히 어디에서 발생하나요?」에 댓글 |
| 개선 제목 | 프로세스와 스레드 전환에서 문맥 교환 비용은 어떻게 다른가요? |
| 추천 태그 | context-switch, process, thread, OS |
| 참고 게시글 | #13 |

그 밖의 요청 유형(댓글 요약, 운영자 보조, 주간 리포트, 글쓰기 보조)의 실행 결과도 같은 문서에 있습니다. LLM 출력은 실행할 때마다 달라질 수 있습니다.

## 테스트 질문 5개와 결과

| # | 질문 | 기대 결과 | 실제 결과 | 판정 |
|---|---|---|---|---|
| 1 | 프로세스와 스레드 차이를 설명한 글을 찾아줘 | 정리 글을 출처로 제시 | #9를 출처로 차이를 설명 (유사도 0.50) | 통과 |
| 2 | RAG에서 chunk size와 overlap은 어떻게 정하는 게 좋아? | chunk size 글과 댓글 근거 | #31의 댓글을 근거로 평가 질문 비교, 500/100 시작값 안내 (0.81) | 통과 |
| 3 | TCP 연결은 왜 3-way handshake를 해? | TCP handshake 글 근거 | #7을 근거로 sequence number 확인을 설명 (0.69) | 통과 |
| 4 | Agent가 같은 tool을 계속 호출하면 어떻게 막아? | Agent 반복 호출 글 근거 | #34를 근거로 최대 횟수와 중복 차단 안내 (0.72) | 통과 |
| 5 | 쿠버네티스 오토스케일링 설정 방법 알려줘 | 근거 부족 | 근거 부족으로 답변, 참고 게시글 없음 | 통과 |

추가로, 말투를 바꾼 관련 질문 8개와 게시판에 없는 질문 8개를 기준값 0.20에서 시험했습니다. 관련 질문은 모두 근거 있음, 무관 질문은 모두 근거 부족이었습니다.

## 구현하며 배운 점

- **유사도 점수만으로는 관련 여부를 가를 수 없었습니다.** 실제로 재 보니 관련 질문의 최저점(0.23, "스레드끼리는 뭘 같이 쓰나요")이 무관 질문의 최고점(0.35)보다 낮았습니다. 처음 정한 0.30은 정상 질문을 버렸습니다. 기준값은 느슨하게 두고 최종 판단은 LLM에 맡기도록 바꿨습니다.
- **강제 tool 호출은 인자까지 보장하지 않습니다.** 게시글 번호를 모르는 상태에서 `summarize_thread`를 강제했더니 모델이 1번 글을 지어내 요약했습니다. 번호를 모르면 검색부터 하도록 고쳤습니다.
- **RAG의 품질은 검색에서 갈립니다.** chunk에 제목과 태그를 반복해 넣고, chunk가 아닌 게시글 단위로 순위를 매겨야 출처 목록이 쓸 만해집니다.
- **"모르면 모른다고 해"는 프롬프트만으로 부족합니다.** 점수 기준, 구조화된 `answerable` 필드, 출처 번호 검증을 코드에 둬야 합니다.
- **MCP와 function calling은 층이 다릅니다.** 모델은 function calling으로 tool을 고르고, MCP는 그 tool을 바깥 클라이언트에 제공하는 규약입니다. tool 본체를 레지스트리 하나로 두면 둘이 같은 검증과 로그를 씁니다.
- **Agent는 자유보다 제약이 중요합니다.** 최대 반복, 중복 호출 차단, 유형별 허용 tool이 없으면 흐름을 예측하기 어렵습니다.

## 한계점과 개선 아이디어

| 한계 | 개선 아이디어 |
|---|---|
| `RAG_MIN_SCORE` 0.20은 질문 16개로만 확인한 값. 무관 질문도 LLM까지 가는 경우가 있어 비용이 듦 | 평가 질문을 늘리고, reranker로 점수를 분리 |
| 평가가 사람이 읽고 판정하는 방식 | 기대 게시글 번호를 정해 두고 검색 적중률을 자동 측정 |
| LLM이 세부를 잘못 해석할 수 있음 (예: 코치의 댓글을 운영자 안내로 표현) | 댓글 작성자의 역할 정보를 데이터에 추가 |
| 검색할 때마다 모든 chunk를 읽어 비교 | 글이 많아지면 FAISS, pgvector 같은 ANN 인덱스 |
| 의미 검색만 사용 | 키워드 검색과 결합한 hybrid 검색, reranker |
| 회원 인증이 없고 로그 API가 공개됨 | 로컬 실행 전용. 배포하려면 인증 추가 |
| 게시글 속 지시문(prompt injection)은 프롬프트로만 방어 | 현재 tool은 모두 읽기 전용. 쓰기 tool을 추가하면 사용자 확인 절차 필요 |
| LLM 호출이 동기식이라 Agent 실행 동안 기다려야 함 | 단계별 streaming |
| Agent가 MCP 프로토콜이 아닌 함수 호출로 tool을 실행 | Agent를 MCP 클라이언트로 바꾸기 |
