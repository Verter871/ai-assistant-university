
import sqlite3
import tempfile
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import activity
from verify import verify_chain


class TestHashChain(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.db_path = (
            Path(self.temp_dir.name) / "activity.db"
        )

        patcher = patch.object(
            activity,
            "ACTIVITY_DB",
            self.db_path
        )

        patcher.start()
        self.addCleanup(patcher.stop)

        activity.init_activity_db()

    def test_empty_chain(self):
        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertTrue(ok)
        self.assertEqual(count, 0)

    def test_one_event(self):
        activity.log_event(
            "schedule",
            "get_group_schedule",
            "answered"
        )

        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertTrue(ok)
        self.assertEqual(count, 1)

    def test_three_events(self):
        activity.log_event(
            "schedule",
            "get_group_schedule",
            "answered"
        )

        activity.log_event(
            "navigation",
            "find_classroom",
            "not_found"
        )

        activity.log_event(
            "other",
            "complaint",
            "escalated"
        )

        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertTrue(ok)
        self.assertEqual(count, 3)

    def test_hash_links(self):
        for i in range(3):
            activity.log_event(
                "schedule",
                "get_group_schedule",
                "answered"
            )

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            rows = conn.execute("""
                SELECT prev_hash, hash
                FROM events
                ORDER BY id
            """).fetchall()

        self.assertEqual(
            rows[0][0],
            activity.FIRST_HASH
        )

        self.assertEqual(
            rows[1][0],
            rows[0][1]
        )

        self.assertEqual(
            rows[2][0],
            rows[1][1]
        )

    def test_changed_status(self):
        activity.log_event(
            "schedule",
            "get_group_schedule",
            "answered"
        )

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            with conn:
                conn.execute("""
                    UPDATE events
                    SET status = 'error'
                    WHERE id = 1
                """)

        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertFalse(ok)
        self.assertIn("№1", message)

    def test_changed_category(self):
        activity.log_event(
            "schedule",
            "get_group_schedule",
            "answered"
        )

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            with conn:
                conn.execute("""
                    UPDATE events
                    SET category = 'other'
                    WHERE id = 1
                """)

        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertFalse(ok)

    def test_broken_previous_hash(self):
        activity.log_event(
            "schedule",
            "get_group_schedule",
            "answered"
        )

        activity.log_event(
            "library",
            "question",
            "answered"
        )

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            with conn:
                conn.execute("""
                    UPDATE events
                    SET prev_hash = ?
                    WHERE id = 2
                """, ("f" * 64,))

        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertFalse(ok)
        self.assertIn("№2", message)

    def test_old_events_migration(self):
        # Создаём старую таблицу без хешей.
        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            with conn:
                conn.execute("""
                    DROP TABLE events
                """)

                conn.execute("""
                    CREATE TABLE events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        created_at TEXT NOT NULL,
                        category TEXT NOT NULL,
                        action TEXT NOT NULL,
                        status TEXT NOT NULL,
                        confidence REAL,
                        duration_ms REAL
                    )
                """)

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
                    "2026-11-24T10:00:00+00:00",
                    "schedule",
                    "get_group_schedule",
                    "answered",
                    0.9,
                    12.5
                ))

        activity.init_activity_db()

        ok, count, message = verify_chain(
            self.db_path
        )

        self.assertTrue(ok)
        self.assertEqual(count, 1)

    def test_repeated_initialization(self):
        activity.log_event(
            "schedule",
            "get_group_schedule",
            "answered"
        )

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            before = conn.execute("""
                SELECT hash
                FROM events
                WHERE id = 1
            """).fetchone()[0]

        activity.init_activity_db()

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            after = conn.execute("""
                SELECT hash
                FROM events
                WHERE id = 1
            """).fetchone()[0]

        self.assertEqual(before, after)

    def test_transaction_rollback(self):
        # Проверяем, что при ошибке вычисления
        # хеша событие не сохранится.
        with patch.object(
            activity,
            "calculate_hash",
            side_effect=RuntimeError("Ошибка хеша")
        ):
            with self.assertRaises(RuntimeError):
                activity.log_event(
                    "schedule",
                    "get_group_schedule",
                    "answered"
                )

        with closing(
            sqlite3.connect(self.db_path)
        ) as conn:
            count = conn.execute("""
                SELECT COUNT(*)
                FROM events
            """).fetchone()[0]

        self.assertEqual(count, 0)


if __name__ == "__main__":
    unittest.main()
