"""SQLite 저장소. 요청마다 새 연결을 열어 Flask와 MCP 서버가 같은 파일을 함께 쓴다."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    author TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    author TEXT NOT NULL,
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);
CREATE TABLE IF NOT EXISTS post_tags (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (post_id, tag_id)
);
CREATE TABLE IF NOT EXISTS chunks (
    post_id INTEGER NOT NULL REFERENCES posts(id) ON DELETE CASCADE,
    chunk_index INTEGER NOT NULL,
    text TEXT NOT NULL,
    embedding TEXT NOT NULL,
    doc_hash TEXT NOT NULL,
    PRIMARY KEY (post_id, chunk_index)
);
CREATE TABLE IF NOT EXISTS tool_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source TEXT NOT NULL,
    tool TEXT NOT NULL,
    arguments TEXT NOT NULL,
    ok INTEGER NOT NULL,
    error TEXT,
    duration_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS agent_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request TEXT NOT NULL,
    request_type TEXT NOT NULL,
    result TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def now():
    return datetime.now().isoformat(timespec="seconds")


class Database:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:  # 성공하면 commit, 예외면 rollback
                yield conn
        finally:
            conn.close()

    # ---- 게시글 ----
    def create_post(self, title, body, author, tags, created_at=None):
        with self.connect() as conn:
            post_id = conn.execute(
                "INSERT INTO posts (title, body, author, created_at) VALUES (?, ?, ?, ?)",
                (title, body, author, created_at or now()),
            ).lastrowid
            for name in dict.fromkeys(t.strip() for t in tags if t.strip()):
                conn.execute("INSERT OR IGNORE INTO tags (name) VALUES (?)", (name,))
                tag_id = conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()["id"]
                conn.execute("INSERT OR IGNORE INTO post_tags VALUES (?, ?)", (post_id, tag_id))
        return post_id

    def add_comment(self, post_id, author, body, created_at=None):
        with self.connect() as conn:
            return conn.execute(
                "INSERT INTO comments (post_id, author, body, created_at) VALUES (?, ?, ?, ?)",
                (post_id, author, body, created_at or now()),
            ).lastrowid

    def _with_tags_and_comments(self, conn, rows):
        posts = [dict(row) for row in rows]
        for post in posts:
            post["tags"] = [
                r["name"]
                for r in conn.execute(
                    "SELECT t.name FROM tags t JOIN post_tags pt ON pt.tag_id = t.id "
                    "WHERE pt.post_id = ? ORDER BY t.name",
                    (post["id"],),
                )
            ]
            post["comments"] = [
                dict(r)
                for r in conn.execute(
                    "SELECT author, body, created_at FROM comments WHERE post_id = ? "
                    "ORDER BY created_at, id",
                    (post["id"],),
                )
            ]
        return posts

    def get_post(self, post_id):
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchall()
            found = self._with_tags_and_comments(conn, rows)
        return found[0] if found else None

    def all_posts(self):
        """최신 글부터. 게시판 규모가 작아 전부 읽는다."""
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM posts ORDER BY created_at DESC, id DESC").fetchall()
            return self._with_tags_and_comments(conn, rows)

    def search_posts(self, query=None, tag=None, date_from=None, date_to=None):
        words = (query or "").lower().split()
        results = []
        for post in self.all_posts():
            if tag and tag.lower() not in (t.lower() for t in post["tags"]):
                continue
            day = post["created_at"][:10]
            if (date_from and day < date_from) or (date_to and day > date_to):
                continue
            if words:
                haystack = " ".join(
                    [post["title"], post["body"], *post["tags"], *(c["body"] for c in post["comments"])]
                ).lower()
                hits = sum(word in haystack for word in words)
                if not hits:
                    continue
                post["hits"] = hits
            results.append(post)
        if words:
            results.sort(key=lambda p: p["hits"], reverse=True)  # 안정 정렬: 같은 점수면 최신순
        return results

    def tag_names(self):
        with self.connect() as conn:
            return [r["name"] for r in conn.execute("SELECT name FROM tags ORDER BY name")]

    def count_posts(self):
        with self.connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM posts").fetchone()[0]

    # ---- RAG chunk ----
    def chunk_hashes(self):
        with self.connect() as conn:
            return {r["post_id"]: r["doc_hash"] for r in conn.execute("SELECT post_id, doc_hash FROM chunks")}

    def replace_chunks(self, post_id, doc_hash, texts, embeddings):
        with self.connect() as conn:
            conn.execute("DELETE FROM chunks WHERE post_id = ?", (post_id,))
            conn.executemany(
                "INSERT INTO chunks VALUES (?, ?, ?, ?, ?)",
                [
                    (post_id, i, text, json.dumps(vector), doc_hash)
                    for i, (text, vector) in enumerate(zip(texts, embeddings))
                ],
            )

    def all_chunks(self):
        with self.connect() as conn:
            return [
                {"post_id": r["post_id"], "text": r["text"], "embedding": json.loads(r["embedding"])}
                for r in conn.execute("SELECT post_id, text, embedding FROM chunks ORDER BY post_id, chunk_index")
            ]

    # ---- 로그 ----
    def log_tool(self, source, tool, arguments, ok, error, duration_ms):
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO tool_logs (source, tool, arguments, ok, error, duration_ms, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (source, tool, json.dumps(arguments, ensure_ascii=False, default=str), int(ok), error, duration_ms, now()),
            )

    def log_agent_run(self, request, request_type, result):
        with self.connect() as conn:
            return conn.execute(
                "INSERT INTO agent_runs (request, request_type, result, created_at) VALUES (?, ?, ?, ?)",
                (request, request_type, json.dumps(result, ensure_ascii=False), now()),
            ).lastrowid

    def recent_tool_logs(self, limit=50):
        with self.connect() as conn:
            return [dict(r) for r in conn.execute("SELECT * FROM tool_logs ORDER BY id DESC LIMIT ?", (limit,))]

    def recent_agent_runs(self, limit=20):
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM agent_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [{**dict(r), "result": json.loads(r["result"])} for r in rows]
