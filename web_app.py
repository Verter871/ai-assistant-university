
import secrets
import threading

from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    session,
)

import sqlite3

from database import fetch_all
from agent import Agent
from student_profile import setup_student_profiles, current_student_profile
from auth import setup_auth
from requests import get_requests
from support_chat import (
    attach_request_to_student,
    get_session_request,
    support_bp,
)


BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)

app.config.update(
    MAX_CONTENT_LENGTH=16 * 1024
)

setup_auth(app)
setup_student_profiles(app)
app.register_blueprint(support_bp)


agents = {}
agents_lock = threading.RLock()


def get_agent():
    session_id = session.get("session_id")

    if not session_id:
        session_id = secrets.token_urlsafe(32)
        session["session_id"] = session_id

    with agents_lock:
        if session_id not in agents:
            agents[session_id] = Agent()

        return agents[session_id]


@app.get("/")
def index():
    try:
        ui_teachers = fetch_all(
            "SELECT full_name FROM teachers ORDER BY id LIMIT 100"
        )
    except (OSError, sqlite3.Error):
        app.logger.warning("Teacher directory is unavailable")
        ui_teachers = []
    return render_template("index.html", ui_teachers=ui_teachers)


@app.post("/api/chat")
def chat():
    if not request.is_json:
        return jsonify({
            "error": "Ожидается JSON."
        }), 415

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Неверный формат запроса."
        }), 400

    message = data.get("message")

    if not isinstance(message, str):
        return jsonify({
            "error": "Сообщение должно быть строкой."
        }), 400

    message = message.strip()

    if not message:
        return jsonify({
            "error": "Введите вопрос."
        }), 400

    if len(message) > 2000:
        return jsonify({
            "error": (
                "Максимальная длина сообщения: "
                "2000 символов."
            )
        }), 400

    agent = get_agent()

    with agents_lock:
        # Запоминаем последнее обращение до ответа ИИ.
        before = get_requests(limit=1)
        before_id = before[0]["id"] if before else 0

        try:
            profile_group = current_student_profile().get("group_name") or None
        except (OSError, sqlite3.Error):
            profile_group = None
        answer = agent.handle(message, default_group=profile_group)
        outcome = agent.last_result or {}

        if outcome.get("status") == "escalated":
            after = get_requests(limit=1)

            if after:
                newest = after[0]

                # Связываем только новое обращение,
                # созданное этим запросом.
                if (
                    newest["id"] > before_id
                    and newest["id"] == outcome.get("request_id")
                    and newest["request_type"]
                    in {"human", "complaint"}
                    and newest["description"] == outcome.get("request_description")
                ):
                    try:
                        attach_request_to_student(
                            newest["id"],
                            newest["description"],
                        )
                    except ValueError:
                        # Само обращение уже зарегистрировано.
                        # Его можно увидеть в админке.
                        pass

    return jsonify({
        "answer": answer,
        "status": outcome.get("status", "unknown"),
        "support_active": bool(
            get_session_request()
        ),
    })


@app.post("/api/reset")
def reset_chat():
    agent = get_agent()

    with agents_lock:
        agent.reset()

    return jsonify({
        "ok": True,
        "message": "Контекст диалога очищен."
    })


if __name__ == "__main__":
    print("=" * 50)
    print("AI ASSISTANT | WEB")
    print("=" * 50)

    print("Студенческий чат:")
    print("http://127.0.0.1:5000")

    print()
    print("Административная панель:")
    print("http://127.0.0.1:5000/admin/")

    print()
    print("Чаты сотрудников:")
    print("http://127.0.0.1:5000/admin/support")

    print()
    print("Для остановки нажми Ctrl+C.")

    app.run(
        host="0.0.0.0",
        port=5000,
        debug=False
    )
