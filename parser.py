
import re
from datetime import date, datetime, timedelta

from database import fetch_all


DAY_FORMS = {
    1: ("понедельник", "понедельника"),
    2: ("вторник", "вторника"),
    3: ("среда", "среду", "среды"),
    4: ("четверг", "четверга"),
    5: ("пятница", "пятницу", "пятницы"),
    6: ("суббота", "субботу", "субботы"),
    7: ("воскресенье", "воскресенья")
}

GROUP_RE = re.compile(
    r"(?<!\w)[А-ЯЁ]{2,4}\d-\d{2}[А-ЯЁ](?!\w)",
    re.IGNORECASE
)


def extract_group(message):
    """Извлекает название группы, даже если её нет в БД."""
    normalized = message.upper()
    normalized = normalized.replace("–", "-")
    normalized = normalized.replace("—", "-")

    match = GROUP_RE.search(normalized)
    return match.group(0) if match else None


def extract_teacher(message):
    """Находит преподавателя по фамилии или ФИО."""
    teachers = fetch_all(
        "SELECT full_name FROM teachers"
    )

    text = message.casefold().replace("ё", "е")

    for item in teachers:
        full_name = item["full_name"]
        surname = full_name.split()[0]
        normalized = surname.casefold().replace("ё", "е")

        # Основа фамилии для падежных форм
        stem = normalized[:-2] if len(normalized) > 5 else normalized

        if re.search(
            rf"(?<!\w){re.escape(stem)}[а-яё]*(?!\w)",
            text
        ):
            return full_name

    # Неизвестная фамилия после слова "преподаватель"
    match = re.search(
        r"преподавател[а-яё]*\s+"
        r"([А-ЯЁ][а-яё]{3,})",
        message
    )

    if match:
        candidate = match.group(1)
        if candidate.casefold() not in (
            "какой", "какое", "когда"
        ):
            return candidate

    # Ответ одним словом: "Сидоров"
    if re.fullmatch(
        r"\s*[А-ЯЁ][а-яё]{3,}\s*",
        message
    ):
        return message.strip()

    return None


def extract_weekday(message):
    text = message.casefold().replace("ё", "е")

    today = date.today()

    if re.search(r"\bпослезавтра\b", text):
        return (today + timedelta(days=2)).isoweekday()

    if re.search(r"\bзавтра\b", text):
        return (today + timedelta(days=1)).isoweekday()

    if re.search(r"\bсегодня\b", text):
        return today.isoweekday()

    # Формат ДД.ММ.ГГГГ
    match = re.search(
        r"\b\d{1,2}\.\d{1,2}\.\d{4}\b",
        text
    )

    if match:
        try:
            target = datetime.strptime(
                match.group(0), "%d.%m.%Y"
            )
            return target.isoweekday()
        except ValueError:
            return None

    for number, forms in DAY_FORMS.items():
        for form in forms:
            normalized = form.replace("ё", "е")

            if re.search(
                rf"(?<!\w){re.escape(normalized)}(?!\w)",
                text
            ):
                return number

    return None


def extract_week_type(message):
    """Возвращает явно указанную учебную неделю."""
    text = message.casefold().replace("ё", "е")

    if re.search(
        r"\b(?:втор\w*|2[\s-]?(?:я|ой)?)"
        r"\s+недел\w*",
        text
    ):
        return 2

    if re.search(
        r"\b(?:перв\w*|1[\s-]?(?:я|ой)?)"
        r"\s+недел\w*",
        text
    ):
        return 1

    return None


def extract_classroom(message):
    match = re.search(
        r"(?:аудитори[а-яё]*|кабинет[а-яё]*)"
        r"\s*(?:№|номер|n)?\s*(\d{3,4})\b",
        message.casefold()
    )

    if match:
        return match.group(1)

    if re.fullmatch(r"\s*\d{3,4}\s*", message):
        return message.strip()

    return None


def extract_department(message):
    departments = fetch_all(
        "SELECT name FROM departments"
    )

    text = message.casefold().replace("ё", "е")

    for item in departments:
        name = item["name"]
        normalized = name.casefold().replace("ё", "е")

        if normalized in text:
            return name

        words = [
            word for word in normalized.split()
            if len(word) >= 7 and word != "факультет"
        ]

        if any(word in text for word in words):
            return name

    return None


def extract_params(action, message):
    params = {}

    if action in (
        "get_group_schedule",
        "get_exam_schedule"
    ):
        params["group_name"] = extract_group(message)

    if action in (
        "get_teacher_schedule",
        "find_teacher"
    ):
        params["teacher_name"] = extract_teacher(message)

    if action in (
        "get_group_schedule",
        "get_teacher_schedule"
    ):
        params["weekday"] = extract_weekday(message)

    if action == "find_classroom":
        params["room_number"] = extract_classroom(message)

    if action == "find_department":
        params["department_name"] = extract_department(message)

    return params
