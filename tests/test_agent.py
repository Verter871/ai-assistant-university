
import unittest
from unittest.mock import patch

from agent import Agent


class TestAgent(unittest.TestCase):

    def setUp(self):
        self.agent = Agent()

        # Тесты не должны создавать события
        # в рабочем журнале activity.db.
        patcher = patch("agent.log_event")
        self.mock_log = patcher.start()
        self.addCleanup(patcher.stop)

    def test_group_schedule(self):
        answer = self.agent.handle(
            "Расписание КРТ4-21Б на понедельник"
        )

        self.assertIn("09:00", answer)
        self.assertEqual(
            self.agent.last_result["status"],
            "answered"
        )

    def test_unknown_question(self):
        answer = self.agent.handle(
            "Как приготовить суп?"
        )

        self.assertIn(
            "не смог однозначно определить",
            answer
        )

        self.assertEqual(
            self.agent.last_result["status"],
            "unknown"
        )

    def test_unknown_classroom(self):
        answer = self.agent.handle(
            "Как пройти в аудиторию 999?"
        )

        self.assertIn("не найдена", answer)

        self.assertEqual(
            self.agent.last_result["status"],
            "not_found"
        )

    def test_second_week(self):
        answer = self.agent.handle(
            "Расписание КРТ4-21Б на второй неделе"
        )

        self.assertIn(
            "второй учебной недели",
            answer
        )

        self.assertEqual(
            self.agent.last_result["status"],
            "unavailable"
        )

    def test_missing_group(self):
        answer = self.agent.handle(
            "Расписание на понедельник"
        )

        self.assertIn(
            "Укажи учебную группу",
            answer
        )

        self.assertEqual(
            self.agent.last_result["status"],
            "needs_info"
        )

        answer = self.agent.handle("КРТ4-21Б")

        self.assertIn("09:00", answer)

    def test_date_followup(self):
        self.agent.handle(
            "Расписание КРТ4-21Б на понедельник"
        )

        answer = self.agent.handle(
            "А на вторник?"
        )

        self.assertIn("09:00", answer)

        self.assertEqual(
            self.agent.last_result["status"],
            "answered"
        )

    def test_pending_date(self):
        answer = self.agent.handle(
            "А на среду?"
        )

        self.assertIn(
            "Уточни, расписание",
            answer
        )

        answer = self.agent.handle(
            "КРТ4-21Б"
        )

        self.assertIn("09:00", answer)

    def test_cancel(self):
        self.agent.handle(
            "А на среду?"
        )

        answer = self.agent.handle(
            "/cancel"
        )

        self.assertIn("отменён", answer)
        self.assertIsNone(self.agent.pending)
        self.assertIsNone(self.agent.schedule)

    def test_separate_dialogues(self):
        first = Agent()
        second = Agent()

        first.handle(
            "Расписание КРТ4-21Б на понедельник"
        )

        self.assertIsNotNone(first.schedule)
        self.assertIsNone(second.schedule)

    def test_logging(self):
        self.agent.handle(
            "Как приготовить суп?"
        )

        self.mock_log.assert_called_once()

        arguments = self.mock_log.call_args.kwargs

        self.assertEqual(
            arguments["status"],
            "unknown"
        )


if __name__ == "__main__":
    unittest.main()
