
import hashlib
import hmac
import secrets
import sqlite3

from datetime import datetime, timezone

from flask import (
    Blueprint,
    abort,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from auth import admin_required, get_csrf_token
from requests import (
    DB_PATH,
    connect,
    get_request,
    get_requests,
    register_request,
    update_request_status,
)


support_bp = Blueprint("support", __name__)

MAX_MESSAGE_LENGTH = 2000

STATUS_LABELS = {
    "pending": "Новое",
    "in_progress": "В работе",
    "resolved": "Решено",
    "rejected": "Отклонено",
}

TYPE_LABELS = {
    "human": "Связь с сотрудником",
    "complaint": "Жалоба",
}


def current_time():
    return datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")


def hash_token(token):
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


def init_support_db():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS support_sessions (
                request_id INTEGER PRIMARY KEY,
                token_hash TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (request_id)
                    REFERENCES requests(id)
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS support_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id INTEGER NOT NULL,
                sender TEXT NOT NULL
                    CHECK(sender IN ('student', 'admin')),
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (request_id)
                    REFERENCES requests(id)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_support_messages_request
            ON support_messages(request_id, id)
        """)


def validate_message(value):
    if not isinstance(value, str):
        raise ValueError("Сообщение должно быть строкой.")

    value = value.strip()

    if not value:
        raise ValueError("Введите сообщение.")

    if len(value) > MAX_MESSAGE_LENGTH:
        raise ValueError(
            "Максимальная длина сообщения: 2000 символов."
        )

    return value


def get_session_request():
    request_id = session.get("support_request_id")
    token = session.get("support_token")

    if (
        not isinstance(request_id, int)
        or not isinstance(token, str)
    ):
        return None

    with connect() as conn:
        row = conn.execute("""
            SELECT token_hash
            FROM support_sessions
            WHERE request_id = ?
        """, (request_id,)).fetchone()

    if row is None:
        return None

    if not hmac.compare_digest(
        row["token_hash"],
        hash_token(token)
    ):
        return None

    return get_request(request_id)


def get_messages(request_id):
    with connect() as conn:
        rows = conn.execute("""
            SELECT id, sender, message, created_at
            FROM support_messages
            WHERE request_id = ?
            ORDER BY id
        """, (request_id,)).fetchall()

    return [dict(row) for row in rows]


def add_message(request_id, sender, message):
    message = validate_message(message)

    if sender not in {"student", "admin"}:
        raise ValueError("Неизвестный отправитель.")

    with connect() as conn:
        # Начинаем транзакцию до проверки статуса.
        conn.execute("BEGIN IMMEDIATE")

        row = conn.execute("""
            SELECT r.status
            FROM requests AS r
            JOIN support_sessions AS s
                ON s.request_id = r.id
            WHERE r.id = ?
        """, (request_id,)).fetchone()

        if row is None:
            raise ValueError("Диалог не найден.")

        if row["status"] in {"resolved", "rejected"}:
            raise ValueError("Этот диалог уже закрыт.")

        cursor = conn.execute("""
            INSERT INTO support_messages (
                request_id,
                sender,
                message,
                created_at
            )
            VALUES (?, ?, ?, ?)
        """, (
            request_id,
            sender,
            message,
            current_time(),
        ))

        if sender == "admin" and row["status"] == "pending":
            conn.execute("""
                UPDATE requests
                SET status = 'in_progress',
                    updated_at = ?
                WHERE id = ?
            """, (current_time(), request_id))

        return cursor.lastrowid


def attach_request_to_student(request_id, first_message):
    """
    Связывает существующее обращение с сессией
    студента. Используется при передаче от ИИ.
    """
    existing = get_session_request()

    if existing and existing["status"] in {
        "pending", "in_progress"
    }:
        return existing["id"]

    request_data = get_request(request_id)

    if request_data is None:
        raise ValueError("Обращение не найдено.")

    token = secrets.token_urlsafe(32)

    try:
        with connect() as conn:
            conn.execute("""
                INSERT INTO support_sessions (
                    request_id, token_hash, created_at
                )
                VALUES (?, ?, ?)
            """, (
                request_id,
                hash_token(token),
                current_time(),
            ))

            if first_message and first_message.strip():
                conn.execute("""
                    INSERT INTO support_messages (
                        request_id, sender, message, created_at
                    )
                    VALUES (?, 'student', ?, ?)
                """, (
                    request_id,
                    validate_message(first_message),
                    current_time(),
                ))

    except sqlite3.IntegrityError as exc:
        raise ValueError(
            "Это обращение уже связано с диалогом."
        ) from exc

    session["support_request_id"] = request_id
    session["support_token"] = token

    return request_id


def create_support_request(first_message):
    message = validate_message(first_message)

    existing = get_session_request()

    if existing and existing["status"] in {
        "pending", "in_progress"
    }:
        add_message(existing["id"], "student", message)
        return existing["id"]

    request_id = register_request(
        request_type="human",
        description=message,
    )

    attach_request_to_student(request_id, message)

    return request_id


def list_support_threads():
    with connect() as conn:
        rows = conn.execute("""
            SELECT
                r.id,
                r.request_type,
                r.description,
                r.status,
                r.created_at,
                r.updated_at,
                COUNT(m.id) AS message_count,
                MAX(m.created_at) AS last_message_at
            FROM support_sessions AS s
            JOIN requests AS r
                ON r.id = s.request_id
            LEFT JOIN support_messages AS m
                ON m.request_id = r.id
            GROUP BY r.id
            ORDER BY
                CASE r.status
                    WHEN 'pending' THEN 0
                    WHEN 'in_progress' THEN 1
                    ELSE 2
                END,
                COALESCE(
                    MAX(m.created_at),
                    r.created_at
                ) DESC,
                r.id DESC
        """).fetchall()

    return [dict(row) for row in rows]


def thread_exists(request_id):
    with connect() as conn:
        row = conn.execute("""
            SELECT 1
            FROM support_sessions
            WHERE request_id = ?
        """, (request_id,)).fetchone()

    return row is not None


def admin_api_required():
    if not session.get("admin_logged_in"):
        abort(401, description="Требуется авторизация.")


def check_admin_csrf():
    expected = session.get("admin_csrf_token", "")
    received = request.headers.get("X-CSRF-Token", "")

    if not expected or not hmac.compare_digest(
        expected, received
    ):
        abort(400, description="Неверный токен формы.")


def get_json_message():
    if not request.is_json:
        abort(415, description="Ожидается JSON.")

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400, description="Неверный формат запроса.")

    try:
        return validate_message(data.get("message"))
    except ValueError as exc:
        abort(400, description=str(exc))


# ==========================================
# МАРШРУТЫ СТУДЕНТА
# ==========================================

@support_bp.get("/api/support/state")
def student_support_state():
    thread = get_session_request()

    if thread is None:
        return jsonify({
            "active": False,
            "thread": None,
            "messages": [],
        })

    return jsonify({
        "active": thread["status"] in {
            "pending", "in_progress"
        },
        "thread": thread,
        "messages": get_messages(thread["id"]),
    })


@support_bp.post("/api/support/start")
def student_support_start():
    message = get_json_message()

    try:
        request_id = create_support_request(message)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "ok": True,
        "request_id": request_id,
    })


@support_bp.post("/api/support/message")
def student_support_message():
    thread = get_session_request()

    if thread is None:
        return jsonify({
            "error": "Сначала откройте диалог с сотрудником."
        }), 403

    message = get_json_message()

    try:
        message_id = add_message(
            thread["id"],
            "student",
            message,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "ok": True,
        "message_id": message_id,
    })


# ==========================================
# МАРШРУТЫ АДМИНИСТРАТОРА
# ==========================================

@support_bp.get("/admin/support")
@admin_required
def admin_support():
    return render_template(
        "admin_support.html",
        csrf_token=get_csrf_token(),
    )


@support_bp.get("/admin/api/support/threads")
def admin_support_threads():
    admin_api_required()

    return jsonify({
        "threads": list_support_threads()
    })


@support_bp.get(
    "/admin/api/support/<int:request_id>/messages"
)
def admin_support_messages(request_id):
    admin_api_required()

    if not thread_exists(request_id):
        return jsonify({
            "error": "Диалог не найден."
        }), 404

    return jsonify({
        "thread": get_request(request_id),
        "messages": get_messages(request_id),
    })


@support_bp.post(
    "/admin/api/support/<int:request_id>/reply"
)
def admin_support_reply(request_id):
    admin_api_required()
    check_admin_csrf()

    message = get_json_message()

    try:
        message_id = add_message(
            request_id,
            "admin",
            message,
        )
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400

    return jsonify({
        "ok": True,
        "message_id": message_id,
    })


@support_bp.post(
    "/admin/api/support/<int:request_id>/status"
)
def admin_support_status(request_id):
    admin_api_required()
    check_admin_csrf()

    if not request.is_json:
        abort(415)

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        abort(400)

    new_status = data.get("status")

    if new_status not in {
        "pending", "in_progress", "resolved", "rejected"
    }:
        return jsonify({
            "error": "Недопустимый статус."
        }), 400

    if not thread_exists(request_id):
        return jsonify({
            "error": "Диалог не найден."
        }), 404

    update_request_status(
        request_id,
        new_status,
    )

    return jsonify({"ok": True})


init_support_db()
