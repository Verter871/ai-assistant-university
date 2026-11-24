
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests as request_store


class TestRequests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.addCleanup(self.temp_dir.cleanup)

        temp_db = (
            Path(self.temp_dir.name) / "requests.db"
        )

        patcher = patch.object(
            request_store,
            "DB_PATH",
            temp_db
        )

        patcher.start()
        self.addCleanup(patcher.stop)

        request_store.init_requests_db()

    def test_register_complaint(self):
        request_id = request_store.register_request(
            "complaint",
            "Не работает расписание."
        )

        record = request_store.get_request(request_id)

        self.assertEqual(
            record["request_type"],
            "complaint"
        )

        self.assertEqual(
            record["description"],
            "Не работает расписание."
        )

        self.assertEqual(
            record["status"],
            "pending"
        )

    def test_register_human_request(self):
        request_id = request_store.register_request(
            "human",
            "Нужна помощь сотрудника."
        )

        record = request_store.get_request(request_id)

        self.assertEqual(
            record["request_type"],
            "human"
        )

    def test_old_register_call(self):
        request_id = request_store.register_request(
            "complaint"
        )

        record = request_store.get_request(request_id)

        self.assertEqual(
            record["description"],
            ""
        )

    def test_update_status(self):
        request_id = request_store.register_request(
            "complaint",
            "Тестовое обращение."
        )

        updated = request_store.update_request_status(
            request_id,
            "in_progress"
        )

        self.assertTrue(updated)

        record = request_store.get_request(request_id)

        self.assertEqual(
            record["status"],
            "in_progress"
        )

    def test_invalid_status(self):
        with self.assertRaises(ValueError):
            request_store.update_request_status(
                1,
                "unknown_status"
            )

    def test_get_requests(self):
        request_store.register_request(
            "complaint", "Первая жалоба"
        )

        request_store.register_request(
            "human", "Второе обращение"
        )

        records = request_store.get_requests()

        self.assertEqual(len(records), 2)

    def test_filter_by_status(self):
        first_id = request_store.register_request(
            "complaint", "Первое"
        )

        request_store.register_request(
            "human", "Второе"
        )

        request_store.update_request_status(
            first_id, "resolved"
        )

        records = request_store.get_requests(
            status="resolved"
        )

        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["id"], first_id)

    def test_summary(self):
        request_store.register_request(
            "complaint", "Проблема 1"
        )

        request_store.register_request(
            "human", "Проблема 2"
        )

        summary = request_store.get_requests_summary()

        self.assertEqual(summary["total"], 2)
        self.assertEqual(summary["pending"], 2)

    def test_unknown_request(self):
        record = request_store.get_request(999)

        self.assertIsNone(record)

    def test_invalid_request_type(self):
        with self.assertRaises(ValueError):
            request_store.register_request(
                "invalid_type",
                "Текст"
            )


if __name__ == "__main__":
    unittest.main()
