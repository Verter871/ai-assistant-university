
import sqlite3

from contextlib import closing

from activity import (
    ACTIVITY_DB,
    FIRST_HASH,
    calculate_hash
)


def verify_chain(db_path=ACTIVITY_DB):
    if not db_path.is_file():
        return False, 0, "Файл базы данных не найден."

    with closing(sqlite3.connect(db_path)) as conn:
        conn.row_factory = sqlite3.Row

        # Проверяем наличие основной таблицы.
        table = conn.execute("""
            SELECT name
            FROM sqlite_master
            WHERE type = 'table'
              AND name = 'events'
        """).fetchone()

        if table is None:
            return False, 0, "Таблица events не найдена."

        columns = {
            row["name"]
            for row in conn.execute(
                "PRAGMA table_info(events)"
            )
        }

        required = {
            "id",
            "created_at",
            "category",
            "action",
            "status",
            "confidence",
            "duration_ms",
            "prev_hash",
            "hash"
        }

        if not required.issubset(columns):
            return (
                False,
                0,
                "В таблице отсутствуют нужные столбцы."
            )

        rows = conn.execute("""
            SELECT
                id,
                created_at,
                category,
                action,
                status,
                confidence,
                duration_ms,
                prev_hash,
                hash
            FROM events
            ORDER BY id
        """).fetchall()

        prev_hash = FIRST_HASH
        checked = 0

        for row in rows:
            event_id = row["id"]

            if row["prev_hash"] != prev_hash:
                return (
                    False,
                    checked,
                    f"Ошибка связи у записи №{event_id}"
                )

            expected_hash = calculate_hash(
                row["id"],
                row["created_at"],
                row["category"],
                row["action"],
                row["status"],
                row["confidence"],
                row["duration_ms"],
                row["prev_hash"]
            )

            if row["hash"] != expected_hash:
                return (
                    False,
                    checked,
                    f"Хеш записи №{event_id} не совпадает"
                )

            prev_hash = row["hash"]
            checked += 1

        return (
            True,
            checked,
            "Целостность журнала подтверждена."
        )


if __name__ == "__main__":
    try:
        ok, count, message = verify_chain()

        print("=" * 45)
        print("ПРОВЕРКА ЖУРНАЛА СОБЫТИЙ")
        print("=" * 45)

        print(message)
        print("Проверено записей:", count)

        if ok:
            print("Статус: OK")
        else:
            print("Статус: ERROR")
            raise SystemExit(1)

    except (sqlite3.Error, ValueError, TypeError) as error:
        print("Ошибка проверки:", error)
        raise SystemExit(1)
