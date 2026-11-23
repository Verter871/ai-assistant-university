
import unittest
from datetime import date, timedelta

from parser import (
    extract_group,
    extract_teacher,
    extract_weekday,
    extract_week_type,
    extract_classroom,
    extract_params
)


class TestParser(unittest.TestCase):

    def test_group(self):
        self.assertEqual(
            extract_group("Расписание КРТ4-21Б"),
            "КРТ4-21Б"
        )

    def test_unknown_group(self):
        self.assertEqual(
            extract_group("Расписание АБВ0-00А"),
            "АБВ0-00А"
        )

    def test_teacher(self):
        self.assertEqual(
            extract_teacher("Контакты Ветрова"),
            "Ветров Арсений Павлович"
        )

    def test_classroom(self):
        self.assertEqual(
            extract_classroom("Как пройти в аудиторию 114?"),
            "114"
        )

    def test_weekday(self):
        self.assertEqual(
            extract_weekday("На среду"),
            3
        )

    def test_tomorrow(self):
        expected = (
            date.today() + timedelta(days=1)
        ).isoweekday()

        self.assertEqual(
            extract_weekday("А на завтра?"),
            expected
        )

    def test_second_week(self):
        self.assertEqual(
            extract_week_type("На второй неделе"),
            2
        )

    def test_missing_weekday(self):
        self.assertIsNone(
            extract_weekday("Расписание КРТ4-21Б")
        )

    def test_schedule_params(self):
        params = extract_params(
            "get_group_schedule",
            "Расписание МФН7-12А на вторник"
        )

        self.assertEqual(
            params["group_name"],
            "МФН7-12А"
        )
        self.assertEqual(
            params["weekday"],
            2
        )


if __name__ == "__main__":
    unittest.main()
