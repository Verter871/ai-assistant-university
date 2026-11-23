
import json
import re
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


BASE_DIR = Path(__file__).resolve().parent
KB_PATH = BASE_DIR / "data" / "knowledge_base.json"


EXAMPLES = {
    "Q01": [
        "Как пройти до аудитории?",
        "Как найти кабинет?",
        "Где аудитория?",
        "Как попасть в кабинет?"
    ],
    "Q02": [
        "Как оформить читательский билет?",
        "Как записаться в библиотеку?"
    ],
    "Q03": [
        "Какие корпуса есть в университете?",
        "Покажи здания кампуса"
    ],
    "Q04": [
        "Какие пары у группы?",
        "Расписание группы на завтра",
        "Что у нас по учебе в среду?",
        "Какие сегодня занятия?",
        "Покажи расписание"
    ],
    "Q05": [
        "Расписание преподавателя",
        "Когда преподаватель ведет занятия?",
        "Какие пары ведет преподаватель?",
        "В какое время преподает преподаватель?"
    ],
    "Q06": [
        "Где посмотреть оценки?",
        "Как узнать баллы?"
    ],
    "Q07": [
        "Как связаться с преподавателем?",
        "Какая почта у преподавателя?",
        "Когда консультации?",
        "Контакты преподавателя"
    ],
    "Q08": [
        "Какие санкции за нарушение правил?",
        "Что будет за потерю пропуска?"
    ],
    "Q09": [
        "Где находится деканат?",
        "Как найти декана?",
        "Контакты факультета"
    ],
    "Q10": [
        "Когда экзамены?",
        "Расписание сессии",
        "Когда зачеты у группы?"
    ],
    "Q11": [
        "Когда приходит стипендия?",
        "Какой размер стипендии?"
    ]
}


GROUP_PATTERN = re.compile(
    r"(?<!\w)[А-ЯЁ]{2,4}\d-\d{2}[А-ЯЁ](?!\w)",
    re.IGNORECASE
)


def contains(text, *words):
    return any(word in text for word in words)


class QuestionClassifier:

    def __init__(self, threshold=0.25):
        with open(KB_PATH, encoding="utf-8") as file:
            self.knowledge_base = json.load(file)

        self.threshold = threshold

        self.items_by_id = {
            item["id"]: item
            for item in self.knowledge_base
        }

        self.texts = []
        self.question_ids = []

        for item in self.knowledge_base:
            variants = [
                item["question"],
                *EXAMPLES.get(item["id"], [])
            ]

            for variant in variants:
                self.texts.append(variant)
                self.question_ids.append(item["id"])

        self.vectorizer = TfidfVectorizer(
            analyzer="char_wb",
            ngram_range=(3, 5),
            lowercase=True,
            sublinear_tf=True
        )

        self.matrix = self.vectorizer.fit_transform(
            self.texts
        )

    def _result(self, question_id, score=1.0):
        result = self.items_by_id[question_id].copy()
        result["confidence"] = score
        return result

    def _special(self, intent):
        return {
            "intent": intent,
            "category": "other",
            "type": "escalation",
            "confidence": 1.0
        }

    def _fallback(self, score=0.0):
        return {
            "intent": "unknown",
            "category": "other",
            "type": "fallback",
            "confidence": round(score, 3)
        }

    def classify(self, message):
        text = message.casefold().replace("ё", "е").strip()

        if not text:
            return self._fallback()

        # 1. Обращение к сотруднику
        if (
            contains(text, "соедини", "свяжи", "позови")
            and contains(
                text, "человеком", "сотрудником",
                "оператором", "человека", "сотрудника"
            )
        ) or contains(
            text,
            "нужен оператор",
            "хочу поговорить с сотрудником",
            "хочу поговорить с человеком"
        ):
            return self._special("human")

        if contains(
            text,
            "хочу пожаловаться",
            "подать жалобу",
            "написать жалобу",
            "пожаловаться на"
        ):
            return self._special("complaint")

        # 2. Неоднозначные сообщения без объекта
        if text.strip(" ?!.,") in (
            "где он находится",
            "где она находится",
            "куда мне идти",
            "где это",
            "а на завтра",
            "на завтра",
            "а на сегодня",
            "на сегодня"
        ):
            return self._fallback()

        # 3. Справочные темы
        if contains(text, "стипенди"):
            return self._result("Q11")

        # Вопросы о библиотеке
        if contains(text, "библиотек", "читательск"):

            # Получение читательского билета
            if contains(
                    text,
                    "билет", "оформить", "получить",
                    "записаться", "зарегистрироваться"
            ):
                return self._result("Q02")

            # Поиск библиотеки
            if contains(
                    text,
                    "где", "находится", "расположена",
                    "как пройти", "как найти", "добраться"
            ):
                return self._result("Q12")

            # Неоднозначный запрос
            return self._fallback()

        if contains(text, "балл", "успеваемост", "оценк"):
            return self._result("Q06")

        if contains(
            text,
            "санкци", "нарушени", "наказани",
            "потерю пропуска"
        ):
            return self._result("Q08")

        # 4. Экзамены имеют приоритет над расписанием
        if contains(
            text,
            "экзамен", "сесси", "зачет", "зачёт"
        ):
            return self._result("Q10")

        # 5. Деканаты
        if contains(
            text, "декан", "факультет", "приемная декана"
        ):
            return self._result("Q09")

        # 6. Маршруты до аудиторий
        if contains(text, "аудитори", "кабинет"):
            return self._result("Q01")

        # 7. Корпуса
        if contains(
            text, "корпуса", "корпусы",
            "здания кампуса", "здания университета",
            "учебные здания"
        ):
            return self._result("Q03")

        # 8. Контакты преподавателя
        if contains(
            text,
            "почта", "email", "e-mail",
            "консультаци", "связаться",
            "контакты преподавателя"
        ):
            return self._result("Q07")

        # 9. Расписание преподавателя
        from parser import extract_teacher

        teacher = extract_teacher(message)
        group_present = bool(
            GROUP_PATTERN.search(message.upper())
        )

        teacher_schedule_words = contains(
            text,
            "препода", "ведет", "ведёт",
            "расписание преподавателя",
            "расписание у преподавателя",
            "пары преподавателя"
        )

        schedule_words = contains(
            text,
            "расписани", "пар",
            "заняти", "учебе", "учёбе"
        )

        if teacher_schedule_words:
            return self._result("Q05")

        if teacher and schedule_words:
            return self._result("Q05")

        # 10. Расписание группы
        if group_present and contains(
            text,
            "пар", "заняти", "расписани",
            "сегодня", "завтра", "учебе", "учёбе",
            "что у"
        ):
            return self._result("Q04")

        if contains(
            text,
            "расписани", "какие пары",
            "какие занятия", "что сегодня",
            "что завтра"
        ):
            return self._result("Q04")

        # 11. TF-IDF для остальных формулировок
        vector = self.vectorizer.transform([message])

        similarities = cosine_similarity(
            vector, self.matrix
        )[0]

        scores = {}

        for index, score in enumerate(similarities):
            question_id = self.question_ids[index]
            scores[question_id] = max(
                scores.get(question_id, 0.0),
                float(score)
            )

        ranking = sorted(
            scores.items(),
            key=lambda item: item[1],
            reverse=True
        )

        best_id, best_score = ranking[0]

        if best_score < self.threshold:
            return self._fallback(best_score)

        # Не угадываем, когда две темы одинаково похожи
        if len(ranking) > 1:
            second_score = ranking[1][1]

            if best_score - second_score < 0.04:
                return self._fallback(best_score)

        return self._result(
            best_id,
            round(best_score, 3)
        )
