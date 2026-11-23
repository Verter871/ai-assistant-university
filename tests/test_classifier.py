
import unittest

from classifier import QuestionClassifier


class TestClassifier(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.classifier = QuestionClassifier(
            threshold=0.25
        )

    def check_question(self, message, expected_id):
        result = self.classifier.classify(message)

        self.assertEqual(
            result.get("id"),
            expected_id,
            f"Неверная классификация: {message}"
        )

    def test_group_schedule(self):
        self.check_question(
            "Какие пары у МФН7-12А во вторник?",
            "Q04"
        )

    def test_teacher_schedule(self):
        self.check_question(
            "Покажи расписание Ветрова на понедельник",
            "Q05"
        )

    def test_teacher_contacts(self):
        self.check_question(
            "Какая почта у Лариной?",
            "Q07"
        )

    def test_exams(self):
        self.check_question(
            "Когда экзамены у КРТ4-21Б?",
            "Q10"
        )

    def test_classroom(self):
        self.check_question(
            "Как попасть в кабинет 211?",
            "Q01"
        )

    def test_buildings(self):
        self.check_question(
            "Какие корпуса есть в университете?",
            "Q03"
        )

    def test_scholarship(self):
        self.check_question(
            "Когда выплачивают стипендию?",
            "Q11"
        )

    def test_library(self):
        self.check_question(
            "Как получить читательский билет?",
            "Q02"
        )

    def test_library_location(self):
        self.check_question(
            "Где находится библиотека?",
            "Q12"
        )

    def test_human_escalation(self):
        result = self.classifier.classify(
            "Соедини меня с человеком"
        )

        self.assertEqual(
            result.get("intent"),
            "human"
        )

    def test_complaint(self):
        result = self.classifier.classify(
            "Хочу пожаловаться на организацию занятий"
        )

        self.assertEqual(
            result.get("intent"),
            "complaint"
        )

    def test_unknown(self):
        result = self.classifier.classify(
            "Как приготовить суп?"
        )

        self.assertEqual(
            result.get("type"),
            "fallback"
        )


if __name__ == "__main__":
    unittest.main()
