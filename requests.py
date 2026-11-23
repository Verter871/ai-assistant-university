
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path


DB_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "requests.db"
)

ALLOWED_TYPES = {
    "complaint",
    "human",
    "request"
}


def init_requests_db():
    """Создаёт таблицу заявок при необходимости."""

    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            )
        """)
        conn.commit()


def register_request(request_type):
    """Регистрирует обращение без персональных данных."""

    if request_type not in ALLOWED_TYPES:
        raise ValueError(
            "Недопустимый тип обращения"
        )

    init_requests_db()

    created_at = datetime.now().astimezone().isoformat(
        timespec="seconds"
    )

    with closing(sqlite3.connect(DB_PATH)) as conn:
        cursor = conn.execute("""
            INSERT INTO requests (
                request_type,
                status,
                created_at
            )
            VALUES (?, 'pending', ?)
        """, (request_type, created_at))

        request_id = cursor.lastrowid
        conn.commit()

    return request_id
