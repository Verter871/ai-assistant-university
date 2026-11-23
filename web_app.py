
import os
import secrets
import threading
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Flask,
    jsonify,
    render_template,
    request,
    session
)

from agent import Agent


BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

app = Flask(__name__)

app.config.update(
    SECRET_KEY=(
        os.getenv("FLASK_SECRET_KEY")
        or secrets.token_hex(32)
    ),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=16 * 1024
)

# Отдельные диалоги для разных браузерных сессий.
# Пока контекст хранится только в памяти сервера.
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
    return render_template("index.html")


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
            "error": "Максимальная длина сообщения: 2000 символов."
        }), 400

    agent = get_agent()

    with agents_lock:
        answer = agent.handle(message)
        outcome = agent.last_result or {}

    return jsonify({
        "answer": answer,
        "status": outcome.get("status", "unknown")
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
    print("Открой http://127.0.0.1:5000")
    print("Для остановки нажми Ctrl+C.")

    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False
    )
