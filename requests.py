
import sqlite3

from contextlib import contextmanager
from datetime import datetime
from pathlib import Path


# ==========================================
# НАСТРОЙКИ
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "data" / "requests.db"

ALLOWED_TYPES = {
    "complaint",
    "human"
}

ALLOWED_STATUSES = {
    "pending",
    "in_progress",
    "resolved",
    "rejected"
}


# ==========================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==========================================

def now():
    """
    Возвращает текущую дату и время
    в формате ISO 8601.
    """
    return datetime.now().isoformat(
        timespec="seconds"
    )


@contextmanager
def connect():
    """
    Открывает соединение с базой данных.

    Автоматически:
    - подтверждает успешную транзакцию;
    - откатывает транзакцию при ошибке;
    - закрывает соединение после работы.
    """

    DB_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    connection = sqlite3.connect(
        DB_PATH,
        timeout=10
    )

    try:
        connection.row_factory = sqlite3.Row

        connection.execute(
            "PRAGMA busy_timeout = 10000"
        )

        with connection:
            yield connection

    finally:
        connection.close()


# ==========================================
# ИНИЦИАЛИЗАЦИЯ БАЗЫ ДАННЫХ
# ==========================================

def init_requests_db():
    """
    Создаёт таблицу обращений.

    Если таблица уже существует,
    добавляет недостающие столбцы.

    Существующие обращения сохраняются.
    """

    with connect() as connection:

        connection.execute("""
            CREATE TABLE IF NOT EXISTS requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at TEXT NOT NULL
            )
        """)

        # Получаем список существующих столбцов.
        columns = {
            row["name"]
            for row in connection.execute(
                "PRAGMA table_info(requests)"
            )
        }

        # Добавляем описание обращения.
        if "description" not in columns:
            connection.execute("""
                ALTER TABLE requests
                ADD COLUMN description TEXT NOT NULL
                DEFAULT ''
            """)

        # Добавляем время последнего изменения.
        if "updated_at" not in columns:
            connection.execute("""
                ALTER TABLE requests
                ADD COLUMN updated_at TEXT
            """)

        # У старых обращений дата изменения
        # первоначально совпадает с датой создания.
        connection.execute("""
            UPDATE requests
            SET updated_at = created_at
            WHERE updated_at IS NULL
        """)

        # Индекс для ускорения поиска по статусу.
        connection.execute("""
            CREATE INDEX IF NOT EXISTS
            idx_requests_status
            ON requests(status)
        """)


# ==========================================
# РЕГИСТРАЦИЯ ОБРАЩЕНИЯ
# ==========================================

def register_request(
    request_type,
    description=""
):
    """
    Регистрирует новое обращение.

    Параметры:
        request_type:
            complaint - жалоба
            human - обращение к сотруднику

        description:
            текст обращения

    Возвращает:
        ID созданного обращения.

    Поддерживает старый вызов:
        register_request("complaint")
    """

    if request_type not in ALLOWED_TYPES:
        raise ValueError(
            "Недопустимый тип обращения."
        )

    if not isinstance(description, str):
        raise ValueError(
            "Описание должно быть строкой."
        )

    description = description.strip()

    if len(description) > 2000:
        raise ValueError(
            "Описание не должно превышать "
            "2000 символов."
        )

    timestamp = now()

    with connect() as connection:

        cursor = connection.execute("""
            INSERT INTO requests (
                request_type,
                description,
                status,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?)
        """, (
            request_type,
            description,
            "pending",
            timestamp,
            timestamp
        ))

        request_id = cursor.lastrowid

    return request_id


# ==========================================
# ПОЛУЧЕНИЕ ОБРАЩЕНИЯ ПО НОМЕРУ
# ==========================================

def get_request(request_id):
    """
    Возвращает обращение по его ID.

    Если обращение не найдено,
    возвращает None.
    """

    with connect() as connection:

        row = connection.execute("""
            SELECT
                id,
                request_type,
                description,
                status,
                created_at,
                updated_at
            FROM requests
            WHERE id = ?
        """, (
            request_id,
        )).fetchone()

        if row is None:
            return None

        return dict(row)


# ==========================================
# ПОЛУЧЕНИЕ СПИСКА ОБРАЩЕНИЙ
# ==========================================

def get_requests(
    status=None,
    limit=100
):
    """
    Возвращает список обращений.

    status:
        None - все обращения
        pending - ожидающие
        in_progress - в работе
        resolved - решённые
        rejected - отклонённые

    limit:
        максимальное количество записей.
    """

    if status is not None:
        if status not in ALLOWED_STATUSES:
            raise ValueError(
                "Неизвестный статус обращения."
            )

    if (
        not isinstance(limit, int)
        or isinstance(limit, bool)
        or not 1 <= limit <= 500
    ):
        raise ValueError(
            "Лимит должен быть от 1 до 500."
        )

    with connect() as connection:

        if status is None:

            rows = connection.execute("""
                SELECT
                    id,
                    request_type,
                    description,
                    status,
                    created_at,
                    updated_at
                FROM requests
                ORDER BY id DESC
                LIMIT ?
            """, (
                limit,
            )).fetchall()

        else:

            rows = connection.execute("""
                SELECT
                    id,
                    request_type,
                    description,
                    status,
                    created_at,
                    updated_at
                FROM requests
                WHERE status = ?
                ORDER BY id DESC
                LIMIT ?
            """, (
                status,
                limit
            )).fetchall()

        return [
            dict(row)
            for row in rows
        ]


# ==========================================
# ИЗМЕНЕНИЕ СТАТУСА
# ==========================================

def update_request_status(
    request_id,
    new_status
):
    """
    Изменяет статус обращения.

    Возвращает:
        True - обращение найдено;
        False - обращение не найдено.
    """

    if new_status not in ALLOWED_STATUSES:
        raise ValueError(
            "Недопустимый статус обращения."
        )

    with connect() as connection:

        cursor = connection.execute("""
            UPDATE requests
            SET
                status = ?,
                updated_at = ?
            WHERE id = ?
        """, (
            new_status,
            now(),
            request_id
        ))

        updated = cursor.rowcount > 0

    return updated


# ==========================================
# СТАТИСТИКА ОБРАЩЕНИЙ
# ==========================================

def get_requests_summary():
    """
    Возвращает количество обращений
    по каждому статусу и общее количество.
    """

    summary = {
        "pending": 0,
        "in_progress": 0,
        "resolved": 0,
        "rejected": 0
    }

    with connect() as connection:

        rows = connection.execute("""
            SELECT
                status,
                COUNT(*) AS total
            FROM requests
            GROUP BY status
        """).fetchall()

    total = 0

    for row in rows:
        status = row["status"]
        count = row["total"]

        summary[status] = count
        total += count

    summary["total"] = total

    return summary


# ==========================================
# ПОДГОТОВКА ПРИ ИМПОРТЕ
# ==========================================

init_requests_db()
