
import hmac
import os
import secrets

from contextlib import closing
from datetime import timedelta
from functools import wraps
from pathlib import Path

from dotenv import load_dotenv
from flask import (
    Blueprint,
    abort,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from activity import (
    fetch_statistics,
    init_activity_db,
    open_activity_db,
)
from requests import (
    ALLOWED_STATUSES,
    get_requests,
    get_requests_summary,
    update_request_status,
)
from verify import verify_chain


admin_bp = Blueprint(
    "admin",
    __name__,
    url_prefix="/admin"
)

STATUS_NAMES = {
    "pending": "Новое",
    "in_progress": "В работе",
    "resolved": "Решено",
    "rejected": "Отклонено",
}

TYPE_NAMES = {
    "complaint": "Жалоба",
    "human": "Связь с сотрудником",
}

CATEGORY_NAMES = {
    "schedule": "Расписание",
    "teachers": "Преподаватели",
    "navigation": "Навигация",
    "library": "Библиотека",
    "grades": "Оценки",
    "contacts": "Контакты",
    "regulations": "Правила",
    "exams": "Экзамены",
    "scholarships": "Стипендии",
    "education": "Обучение",
    "other": "Другое",
}

EVENT_STATUS_NAMES = {
    "answered": "Ответ найден",
    "not_found": "Данные не найдены",
    "unknown": "Не распознано",
    "needs_info": "Требуется уточнение",
    "escalated": "Передано сотруднику",
    "unavailable": "Недоступно",
    "cancelled": "Отменено",
    "error": "Ошибка",
    "processed": "Обработано",
}


def admin_required(function):
    @wraps(function)
    def wrapper(*args, **kwargs):
        if not session.get("admin_logged_in"):
            return redirect(url_for("admin.login"))

        return function(*args, **kwargs)

    return wrapper


def get_csrf_token():
    token = session.get("admin_csrf_token")

    if not token:
        token = secrets.token_hex(32)
        session["admin_csrf_token"] = token

    return token


def check_csrf_token():
    expected = session.get("admin_csrf_token", "")
    received = request.form.get("csrf_token", "")

    if (
        not expected
        or not received
        or not hmac.compare_digest(expected, received)
    ):
        abort(400, description="Неверный токен формы")


def get_recent_events(limit=30):
    init_activity_db()

    with closing(open_activity_db()) as conn:
        rows = conn.execute("""
            SELECT
                id,
                created_at,
                category,
                action,
                status,
                confidence,
                duration_ms
            FROM events
            ORDER BY id DESC
            LIMIT ?
        """, (limit,)).fetchall()

    return [dict(row) for row in rows]


@admin_bp.route("/")
@admin_required
def dashboard():
    tab = request.args.get("tab", "overview")

    allowed_tabs = {
        "overview",
        "requests",
        "chats",
        "analytics",
        "journal",
    }

    if tab not in allowed_tabs:
        tab = "overview"

    selected_status = request.args.get("status", "all")

    if (
        selected_status != "all"
        and selected_status not in ALLOWED_STATUSES
    ):
        selected_status = "all"

    if selected_status == "all":
        requests_list = get_requests(limit=500)
    else:
        requests_list = get_requests(
            status=selected_status,
            limit=500,
        )

    requests_summary = get_requests_summary()
    statistics = fetch_statistics()
    recent_events = get_recent_events()

    chain_ok, chain_count, chain_message = verify_chain()

    return render_template(
        "admin_dashboard.html",
        tab=tab,
        selected_status=selected_status,
        requests_list=requests_list,
        requests_summary=requests_summary,
        statistics=statistics,
        recent_events=recent_events,
        chain_ok=chain_ok,
        chain_count=chain_count,
        chain_message=chain_message,
        status_names=STATUS_NAMES,
        type_names=TYPE_NAMES,
        category_names=CATEGORY_NAMES,
        event_status_names=EVENT_STATUS_NAMES,
        csrf_token=get_csrf_token(),
    )


@admin_bp.post("/requests/<int:request_id>/status")
@admin_required
def change_request_status(request_id):
    check_csrf_token()

    new_status = request.form.get("status", "")

    if new_status not in ALLOWED_STATUSES:
        abort(400, description="Недопустимый статус")

    updated = update_request_status(
        request_id,
        new_status,
    )

    if not updated:
        abort(404, description="Обращение не найдено")

    return redirect(
        url_for("admin.dashboard", tab="requests")
    )


@admin_bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_logged_in"):
        return redirect(url_for("admin.dashboard"))

    error = None

    if request.method == "POST":
        check_csrf_token()

        password = request.form.get("password", "")
        stored_hash = os.getenv("ADMIN_PASSWORD_HASH", "")

        if stored_hash and check_password_hash(
            stored_hash, password
        ):
            session["admin_logged_in"] = True
            session.permanent = True
            session.pop("admin_csrf_token", None)

            return redirect(url_for("admin.dashboard"))

        error = "Неверный пароль"

    return render_template(
        "admin_login.html",
        error=error,
        csrf_token=get_csrf_token(),
    )


@admin_bp.post("/logout")
@admin_required
def logout():
    check_csrf_token()

    session.pop("admin_logged_in", None)
    session.pop("admin_csrf_token", None)

    return redirect(url_for("admin.login"))


def setup_auth(app):
    load_dotenv(
        Path(__file__).resolve().parent / ".env"
    )

    secret_key = os.getenv("FLASK_SECRET_KEY", "")

    if not secret_key:
        raise RuntimeError(
            "Добавь FLASK_SECRET_KEY в файл .env"
        )

    if not os.getenv("ADMIN_PASSWORD_HASH"):
        raise RuntimeError(
            "Добавь ADMIN_PASSWORD_HASH в файл .env"
        )

    app.config["SECRET_KEY"] = secret_key

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=(
            os.getenv("COOKIE_SECURE", "0") == "1"
        ),
        PERMANENT_SESSION_LIFETIME=timedelta(hours=8),
    )

    app.register_blueprint(admin_bp)

    app.jinja_env.globals[
        "admin_csrf_token"
    ] = get_csrf_token
