
import re
import time
from datetime import date

from classifier import QuestionClassifier
from parser import (
    extract_params,
    extract_group,
    extract_teacher,
    extract_weekday,
    extract_week_type
)
from database import execute_action
from requests import register_request
from activity import log_event, generate_report


CLASSIFIER = QuestionClassifier(threshold=0.25)

SCHEDULE_ACTIONS = {
    "get_group_schedule",
    "get_teacher_schedule"
}

REQUIRED_FIELDS = {
    "get_group_schedule": ["group_name", "weekday"],
    "get_teacher_schedule": ["teacher_name", "weekday"],
    "get_buildings": [],
    "find_classroom": ["room_number"],
    "find_teacher": ["teacher_name"],
    "find_department": ["department_name"],
    "get_exam_schedule": ["group_name"]
}

FIELD_QUESTIONS = {
    "group_name": "Укажи учебную группу:",
    "teacher_name": "Укажи фамилию преподавателя:",
    "weekday": "На какой день недели нужно расписание?",
    "room_number": "Укажи номер аудитории:",
    "department_name": "Укажи факультет:"
}

DAY_NAMES = {
    1: "Понедельник",
    2: "Вторник",
    3: "Среда",
    4: "Четверг",
    5: "Пятница",
    6: "Суббота",
    7: "Воскресенье"
}


def make_result(
    text,
    status,
    category="other",
    action="unknown",
    confidence=None
):
    return {
        "text": text,
        "status": status,
        "category": category,
        "action": action,
        "confidence": confidence
    }


def is_date_followup(message):
    text = message.casefold().replace("ё", "е").strip()
    text = re.sub(r"[?!.,]+$", "", text).strip()

    pattern = (
        r"(?:а\s+)?(?:на\s+|в\s+)?"
        r"(?:сегодня|завтра|послезавтра|"
        r"понедельник|понедельника|"
        r"вторник|вторника|"
        r"среда|среду|среды|"
        r"четверг|четверга|"
        r"пятница|пятницу|пятницы|"
        r"суббота|субботу|субботы|"
        r"воскресенье|воскресенья)"
    )
    return re.fullmatch(pattern, text) is not None


def format_results(action, records, params):
    if not records:
        if action in SCHEDULE_ACTIONS:
            day = params.get("weekday")
            if day in (6, 7):
                return (
                    f"{DAY_NAMES[day]}: занятий "
                    "по тестовому расписанию нет."
                )

            return (
                "Занятия не найдены для выбранной "
                "группы или преподавателя и дня недели."
            )

        messages = {
            "find_teacher":
                "Преподаватель не найден в базе данных.",
            "find_classroom":
                "Такая аудитория не найдена в базе данных.",
            "find_department":
                "Подразделение не найдено в базе данных.",
            "get_exam_schedule":
                "Экзамены для этой группы не найдены."
        }

        return messages.get(
            action,
            "Подходящих записей не найдено."
        )

    blocks = []

    for row in records:
        if action == "get_group_schedule":
            blocks.append(
                f"{row['start_time']} | {row['subject']}\n"
                f"Преподаватель: {row['teacher_name']}\n"
                f"Аудитория: {row['classroom']}"
            )

        elif action == "get_teacher_schedule":
            blocks.append(
                f"{row['start_time']} | {row['subject']}\n"
                f"Группа: {row['group_name']}\n"
                f"Аудитория: {row['classroom']}"
            )

        elif action == "get_buildings":
            blocks.append(
                f"{row['name']}\n"
                f"Адрес: {row['address']}"
            )

        elif action == "find_classroom":
            blocks.append(
                f"Аудитория {row['room_number']}\n"
                f"Корпус: {row['building']}\n"
                f"Этаж: {row['floor']}\n"
                f"Маршрут: {row['directions']}"
            )

        elif action == "find_teacher":
            building = row.get("building")
            building_line = (
                f"Корпус: {building}\n"
                if building else ""
            )

            blocks.append(
                f"{row['full_name']}\n"
                f"Почта: {row['email']}\n"
                f"{building_line}"
                f"Кабинет: {row['office']}\n"
                f"Консультации: {row['consultation_hours']}"
            )

        elif action == "find_department":
            blocks.append(
                f"{row['name']}\n"
                f"Декан: {row['head_name']}\n"
                f"Корпус: {row['building']}\n"
                f"Кабинет: {row['office']}\n"
                f"Часы работы: {row['working_hours']}\n"
                f"Почта: {row['email']}"
            )

        elif action == "get_exam_schedule":
            blocks.append(
                f"{row['exam_date']} в {row['start_time']}\n"
                f"{row['exam_type']}: {row['subject']}\n"
                f"Преподаватель: {row['teacher_name']}\n"
                f"Аудитория: {row['classroom']}"
            )

    return "\n\n".join(blocks)


class Agent:
    """
    Один экземпляр Agent = один независимый диалог.

    handle(message) возвращает текст ответа.
    Детали результата сохраняются в last_result.
    """

    def __init__(self):
        self.schedule = None
        self.pending = None
        self.last_result = None

    def reset(self):
        self.schedule = None
        self.pending = None

    def _missing_field(self, action, params):
        for field in REQUIRED_FIELDS[action]:
            if params.get(field) is None:
                return field
        return None

    def _execute(self, action, params, category, confidence=None):
        try:
            records = execute_action(action, **params)
            answer = format_results(action, records, params)

            if records:
                status = "answered"
            elif (
                action in SCHEDULE_ACTIONS
                and params.get("weekday") in (6, 7)
            ):
                status = "answered"
            else:
                status = "not_found"

            if (
                action in SCHEDULE_ACTIONS
                and status in ("answered", "not_found")
            ):
                self.schedule = {
                    "action": action,
                    "params": params.copy()
                }

            return make_result(
                answer,
                status,
                category,
                action,
                confidence
            )

        except (ValueError, TypeError):
            return make_result(
                "Ошибка параметров запроса.",
                "error", category, action, confidence
            )

        except Exception:
            return make_result(
                "Не удалось получить данные из базы.",
                "error", category, action, confidence
            )

    def _start_action(
        self, action, params, category, confidence=None
    ):
        if action in SCHEDULE_ACTIONS:
            params["week_type"] = 1

        missing = self._missing_field(action, params)

        if missing is not None:
            self.pending = {
                "kind": "fields",
                "action": action,
                "params": params,
                "category": category,
                "confidence": confidence
            }

            return make_result(
                FIELD_QUESTIONS[missing],
                "needs_info",
                category,
                action,
                confidence
            )

        return self._execute(
            action, params, category, confidence
        )

    def _continue_pending(self, message):
        pending = self.pending

        if pending["kind"] == "schedule_target":
            weekday = pending["weekday"]
            group = extract_group(message)
            teacher = extract_teacher(message)

            if group:
                action = "get_group_schedule"
                params = {
                    "group_name": group,
                    "weekday": weekday
                }

            elif teacher:
                action = "get_teacher_schedule"
                params = {
                    "teacher_name": teacher,
                    "weekday": weekday
                }

            else:
                return make_result(
                    "Укажи учебную группу или фамилию "
                    "преподавателя. Для отмены введи /cancel.",
                    "needs_info", "schedule", "followup"
                )

            self.pending = None
            return self._start_action(
                action, params, "schedule"
            )

        action = pending["action"]
        params = pending["params"]
        category = pending["category"]
        confidence = pending["confidence"]

        missing = self._missing_field(action, params)

        if missing is None:
            self.pending = None
            return self._execute(
                action, params, category, confidence
            )

        extracted = extract_params(action, message)
        value = extracted.get(missing)

        if value is None:
            return make_result(
                "Не удалось распознать значение.\n"
                + FIELD_QUESTIONS[missing]
                + "\nДля отмены введи /cancel.",
                "needs_info", category, action, confidence
            )

        params[missing] = value
        self.pending = None

        return self._start_action(
            action, params, category, confidence
        )

    def _process(self, message):
        command = message.casefold()

        if command == "/cancel":
            self.reset()
            return make_result(
                "Текущий запрос отменён.",
                "cancelled"
            )

        # Неполный диалог ожидает ответ
        if self.pending is not None:
            return self._continue_pending(message)

        # Продолжение предыдущего расписания
        if is_date_followup(message):
            weekday = extract_weekday(message)

            if weekday is None:
                return make_result(
                    "Не удалось определить день недели.",
                    "unknown", "schedule", "followup"
                )

            if self.schedule is None:
                self.pending = {
                    "kind": "schedule_target",
                    "weekday": weekday
                }
                return make_result(
                    "Уточни, расписание какой группы "
                    "или преподавателя тебя интересует.",
                    "needs_info", "schedule", "followup"
                )

            action = self.schedule["action"]
            params = self.schedule["params"].copy()
            params["weekday"] = weekday

            return self._execute(
                action, params, "schedule"
            )

        # Новый вопрос
        item = CLASSIFIER.classify(message)

        action = item.get("action")
        category = item.get("category", "other")
        confidence = item.get("confidence")
        response_type = item.get("type", "fallback")
        intent = item.get("intent", "unknown")

        if action not in SCHEDULE_ACTIONS:
            self.schedule = None

        if response_type == "fallback":
            return make_result(
                "Я не смог однозначно определить запрос. "
                "Уточни, что нужно найти.",
                "unknown", "other", "unknown", confidence
            )

        if response_type == "escalation":
            try:
                request_id = register_request(
                    request_type=intent,
                    description=message
                )
                return make_result(
                    f"Обращение №{request_id} зарегистрировано.\n"
                    "Статус: ожидает рассмотрения.\n"
                    "Автоматическая передача сотруднику "
                    "пока не подключена.",
                    "escalated", "other", intent, confidence
                )

            except Exception:
                return make_result(
                    "Не удалось зарегистрировать обращение.",
                    "error", "other", intent, confidence
                )

        if response_type == "static":
            answer = item.get("answer")

            if answer:
                return make_result(
                    answer, "answered",
                    category, "question", confidence
                )

            return make_result(
                "Проверенный ответ пока не добавлен "
                "в базу знаний.",
                "not_found", category, "question", confidence
            )

        if response_type != "database":
            return make_result(
                "Этот тип обращения пока не поддерживается.",
                "unavailable", category, "question", confidence
            )

        if action not in REQUIRED_FIELDS:
            return make_result(
                "Для этого запроса не настроено действие.",
                "unavailable", category, "question", confidence
            )

        if (
            action in SCHEDULE_ACTIONS
            and extract_week_type(message) == 2
        ):
            return make_result(
                "Расписание второй учебной недели "
                "пока отсутствует в базе. "
                "Доступна только первая неделя.",
                "unavailable", category, action, confidence
            )

        params = extract_params(action, message)

        return self._start_action(
            action, params, category, confidence
        )

    def handle(self, message):
        """
        Обрабатывает сообщение и возвращает ответ.
        Записывает одно событие в журнал.
        """

        message = str(message).strip()

        if not message:
            return "Введите вопрос."

        start = time.perf_counter()

        try:
            outcome = self._process(message)

        except Exception:
            outcome = make_result(
                "Произошла техническая ошибка "
                "при обработке запроса.",
                "error"
            )

        duration_ms = (
            time.perf_counter() - start
        ) * 1000

        self.last_result = outcome.copy()

        try:
            log_event(
                category=outcome["category"],
                action=outcome["action"],
                status=outcome["status"],
                confidence=outcome.get("confidence"),
                duration_ms=duration_ms
            )
        except Exception:
            # Ошибка записи статистики не должна
            # мешать выдаче ответа пользователю.
            pass

        return outcome["text"]

    def report(self):
        """Отчёт. Проверка прав выполняется интерфейсом."""
        return generate_report()
