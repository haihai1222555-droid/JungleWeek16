"""seed_posts.json을 DB에 넣는다. 작성일은 실행 시점 기준 days_ago로 계산한다.

    python seed.py            # DB가 비어 있을 때만 넣는다
    python seed.py --reset    # 기존 DB를 지우고 다시 넣는다
"""
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

from board import config
from board.db import Database

SEED_FILE = Path(__file__).with_name("seed_posts.json")


def seed(db):
    posts = json.loads(SEED_FILE.read_text(encoding="utf-8"))
    now = datetime.now().replace(microsecond=0)
    # 오래된 글부터 넣어 ID가 작성 순서와 같아지게 한다.
    for index, post in enumerate(sorted(posts, key=lambda p: -p["days_ago"])):
        created = now - timedelta(days=post["days_ago"], minutes=(len(posts) - index) * 3)
        post_id = db.create_post(
            post["title"], post["body"], post["author"], post["tags"], created.isoformat()
        )
        for offset, (author, body) in enumerate(post["comments"], start=1):
            commented = min(created + timedelta(minutes=20 * offset), now)
            db.add_comment(post_id, author, body, commented.isoformat())
    return len(posts)


if __name__ == "__main__":
    if "--reset" in sys.argv:
        config.DB_PATH.unlink(missing_ok=True)
    database = Database(config.DB_PATH)
    if database.count_posts():
        print(f"이미 게시글 {database.count_posts()}개가 있습니다. 다시 넣으려면 --reset을 사용하세요.")
    else:
        print(f"게시글 {seed(database)}개를 {config.DB_PATH}에 넣었습니다.")
