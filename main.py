
import re
import time
from datetime import date

from classifier import QuestionClassifier
from database import execute_action
from requests import register_request
from activity import log_event, generate_report

from parser import (
    extract_params,
    extract_weekday,
    extract_week_type,
    extract_group,
    extract_teacher
)


# ==========================================
# НАСТРОЙКА
# ==========================================

classifier = QuestionClassifier(threshold=0.25)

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


def result(
    status,
    category="other",
    action="unknown",
    confidence=None
):
    """Структурированный итог обработки."""
    return {
        "status": status,
        "category": category,
        "action": action,
        "confidence": confidence
    }


# ==========================================
# ПОЛУЧЕНИЕ ПАРАМЕТРОВ
# ==========================================

def get_missing_params(action, message):
    params = extract_params(action, message)

    for field in REQUIRED_FIELDS.get(action, []):
        if params.get(field) is not None:
            continue

        while True:
            answer = input(
                f"Агент: {FIELD_QUESTIONS[field]}\nВы: "
            ).strip()

            if answer.casefold() in (
                "/cancel", "/exit", "/quit"
            ):
                return None

            extracted = extract_params(action, answer)
            value = extracted.get(field)

            if value is not None:
                params[field] = value
                break

            print(
                "Агент: Не удалось распознать значение. "
                "Попробуй ещё раз или введи /cancel."
            )

    if action in SCHEDULE_ACTIONS:
        params["week_type"] = 1

    return params


# ==========================================
# ФОРМИРОВАНИЕ ОТВЕТА ИЗ SQLITE
# ==========================================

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
                f"   Преподаватель: {row['teacher_name']}\n"
                f"   Аудитория: {row['classroom']}"
            )

        elif action == "get_teacher_schedule":
            blocks.append(
                f"{row['start_time']} | {row['subject']}\n"
                f"   Группа: {row['group_name']}\n"
                f"   Аудитория: {row['classroom']}"
            )

        elif action == "get_buildings":
            blocks.append(
                f"{row['name']}\n"
                f"   Адрес: {row['address']}"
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
            building_text = (
                f"Корпус: {building}\n"
                if building else ""
            )

            blocks.append(
                f"{row['full_name']}\n"
                f"Почта: {row['email']}\n"
                f"{building_text}"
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
                f"{row['exam_date']} "
                f"в {row['start_time']}\n"
                f"{row['exam_type']}: {row['subject']}\n"
                f"Преподаватель: {row['teacher_name']}\n"
                f"Аудитория: {row['classroom']}"
            )

    return "\n\n".join(blocks)


# ==========================================
# ВЫПОЛНЕНИЕ ДЕЙСТВИЯ
# ==========================================

def run_database_action(action, params):
    """
    Возвращает один из статусов:
    answered, not_found, error.
    """

    try:
        records = execute_action(action, **params)

        response = format_results(action, records, params)
        print("Агент:\n" + response)

        if records:
            return "answered"

        # Отсутствие занятий на выходных
        # считается корректным информативным ответом.
        if (
            action in SCHEDULE_ACTIONS
            and params.get("weekday") in (6, 7)
        ):
            return "answered"

        return "not_found"

    except (ValueError, TypeError):
        print(
            "Агент: Ошибка параметров запроса."
        )

    except Exception:
        print(
            "Агент: Не удалось получить данные "
            "из базы."
        )

    return "error"


# ==========================================
# КОРОТКИЕ УТОЧНЕНИЯ
# ==========================================

def is_date_followup(message):
    text = message.casefold().replace("ё", "е")

    text = re.sub(
        r"[?!.,]+$", "",
        text.strip()
    ).strip()

    pattern = (
        r"(?:а\s+)?(?:на\s+)?"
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


def handle_pending_date(message, state):
    weekday = state.get("pending_date")

    if weekday is None:
        return result("unknown")

    group = extract_group(message)
    teacher = extract_teacher(message)

    if group:
        action = "get_group_schedule"
        params = {
            "group_name": group,
            "weekday": weekday,
            "week_type": 1
        }

    elif teacher:
        action = "get_teacher_schedule"
        params = {
            "teacher_name": teacher,
            "weekday": weekday,
            "week_type": 1
        }

    else:
        print(
            "Агент: Укажи учебную группу "
            "или фамилию преподавателя. "
            "Для отмены введи /cancel."
        )

        return result(
            "needs_info",
            "schedule",
            "followup"
        )

    state["pending_date"] = None

    status = run_database_action(action, params)

    if status in ("answered", "not_found"):
        state["schedule"] = {
            "action": action,
            "params": params.copy()
        }

    return result(
        status,
        "schedule",
        action
    )


# ==========================================
# ОБРАБОТКА СООБЩЕНИЙ
# ==========================================

def respond(message, state):

    # 1. Продолжение незавершённого диалога
    if (
        state.get("pending_date") is not None
        and not is_date_followup(message)
    ):
        return handle_pending_date(message, state)

    # 2. Короткий запрос о дне
    if is_date_followup(message):
        weekday = extract_weekday(message)

        if weekday is None:
            print("Агент: День недели не определён.")

            return result(
                "unknown", "schedule", "followup"
            )

        context = state.get("schedule")

        if context is None:
            state["pending_date"] = weekday

            print(
                "Агент: Уточни, расписание какой "
                "группы или преподавателя "
                "тебя интересует."
            )

            return result(
                "needs_info", "schedule", "followup"
            )

        action = context["action"]
        params = context["params"].copy()
        params["weekday"] = weekday

        status = run_database_action(action, params)

        if status in ("answered", "not_found"):
            state["schedule"] = {
                "action": action,
                "params": params.copy()
            }

        return result(
            status, "schedule", "followup"
        )

    # 3. Классификация нового запроса
    item = classifier.classify(message)

    action = item.get("action")
    category = item.get("category", "other")
    confidence = item.get("confidence")
    response_type = item.get("type", "fallback")
    intent = item.get("intent", "unknown")

    # Сбрасываем контекст при смене темы
    if action not in SCHEDULE_ACTIONS:
        state["schedule"] = None

    state["pending_date"] = None

    # 4. Неизвестный вопрос
    if response_type == "fallback":
        print(
            "Агент: Я не смог однозначно определить "
            "запрос. Уточни, что нужно найти."
        )

        return result(
            "unknown", "other", "unknown", confidence
        )

    # 5. Регистрация обращения
    if response_type == "escalation":
        try:
            request_id = register_request(intent)

            print(
                f"Агент: Обращение №{request_id} "
                "зарегистрировано.\n"
                "Статус: ожидает рассмотрения.\n"
                "Автоматическая передача сотруднику "
                "пока не подключена."
            )

            return result(
                "escalated", "other", intent, confidence
            )

        except Exception:
            print(
                "Агент: Не удалось зарегистрировать "
                "обращение."
            )

            return result(
                "error", "other", intent, confidence
            )

    # 6. Ответ из JSON
    if response_type == "static":
        answer = item.get("answer")

        if answer:
            print("Агент:", answer)
            status = "answered"
        else:
            print(
                "Агент: Проверенный ответ пока "
                "не добавлен в базу знаний."
            )
            status = "not_found"

        return result(
            status, category, "question", confidence
        )

    # 7. Проверка типа
    if response_type != "database":
        print(
            "Агент: Этот тип обращения "
            "пока не поддерживается."
        )

        return result(
            "unavailable", category, "question", confidence
        )

    if not action or action not in REQUIRED_FIELDS:
        print(
            "Агент: Для этого запроса "
            "не настроено действие."
        )

        return result(
            "unavailable", category, "question", confidence
        )

    # 8. Вторая учебная неделя
    if (
        action in SCHEDULE_ACTIONS
        and extract_week_type(message) == 2
    ):
        print(
            "Агент: Расписание второй учебной "
            "недели пока отсутствует в базе. "
            "Доступна только первая неделя."
        )

        return result(
            "unavailable", category, action, confidence
        )

    # 9. Извлечение параметров
    params = get_missing_params(action, message)

    if params is None:
        print("Агент: Запрос отменён.")

        return result(
            "cancelled", category, action, confidence
        )

    # 10. Получение данных
    status = run_database_action(action, params)

    if (
        status in ("answered", "not_found")
        and action in SCHEDULE_ACTIONS
    ):
        state["schedule"] = {
            "action": action,
            "params": params.copy()
        }

    return result(
        status, category, action, confidence
    )


# ==========================================
# ЗАПИСЬ РЕЗУЛЬТАТОВ
# ==========================================

def save_activity(outcome, duration_ms):
    log_event(
        category=outcome["category"],
        action=outcome["action"],
        status=outcome["status"],
        confidence=outcome.get("confidence"),
        duration_ms=duration_ms
    )


# ==========================================
# ГЛАВНЫЙ ЦИКЛ
# ==========================================

def main():
    print("=" * 50)
    print("AI ASSISTANT | Университет магии")
    print("=" * 50)

    print(
        "Текущая дата:",
        date.today().strftime("%d.%m.%Y")
    )

    print("Расписание: первая учебная неделя.")
    print("Команды: /report, /cancel, /exit")

    state = {
        "schedule": None,
        "pending_date": None
    }

    while True:
        try:
            message = input("\nВы: ").strip()

            if message.casefold() in ("/exit", "/quit"):
                print("Агент: Работа завершена.")
                break

            if not message:
                continue

            if message.casefold() == "/report":
                try:
                    print("\n" + generate_report())
                except Exception:
                    print(
                        "Агент: Не удалось сформировать отчёт."
                    )
                continue

            if message.casefold() == "/cancel":
                state["schedule"] = None
                state["pending_date"] = None

                print("Агент: Текущий запрос отменён.")
                continue

            # Измеряем время обработки запроса
            start = time.perf_counter()

            try:
                outcome = respond(message, state)

            except (KeyboardInterrupt, EOFError):
                print("\nАгент: Работа завершена.")
                break

            except Exception:
                print(
                    "Агент: Произошла техническая ошибка "
                    "при обработке запроса."
                )

                outcome = result(
                    "error", "other", "unknown"
                )

            duration_ms = (
                time.perf_counter() - start
            ) * 1000

            # Одна запись на одно сообщение
            try:
                save_activity(outcome, duration_ms)
            except Exception:
                print(
                    "Агент: Предупреждение: "
                    "не удалось сохранить статистику."
                )

        except (KeyboardInterrupt, EOFError):
            print("\nАгент: Работа завершена.")
            break


if __name__ == "__main__":
    main()
