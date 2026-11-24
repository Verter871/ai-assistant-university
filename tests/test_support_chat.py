
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from flask import Flask

import requests as requests_db
import support_chat


class TestSupportChat(unittest.TestCase):

    def setUp(self):
        # Отдельная временная база для каждого теста.
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)

        self.db_path = (
            Path(self.temp_dir.name) / "requests.db"
        )

        patcher = patch.object(
            requests_db,
            "DB_PATH",
            self.db_path
        )
        patcher.start()
        self.addCleanup(patcher.stop)

        # Создаём тестовые таблицы.
        requests_db.init_requests_db()
        support_chat.init_support_db()

        # Отдельное Flask-приложение для тестов.
        self.app = Flask(__name__)
        self.app.config.update(
            TESTING=True,
            SECRET_KEY="temporary-test-key",
        )

        self.app.register_blueprint(
            support_chat.support_bp
        )

        self.student = self.app.test_client()
        self.other_student = self.app.test_client()
        self.admin = self.app.test_client()

        # Создаём административную сессию.
        with self.admin.session_transaction() as session:
            session["admin_logged_in"] = True
            session["admin_csrf_token"] = "test-csrf-token"

    def create_chat(self, message="Нужна помощь"):
        response = self.student.post(
            "/api/support/start",
            json={"message": message},
        )

        self.assertEqual(response.status_code, 200)

        return response.get_json()["request_id"]

    def admin_headers(self):
        return {
            "X-CSRF-Token": "test-csrf-token"
        }

    def test_create_chat(self):
        request_id = self.create_chat()

        self.assertGreater(request_id, 0)

        request_data = requests_db.get_request(
            request_id
        )

        self.assertEqual(
            request_data["request_type"],
            "human"
        )
        self.assertEqual(
            request_data["status"],
            "pending"
        )

    def test_first_message_saved(self):
        self.create_chat("Где находится деканат?")

        response = self.student.get(
            "/api/support/state"
        )

        self.assertEqual(response.status_code, 200)

        data = response.get_json()

        self.assertTrue(data["active"])
        self.assertEqual(len(data["messages"]), 1)
        self.assertEqual(
            data["messages"][0]["message"],
            "Где находится деканат?"
        )
        self.assertEqual(
            data["messages"][0]["sender"],
            "student"
        )

    def test_student_sends_more_messages(self):
        self.create_chat()

        response = self.student.post(
            "/api/support/message",
            json={"message": "Уточняю вопрос"},
        )

        self.assertEqual(response.status_code, 200)

        state = self.student.get(
            "/api/support/state"
        ).get_json()

        self.assertEqual(len(state["messages"]), 2)
        self.assertEqual(
            state["messages"][1]["message"],
            "Уточняю вопрос"
        )

    def test_other_student_cannot_read_chat(self):
        self.create_chat("Личное обращение")

        response = self.other_student.get(
            "/api/support/state"
        )

        data = response.get_json()

        self.assertFalse(data["active"])
        self.assertIsNone(data["thread"])
        self.assertEqual(data["messages"], [])

    def test_other_student_cannot_write_chat(self):
        self.create_chat()

        response = self.other_student.post(
            "/api/support/message",
            json={"message": "Чужое сообщение"},
        )

        self.assertEqual(response.status_code, 403)

    def test_admin_api_requires_login(self):
        self.create_chat()

        response = self.other_student.get(
            "/admin/api/support/threads"
        )

        self.assertEqual(response.status_code, 401)

    def test_admin_can_read_messages(self):
        request_id = self.create_chat("Вопрос студентa")

        response = self.admin.get(
            f"/admin/api/support/{request_id}/messages"
        )

        self.assertEqual(response.status_code, 200)

        data = response.get_json()

        self.assertEqual(data["thread"]["id"], request_id)
        self.assertEqual(len(data["messages"]), 1)

    def test_admin_can_reply(self):
        request_id = self.create_chat()

        response = self.admin.post(
            f"/admin/api/support/{request_id}/reply",
            json={"message": "Здравствуйте!"},
            headers=self.admin_headers(),
        )

        self.assertEqual(response.status_code, 200)

        state = self.student.get(
            "/api/support/state"
        ).get_json()

        self.assertEqual(len(state["messages"]), 2)
        self.assertEqual(
            state["messages"][1]["sender"],
            "admin"
        )
        self.assertEqual(
            state["messages"][1]["message"],
            "Здравствуйте!"
        )

        # Первый ответ сотрудника переводит
        # обращение в статус "В работе".
        thread = requests_db.get_request(request_id)

        self.assertEqual(
            thread["status"],
            "in_progress"
        )

    def test_admin_reply_requires_csrf(self):
        request_id = self.create_chat()

        response = self.admin.post(
            f"/admin/api/support/{request_id}/reply",
            json={"message": "Ответ без токена"},
        )

        self.assertEqual(response.status_code, 400)

        messages = support_chat.get_messages(
            request_id
        )

        self.assertEqual(len(messages), 1)

    def test_close_chat(self):
        request_id = self.create_chat()

        response = self.admin.post(
            f"/admin/api/support/{request_id}/status",
            json={"status": "resolved"},
            headers=self.admin_headers(),
        )

        self.assertEqual(response.status_code, 200)

        state = self.student.get(
            "/api/support/state"
        ).get_json()

        self.assertFalse(state["active"])
        self.assertEqual(
            state["thread"]["status"],
            "resolved"
        )

        # Студент не может писать в закрытый чат.
        response = self.student.post(
            "/api/support/message",
            json={"message": "Ещё вопрос"},
        )

        self.assertEqual(response.status_code, 400)

        # Администратор тоже не может писать
        # в закрытый чат.
        response = self.admin.post(
            f"/admin/api/support/{request_id}/reply",
            json={"message": "Ещё ответ"},
            headers=self.admin_headers(),
        )

        self.assertEqual(response.status_code, 400)

    def test_new_chat_after_closing(self):
        old_id = self.create_chat()

        self.admin.post(
            f"/admin/api/support/{old_id}/status",
            json={"status": "resolved"},
            headers=self.admin_headers(),
        )

        response = self.student.post(
            "/api/support/start",
            json={"message": "Новое обращение"},
        )

        self.assertEqual(response.status_code, 200)

        new_id = response.get_json()["request_id"]

        self.assertNotEqual(old_id, new_id)

        state = self.student.get(
            "/api/support/state"
        ).get_json()

        self.assertEqual(
            state["thread"]["id"],
            new_id
        )

    def test_empty_message_rejected(self):
        response = self.student.post(
            "/api/support/start",
            json={"message": "   "},
        )

        self.assertEqual(response.status_code, 400)

    def test_too_long_message_rejected(self):
        response = self.student.post(
            "/api/support/start",
            json={"message": "А" * 2001},
        )

        self.assertEqual(response.status_code, 400)

    def test_messages_are_isolated(self):
        first_id = self.create_chat("Первый студент")

        # Создаём отдельный чат от другого студента.
        response = self.other_student.post(
            "/api/support/start",
            json={"message": "Второй студент"},
        )

        second_id = response.get_json()["request_id"]

        self.assertNotEqual(first_id, second_id)

        first_messages = support_chat.get_messages(
            first_id
        )

        second_messages = support_chat.get_messages(
            second_id
        )

        self.assertEqual(
            first_messages[0]["message"],
            "Первый студент"
        )

        self.assertEqual(
            second_messages[0]["message"],
            "Второй студент"
        )


if __name__ == "__main__":
    unittest.main()
