
import unittest

from database import (
    get_group_schedule,
    get_teacher_schedule,
    get_buildings,
    find_classroom,
    find_teacher,
    get_exam_schedule
)


class TestDatabase(unittest.TestCase):

    def test_group_schedule(self):
        records = get_group_schedule(
            "КРТ4-21Б", 1, 1
        )

        self.assertEqual(len(records), 4)

    def test_teacher_schedule(self):
        records = get_teacher_schedule(
            "Ветров", 1, 1
        )

        self.assertGreater(len(records), 0)

    def test_buildings(self):
        records = get_buildings()

        self.assertEqual(len(records), 3)

    def test_existing_classroom(self):
        records = find_classroom("114")

        self.assertGreater(len(records), 0)

    def test_unknown_classroom(self):
        records = find_classroom("999")

        self.assertEqual(len(records), 0)

    def test_teacher_contacts(self):
        records = find_teacher("Ларина")

        self.assertGreater(len(records), 0)

    def test_exam_schedule(self):
        records = get_exam_schedule("КРТ4-21Б")

        self.assertGreater(len(records), 0)


if __name__ == "__main__":
    unittest.main()
