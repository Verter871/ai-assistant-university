
import sqlite3
from contextlib import closing
from pathlib import Path

DB_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "university.db"
)


def connect():
    """Подключение к существующей базе только для чтения."""
    if not DB_PATH.is_file():
        raise FileNotFoundError(
            f"Не найдена база данных: {DB_PATH}"
        )

    conn = sqlite3.connect(
        DB_PATH.as_uri() + "?mode=ro",
        uri=True
    )
    conn.row_factory = sqlite3.Row
    return conn


def fetch_all(query, params=()):
    """Выполнить SELECT и вернуть список словарей."""
    with closing(connect()) as conn:
        cursor = conn.execute(query, params)
        return [dict(row) for row in cursor.fetchall()]


def validate_day(weekday, week_type):
    """Проверить номер дня и тип учебной недели."""
    weekday = int(weekday)
    week_type = int(week_type)

    if not 1 <= weekday <= 7:
        raise ValueError("День недели должен быть от 1 до 7")

    if week_type not in (1, 2):
        raise ValueError("Тип недели должен быть 1 или 2")

    return weekday, week_type


# ========================================
# РАСПИСАНИЕ ГРУПП
# ========================================

def get_group_schedule(
    group_name,
    weekday,
    week_type=1
):
    weekday, week_type = validate_day(
        weekday, week_type
    )

    query = """
        SELECT
            group_name,
            weekday,
            week_type,
            start_time,
            subject,
            teacher_name,
            classroom
        FROM lessons
        WHERE group_name = ?
          AND weekday = ?
          AND week_type = ?
        ORDER BY start_time
    """

    return fetch_all(
        query,
        (group_name.strip(), weekday, week_type)
    )


# ========================================
# РАСПИСАНИЕ ПРЕПОДАВАТЕЛЕЙ
# ========================================

def get_teacher_schedule(
    teacher_name,
    weekday,
    week_type=1
):
    weekday, week_type = validate_day(
        weekday, week_type
    )

    query = """
        SELECT
            teacher_name,
            weekday,
            week_type,
            start_time,
            subject,
            group_name,
            classroom
        FROM lessons
        WHERE teacher_name LIKE ? ESCAPE '\\'
          AND weekday = ?
          AND week_type = ?
        ORDER BY start_time
    """

    return fetch_all(
        query,
        (f"%{escape_like(teacher_name.strip())}%", weekday, week_type)
    )


# ========================================
# КОРПУСА
# ========================================

def get_buildings():
    query = """
        SELECT
            id,
            code,
            name,
            address,
            description
        FROM buildings
        ORDER BY id
    """

    return fetch_all(query)


# ========================================
# АУДИТОРИИ И МАРШРУТЫ
# ========================================

def find_classroom(room_number):
    query = """
        SELECT
            c.room_number,
            c.floor,
            c.directions,
            b.name AS building,
            b.address AS building_address
        FROM classrooms AS c
        JOIN buildings AS b
          ON c.building_id = b.id
        WHERE c.room_number = ?
        ORDER BY b.name
    """

    return fetch_all(query, (str(room_number).strip(),))


# ========================================
# ПРЕПОДАВАТЕЛИ И КОНТАКТЫ
# ========================================

def find_teacher(teacher_name):
    query = """
        SELECT
            t.full_name,
            t.department,
            t.email,
            t.office,
            t.consultation_hours,
            b.name AS building
        FROM teachers AS t
        LEFT JOIN buildings AS b
            ON b.code = 'C'
        WHERE t.full_name LIKE ? ESCAPE '\\'
        ORDER BY t.full_name
    """

    return fetch_all(
        query,
        (f"%{escape_like(teacher_name.strip())}%",)
    )
# ========================================
# ДЕКАНАТЫ И ПОДРАЗДЕЛЕНИЯ
# ========================================

def find_department(department_name):
    query = """
        SELECT
            d.name,
            d.head_name,
            d.office,
            d.working_hours,
            d.email,
            b.name AS building,
            b.address AS building_address
        FROM departments AS d
        LEFT JOIN buildings AS b
          ON d.building_id = b.id
        WHERE d.name LIKE ? ESCAPE '\\'
           OR d.head_name LIKE ? ESCAPE '\\'
        ORDER BY d.name
    """

    term = f"%{escape_like(department_name.strip())}%"
    return fetch_all(query, (term, term))


# ========================================
# ЭКЗАМЕНЫ И ЗАЧЕТЫ
# ========================================

def get_exam_schedule(group_name):
    query = """
        SELECT
            group_name,
            exam_date,
            start_time,
            subject,
            exam_type,
            classroom,
            teacher_name
        FROM exams
        WHERE group_name = ?
        ORDER BY exam_date, start_time
    """

    return fetch_all(query, (group_name.strip(),))


# ========================================
# РАЗРЕШЁННЫЕ ДЕЙСТВИЯ
# ========================================

ACTIONS = {
    "get_group_schedule": get_group_schedule,
    "get_teacher_schedule": get_teacher_schedule,
    "get_buildings": get_buildings,
    "find_classroom": find_classroom,
    "find_teacher": find_teacher,
    "find_department": find_department,
    "get_exam_schedule": get_exam_schedule,
}


def execute_action(action, **params):
    """Запустить только зарегистрированное действие."""
    if action not in ACTIONS:
        raise ValueError(
            f"Неизвестное действие: {action}"
        )

    return ACTIONS[action](**params)


def escape_like(value):
    """Escape SQLite LIKE metacharacters in a literal search term."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
