"""환경 변수 설정. 저장소 루트의 .env 파일을 읽는다."""
import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent
# .env에 값이 있으면 OS 환경 변수보다 우선한다(오래된 키가 남아 있어도 .env로 바꿀 수 있다).
# 빈 항목은 무시한다. MCP 클라이언트는 환경 변수를 넘기지 않을 수 있어 .env가 가장 확실하다.
os.environ.update({k: v for k, v in dotenv_values(ROOT / ".env", encoding="utf-8-sig").items() if v})


def _num(name, default, cast=float):
    return cast(os.getenv(name) or default)


BAZE_API_KEY = os.getenv("BAZE_API_KEY", "").strip()
BAZE_BASE_URL = os.getenv("BAZE_BASE_URL") or "https://factchat.mindlogic-kr-api.com/v1/gateway"
CHAT_MODEL = os.getenv("CHAT_MODEL") or "gpt-6-luna"
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL") or "text-embedding-3-small"
LLM_MAX_TOKENS = _num("LLM_MAX_TOKENS", 2000, int)

DB_PATH = Path(os.getenv("DB_PATH") or ROOT / "data" / "board.db")

CHUNK_SIZE = _num("CHUNK_SIZE", 500, int)
CHUNK_OVERLAP = _num("CHUNK_OVERLAP", 100, int)
RAG_TOP_K = _num("RAG_TOP_K", 4, int)
# 이 점수보다 낮은 게시글은 근거로 쓰지 않는다. 관련/무관 질문의 점수가 겹쳐 느슨하게 두고,
# 최종 판단은 LLM의 answerable에 맡긴다(rag.ask).
RAG_MIN_SCORE = _num("RAG_MIN_SCORE", 0.20)
AGENT_MAX_STEPS = _num("AGENT_MAX_STEPS", 6, int)
