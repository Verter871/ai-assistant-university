"""Formatting database facts only; no generated university facts."""
SCHEDULE_ACTIONS = {"get_group_schedule", "get_teacher_schedule"}
DAY_NAMES = {1:"понедельник",2:"вторник",3:"среда",4:"четверг",5:"пятница",6:"суббота",7:"воскресенье"}

def format_results(action, records, params):
    if not records:
        if action in SCHEDULE_ACTIONS:
            day = params.get("weekday")
            if day in (6, 7):
                return (
                    f"{DAY_NAMES[day]}: в базе нет записей о занятиях. "
                    "Это не подтверждает, что занятия отменены."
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

