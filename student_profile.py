"""Browser-bound student profiles. No password authentication or identity verification."""
import hmac
import re
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path

from flask import Blueprint, current_app, jsonify, request, session
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

from database import fetch_all

profile_bp = Blueprint("student_profile", __name__, url_prefix="/api/profile")
FIELDS = ("full_name", "group_name", "email", "student_id", "library_id", "pass_id")
LIMITS = {"full_name": 120, "group_name": 40, "email": 254,
          "student_id": 40, "library_id": 40, "pass_id": 40}
COOKIE_NAME = "magic_student_profile"
COOKIE_AGE = 30 * 24 * 60 * 60


def empty_profile():
    return dict.fromkeys(FIELDS, "")


class ProfileStore:
    def __init__(self, path):
        self.path = str(path)

    def connect(self):
        uri = self.path.startswith("file:")
        if not uri:
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.path, uri=uri, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("""
            CREATE TABLE IF NOT EXISTS student_profiles (
                profile_key TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                group_name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                student_id TEXT NOT NULL DEFAULT '',
                library_id TEXT NOT NULL DEFAULT '',
                pass_id TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
        """)
        return conn

    def read(self, key):
        if not key:
            return empty_profile()
        with closing(self.connect()) as conn:
            row = conn.execute(
                "SELECT full_name, group_name, email, student_id, library_id, pass_id "
                "FROM student_profiles WHERE profile_key = ?", (key,)
            ).fetchone()
        return dict(row) if row else empty_profile()

    def save(self, key, profile):
        columns = ", ".join(FIELDS)
        updates = ", ".join(f"{field}=excluded.{field}" for field in FIELDS)
        with closing(self.connect()) as conn, conn:
            conn.execute(
                f"INSERT INTO student_profiles (profile_key, {columns}) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                f"ON CONFLICT(profile_key) DO UPDATE SET {updates}, "
                "updated_at=CURRENT_TIMESTAMP",
                (key, *(profile[field] for field in FIELDS)),
            )
        return profile.copy()

    def delete(self, key):
        if not key:
            return
        with closing(self.connect()) as conn, conn:
            conn.execute("DELETE FROM student_profiles WHERE profile_key = ?", (key,))


def _serializer():
    return URLSafeTimedSerializer(current_app.secret_key, salt="student-profile-v1")


def _profile_key():
    cookie = request.cookies.get(COOKIE_NAME)
    if not cookie:
        return None
    try:
        key = _serializer().loads(cookie, max_age=COOKIE_AGE)
    except (BadSignature, SignatureExpired):
        return None
    if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,64}", key):
        return None
    return key


def current_student_profile():
    return current_app.extensions["student_profiles"].read(_profile_key())


def _groups():
    rows = fetch_all(
        "SELECT DISTINCT group_name FROM lessons "
        "UNION SELECT DISTINCT group_name FROM exams ORDER BY group_name"
    )
    return [row["group_name"] for row in rows if row["group_name"]]


def _csrf_token():
    if "student_profile_csrf" not in session:
        session["student_profile_csrf"] = secrets.token_urlsafe(32)
    return session["student_profile_csrf"]


def _check_csrf():
    expected = session.get("student_profile_csrf")
    provided = request.headers.get("X-CSRF-Token", "")
    return isinstance(expected, str) and hmac.compare_digest(expected.encode("utf-8"), provided.encode("utf-8"))


def _response(data, status=200):
    response = jsonify(data)
    response.status_code = status
    response.headers["Cache-Control"] = "no-store"
    return response


def validate_profile(data, groups):
    if not isinstance(data, dict):
        raise ValueError("Ожидается объект с данными профиля.")
    if set(data) - set(FIELDS):
        raise ValueError("В профиле есть неизвестные поля.")
    result = empty_profile()
    for field in FIELDS:
        value = data.get(field, "")
        if not isinstance(value, str):
            raise ValueError("Все поля профиля должны быть текстом.")
        value = " ".join(value.split())
        if len(value) > LIMITS[field] or any(ord(char) < 32 for char in value):
            raise ValueError("Одно из полей слишком длинное или содержит недопустимые символы.")
        result[field] = value
    if not result["full_name"]:
        raise ValueError("Укажи имя и фамилию.")
    group = result["group_name"].upper()
    group = re.sub(r"[\u2010-\u2015\u2212]", "-", group)
    canonical = {item.upper(): item for item in groups}
    if group not in canonical:
        raise ValueError("Выбери группу из существующего расписания.")
    result["group_name"] = canonical[group]
    email = result["email"]
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("Проверь адрес электронной почты.")
    return result


@profile_bp.get("")
def get_profile():
    return _response({
        "profile": current_student_profile(),
        "groups": _groups(),
        "csrf_token": _csrf_token(),
    })


@profile_bp.put("")
def save_profile():
    if not _check_csrf():
        return _response({"error": "Сессия формы устарела. Открой профиль заново."}, 403)
    if not request.is_json:
        return _response({"error": "Ожидается JSON."}, 415)
    try:
        profile = validate_profile(request.get_json(silent=True), _groups())
    except ValueError as error:
        return _response({"error": str(error)}, 400)
    key = _profile_key() or secrets.token_urlsafe(32)
    saved = current_app.extensions["student_profiles"].save(key, profile)
    response = _response({"profile": saved})
    response.set_cookie(
        COOKIE_NAME, _serializer().dumps(key), max_age=COOKIE_AGE,
        httponly=True, secure=current_app.config.get("SESSION_COOKIE_SECURE", False),
        samesite="Lax", path="/",
    )
    return response


@profile_bp.delete("")
def clear_profile():
    if not _check_csrf():
        return _response({"error": "Сессия формы устарела. Открой профиль заново."}, 403)
    current_app.extensions["student_profiles"].delete(_profile_key())
    response = _response({"profile": empty_profile()})
    response.delete_cookie(
        COOKIE_NAME, path="/", httponly=True, samesite="Lax",
        secure=current_app.config.get("SESSION_COOKIE_SECURE", False),
    )
    return response


@profile_bp.errorhandler(sqlite3.Error)
@profile_bp.errorhandler(OSError)
def database_error(error):
    current_app.logger.error("Student profile database is unavailable: %s", type(error).__name__)
    return _response({"error": "Не удалось открыть профиль. Попробуй ещё раз."}, 503)


def setup_student_profiles(app):
    path = app.config.get("STUDENT_PROFILE_DB", Path(app.root_path) / "data" / "student_profiles.db")
    app.extensions["student_profiles"] = ProfileStore(path)
    app.register_blueprint(profile_bp)
