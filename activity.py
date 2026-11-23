
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parent / "data"
ACTIVITY_DB = DATA_DIR / "activity.db"
REQUESTS_DB = DATA_DIR / "requests.db"

STATUSES = {
    "answered",
    "not_found",
    "unknown",
    "needs_info",
    "escalated",
    "unavailable",
    "cancelled",
    "error",
    "processed"
}


def init_activity_db():
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(ACTIVITY_DB)) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                category TEXT NOT NULL,
                action TEXT NOT NULL,
                status TEXT NOT NULL,
                confidence REAL,
                duration_ms REAL
            )
        """)

        # Обновление старой таблицы без удаления событий
        columns = {
            row[1]
            for row in conn.execute("PRAGMA table_info(events)")
        }

        if "confidence" not in columns:
            conn.execute(
                "ALTER TABLE events ADD COLUMN confidence REAL"
            )

        if "duration_ms" not in columns:
            conn.execute(
                "ALTER TABLE events ADD COLUMN duration_ms REAL"
            )

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_events_date
            ON events(created_at)
        """)

        conn.commit()


def log_event(
    category,
    action,
    status,
    confidence=None,
    duration_ms=None
):
    if status not in STATUSES:
        raise ValueError("Неизвестный статус события")

    # Не допускаем записи произвольного текста пользователя
    allowed_categories = {
        "schedule", "teachers", "navigation",
        "library", "grades", "contacts",
        "regulations", "exams", "scholarships",
        "education", "other"
    }

    allowed_actions = {
        "get_group_schedule",
        "get_teacher_schedule",
        "get_buildings",
        "find_classroom",
        "find_teacher",
        "find_department",
        "get_exam_schedule",
        "question",
        "complaint",
        "human",
        "request",
        "followup",
        "unknown"
    }

    if category not in allowed_categories:
        category = "other"

    if action not in allowed_actions:
        action = "question"

    if confidence is not None:
        confidence = float(confidence)
        confidence = max(0.0, min(1.0, confidence))

    if duration_ms is not None:
        duration_ms = max(0.0, float(duration_ms))

    init_activity_db()

    created_at = datetime.now(
        timezone.utc
    ).isoformat(timespec="seconds")

    with closing(sqlite3.connect(ACTIVITY_DB)) as conn:
        conn.execute("""
            INSERT INTO events (
                created_at,
                category,
                action,
                status,
                confidence,
                duration_ms
            )
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            created_at,
            category,
            action,
            status,
            confidence,
            duration_ms
        ))

        conn.commit()


def fetch_statistics():
    init_activity_db()

    since = (
        datetime.now(timezone.utc)
        - timedelta(days=7)
    ).isoformat(timespec="seconds")

    with closing(sqlite3.connect(ACTIVITY_DB)) as conn:
        conn.row_factory = sqlite3.Row

        total = conn.execute(
            "SELECT COUNT(*) FROM events"
        ).fetchone()[0]

        recent = conn.execute("""
            SELECT COUNT(*)
            FROM events
            WHERE created_at >= ?
        """, (since,)).fetchone()[0]

        status_rows = conn.execute("""
            SELECT status, COUNT(*) AS count
            FROM events
            GROUP BY status
        """).fetchall()

        categories = conn.execute("""
            SELECT category, COUNT(*) AS count
            FROM events
            GROUP BY category
            ORDER BY count DESC, category
        """).fetchall()

        actions = conn.execute("""
            SELECT action, COUNT(*) AS count
            FROM events
            GROUP BY action
            ORDER BY count DESC, action
        """).fetchall()

        averages = conn.execute("""
            SELECT
                AVG(confidence) AS avg_confidence,
                COUNT(confidence) AS confidence_count,
                AVG(duration_ms) AS avg_duration
            FROM events
            WHERE status != 'processed'
        """).fetchone()

    return {
        "total": total,
        "recent": recent,
        "statuses": {
            row["status"]: row["count"]
            for row in status_rows
        },
        "categories": [dict(row) for row in categories],
        "actions": [dict(row) for row in actions],
        "avg_confidence": averages["avg_confidence"],
        "confidence_count": averages["confidence_count"],
        "avg_duration": averages["avg_duration"]
    }


def fetch_requests_statistics():
    if not REQUESTS_DB.is_file():
        return {
            "total": 0,
            "pending": 0,
            "by_type": []
        }

    with closing(sqlite3.connect(
        REQUESTS_DB.as_uri() + "?mode=ro",
        uri=True
    )) as conn:
        conn.row_factory = sqlite3.Row

        total = conn.execute(
            "SELECT COUNT(*) FROM requests"
        ).fetchone()[0]

        pending = conn.execute("""
            SELECT COUNT(*)
            FROM requests
            WHERE status = 'pending'
        """).fetchone()[0]

        by_type = conn.execute("""
            SELECT request_type, COUNT(*) AS count
            FROM requests
            GROUP BY request_type
            ORDER BY count DESC
        """).fetchall()

    return {
        "total": total,
        "pending": pending,
        "by_type": [dict(row) for row in by_type]
    }


def generate_report():
    stats = fetch_statistics()
    requests = fetch_requests_statistics()

    statuses = stats["statuses"]

    answered = statuses.get("answered", 0)
    not_found = statuses.get("not_found", 0)
    unknown = statuses.get("unknown", 0)
    needs_info = statuses.get("needs_info", 0)
    escalated = statuses.get("escalated", 0)
    unavailable = statuses.get("unavailable", 0)
    cancelled = statuses.get("cancelled", 0)
    errors = statuses.get("error", 0)
    legacy = statuses.get("processed", 0)

    measured = stats["total"] - legacy

    answer_rate = (
        answered / measured * 100
        if measured else 0
    )

    confidence = stats["avg_confidence"]
    duration = stats["avg_duration"]

    confidence_text = (
        f"{confidence:.3f}"
        if confidence is not None else "Нет данных"
    )

    duration_text = (
        f"{duration:.1f} мс"
        if duration is not None else "Нет данных"
    )

    lines = [
        "=" * 48,
        "AI ASSISTANT | АНАЛИТИЧЕСКИЙ ОТЧЁТ",
        "=" * 48,
        "",
        "ОБЩАЯ СТАТИСТИКА",
        f"Всего зарегистрировано:     {stats['total']}",
        f"За последние 7 дней:        {stats['recent']}",
        f"С новыми статусами:          {measured}",
        f"Старых событий:              {legacy}",
        "",
        "КАЧЕСТВО ОБРАБОТКИ",
        f"Ответ найден:                {answered}",
        f"Данные не найдены:           {not_found}",
        f"Вопрос не распознан:         {unknown}",
        f"Требуется уточнение:         {needs_info}",
        f"Обращение зарегистрировано:  {escalated}",
        f"Функция недоступна:          {unavailable}",
        f"Отменено пользователем:      {cancelled}",
        f"Технические ошибки:          {errors}",
        "",
        f"Доля найденных ответов:      {answer_rate:.1f}%",
        f"Средняя уверенность:         {confidence_text}",
        f"Среднее время обработки:     {duration_text}",
        "",
        "КАТЕГОРИИ ОБРАЩЕНИЙ"
    ]

    if stats["categories"]:
        for row in stats["categories"]:
            lines.append(
                f"  {row['category']}: {row['count']}"
            )
    else:
        lines.append("  Нет данных")

    lines.extend([
        "",
        "ВЫПОЛНЕННЫЕ ДЕЙСТВИЯ"
    ])

    if stats["actions"]:
        for row in stats["actions"]:
            lines.append(
                f"  {row['action']}: {row['count']}"
            )
    else:
        lines.append("  Нет данных")

    lines.extend([
        "",
        "ЗАРЕГИСТРИРОВАННЫЕ ЗАЯВКИ",
        f"Всего:                       {requests['total']}",
        f"Ожидают рассмотрения:        {requests['pending']}"
    ])

    for row in requests["by_type"]:
        lines.append(
            f"  {row['request_type']}: {row['count']}"
        )

    lines.extend([
        "",
        "ПРИМЕЧАНИЯ",
        "Старые события processed не оцениваются",
        "по качеству, так как результат неизвестен.",
        "Уверенность не является вероятностью",
        "правильного ответа.",
        "Время включает пользовательские уточнения.",
        "=" * 48
    ])

    return "\n".join(lines)
