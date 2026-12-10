"""Flask 웹 서버: 게시판 API, RAG, Agent."""
import logging

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException

from board import config, rag
from board.agent import run_agent
from board.db import Database
from board.llm import BazeLLM, LLMError
from board.tools import TOOLS, call_tool


class BadRequest(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def read_json():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise BadRequest("JSON 객체를 보내야 합니다.")
    return data


def text_field(data, name, maximum, required=True):
    value = data.get(name, "")
    if not isinstance(value, str):
        raise BadRequest(f"{name}은(는) 문자열이어야 합니다.")
    value = value.strip()
    if required and not value:
        raise BadRequest(f"{name}을(를) 입력하세요.")
    if len(value) > maximum:
        raise BadRequest(f"{name}은(는) {maximum}자 이하여야 합니다.")
    return value


def tag_list(value):
    """["a", "b"] 또는 "a, b" 둘 다 받는다."""
    if isinstance(value, str):
        value = value.split(",")
    if not isinstance(value, list) or not all(isinstance(t, str) for t in value):
        raise BadRequest("tags는 문자열 목록이어야 합니다.")
    tags = [t.strip().lstrip("#") for t in value if t.strip().lstrip("#")]
    if len(tags) > 10 or any(len(t) > 50 for t in tags):
        raise BadRequest("태그는 10개 이하, 각 50자 이하여야 합니다.")
    return tags


def create_app(db=None, llm=None):
    app = Flask(__name__)
    app.json.ensure_ascii = False
    db = db or Database(config.DB_PATH)
    llm = llm or BazeLLM()

    def require_post(post_id):
        post = db.get_post(post_id)
        if not post:
            raise BadRequest("게시글이 없습니다.", status=404)
        return post

    @app.errorhandler(BadRequest)
    @app.errorhandler(LLMError)
    def known_error(exc):
        return jsonify(error=str(exc)), exc.status

    @app.errorhandler(HTTPException)
    def http_error(exc):
        return jsonify(error=exc.description), exc.code

    @app.get("/")
    def index():
        return app.send_static_file("index.html")

    @app.get("/api/posts")
    def list_posts():
        posts = db.search_posts(query=request.args.get("q"), tag=request.args.get("tag"))
        return jsonify(
            [
                {
                    "id": p["id"],
                    "title": p["title"],
                    "author": p["author"],
                    "tags": p["tags"],
                    "created_at": p["created_at"],
                    "comment_count": len(p["comments"]),
                }
                for p in posts
            ]
        )

    @app.get("/api/posts/<int:post_id>")
    def get_post(post_id):
        return jsonify(require_post(post_id))

    @app.post("/api/posts")
    def create_post():
        data = read_json()
        post_id = db.create_post(
            text_field(data, "title", 200),
            text_field(data, "body", 20000),
            text_field(data, "author", 50),
            tag_list(data.get("tags", [])),
        )
        return jsonify(db.get_post(post_id)), 201

    @app.post("/api/posts/<int:post_id>/comments")
    def create_comment(post_id):
        require_post(post_id)
        data = read_json()
        db.add_comment(post_id, text_field(data, "author", 50), text_field(data, "body", 4000))
        return jsonify(db.get_post(post_id)), 201

    @app.post("/api/posts/<int:post_id>/summary")
    def summarize(post_id):
        require_post(post_id)
        response = call_tool(db, llm, "summarize_thread", {"post_id": post_id})
        return jsonify(response), 200 if response["ok"] else 502

    @app.post("/api/rag/ask")
    def rag_ask():
        question = text_field(read_json(), "question", 2000)
        return jsonify(rag.ask(db, llm, question))

    @app.post("/api/agent/run")
    def agent_run():
        data = read_json()
        message = text_field(data, "request", 2000)
        context = {}
        if data.get("post_id") not in (None, ""):
            if not isinstance(data["post_id"], int):
                raise BadRequest("post_id는 정수여야 합니다.")
            require_post(data["post_id"])
            context["post_id"] = data["post_id"]
        if data.get("draft") is not None:
            draft = data["draft"]
            if not isinstance(draft, dict):
                raise BadRequest("draft는 객체여야 합니다.")
            context["draft"] = {
                "title": text_field(draft, "title", 200, required=False),
                "body": text_field(draft, "body", 20000),
                "tags": ", ".join(tag_list(draft.get("tags", []))),
            }
        return jsonify(run_agent(db, llm, message, context))

    @app.get("/api/tools")
    def tools():
        return jsonify([{"name": n, "description": t["description"], "input_schema": t["input_schema"]} for n, t in TOOLS.items()])

    @app.get("/api/logs/tools")
    def tool_logs():
        return jsonify(db.recent_tool_logs())

    @app.get("/api/logs/agent")
    def agent_logs():
        return jsonify(db.recent_agent_runs())

    return app


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    create_app().run(host="127.0.0.1", port=5000, debug=False)
