"""Finite-domain university dialogue with explicit abstention and validated slots."""
import re
import time

from activity import log_event, generate_report
from requests import register_request
from classifier import QuestionClassifier, LABELS
from database import execute_action, fetch_all
from nlp import normalize, has, distance_one
from parser import (
    extract_params, extract_group, extract_groups, extract_teacher, teacher_matches,
    teacher_suggestions, extract_weekday, extract_week_type, date_info,
    is_date_followup, extract_classrooms, department_matches, groups,
)
from responses import format_results, DAY_NAMES, SCHEDULE_ACTIONS
from dialogue import short_reply, target_reply, selection, detail, topic_reply, day_reply, lesson_reply

CLASSIFIER = QuestionClassifier()
PROFILE_GROUP_ACTIONS = {'get_group_schedule', 'get_exam_schedule'}
REQUIRED_FIELDS = {
    'get_group_schedule': ['group_name', 'weekday'],
    'get_teacher_schedule': ['teacher_name', 'weekday'],
    'get_buildings': [], 'find_classroom': ['room_number'],
    'find_teacher': ['teacher_name'], 'find_department': ['department_name'],
    'get_exam_schedule': ['group_name'],
}
FIELD_QUESTIONS = {
    'group_name': 'Укажи учебную группу, например КРТ4-21Б. Можно сохранить её в профиле.',
    'weekday': 'На какой день показать расписание? Например: завтра, пн или 14.12.2026.',
    'teacher_name': 'Укажи фамилию преподавателя. Можно написать «список преподавателей».',
    'room_number': 'Укажи номер аудитории, например 111.',
    'department_name': 'Укажи факультет. Можно написать «список факультетов».',
}
HELP = ('Помогу с расписанием групп и преподавателей, экзаменами, аудиториями, '
        'корпусами и контактами. Есть справка о библиотеке, стипендиях, '
        'пропусках, пересдачах и документах.\n\n'
        'Например:\n«Какие завтра пары?»\n«Почта Ветрова»\n'
        '«Где аудитория 111?»\n«Как пересдать экзамен?»\n\n'
        'Группу беру из профиля, если ты не указал другую. Для отмены уточнения напиши «отмена».')
UNKNOWN = ('Я не смог однозначно определить запрос. '
           'Помогаю с университетскими вопросами: расписанием, аудиториями, '
           'контактами и справочной информацией. Уточни вопрос или напиши «помощь».')


def make_result(text, status, category='other', action='unknown', confidence=None):
    return dict(text=text, status=status, category=category, action=action, confidence=confidence)


class Agent:
    def __init__(self):
        self.profile_group = None
        self.reset()

    def reset(self):
        self.schedule = self.pending = self.context = self.selection = None
        self.topic = self.detail_needed = self.last_result = None

    def _missing_field(self, action, params):
        return next((f for f in REQUIRED_FIELDS[action] if params.get(f) is None), None)

    def _execute(self, action, params, category, confidence=None, group_source=None):
        records = execute_action(action, **params)
        self.detail_needed = self.topic = None
        self.schedule = None
        if action in SCHEDULE_ACTIONS:
            self.schedule = dict(action=action, params=params.copy(), group_source=group_source,
                                 records=records, selection=self.selection, index=None)
        self.context = dict(action=action, params=params.copy(), records=records)
        status = 'answered' if records else 'not_found'
        if action in PROFILE_GROUP_ACTIONS and params.get('group_name') not in groups():
            return make_result(
                f"Группа {params.get('group_name')} не найдена в базе. "
                'Группу из профиля вместо неё не подставляю. Напиши «список групп» или проверь обозначение.',
                'not_found', category, action, confidence)
        answer = format_results(action, records, params)
        if action in SCHEDULE_ACTIONS:
            target = params.get('group_name') or params.get('teacher_name')
            heading = f"{target} · {DAY_NAMES[params['weekday']]}\n"
            note = ('\n\nВ базе только первая учебная неделя. Это её шаблон для выбранного дня; '
                    'календарные изменения и отмены здесь не подтверждаются.')
            choice = self.selection
            if choice == 'count':
                answer = f'В базе на этот день занятий: {len(records)}.'
            elif records and choice is not None:
                route = isinstance(choice, tuple)
                number = choice[1] if route else choice
                number = len(records) if number == 'last' else number
                if 1 <= number <= len(records):
                    self.schedule['index'] = number - 1
                    record = records[number - 1]
                    answer = format_results(action, [record], params)
                    if route:
                        rooms = execute_action('find_classroom', room_number=record['classroom'])
                        answer += '\n\n' + format_results('find_classroom', rooms, {})
                else:
                    answer = f'В базе на этот день занятий: {len(records)}. Пары №{number} в списке нет.'
                    status = 'not_found'
            answer = heading + answer + note
        if action == 'get_exam_schedule':
            answer = f"Экзамены группы {params['group_name']}\n" + answer
            answer += '\n\nПоказаны даты, записанные в базе; актуальность сессии уточни в учебном отделе.'
        if action == 'get_buildings' and self.selection:
            selected = [r for r in records if normalize(self.selection) in normalize(r['name'])]
            if selected:
                answer = format_results(action, selected, params)
            else:
                answer = 'Такой корпус не найден. Доступные корпуса:\n\n' + answer
                status = 'not_found'
        return make_result(answer, status, category, action, confidence)

    def _start_action(self, action, params, category, confidence=None, group_source=None):
        params = params.copy()
        if action in PROFILE_GROUP_ACTIONS:
            if group_source == 'profile':
                params['group_name'] = self.profile_group
            elif not params.get('group_name') and self.profile_group and group_source != 'explicit':
                params['group_name'], group_source = self.profile_group, 'profile'
            elif params.get('group_name') and group_source is None:
                group_source = 'explicit'
        if action in SCHEDULE_ACTIONS:
            params['week_type'] = 1
        missing = self._missing_field(action, params)
        if missing:
            self.pending = dict(kind='fields', action=action, params=params, category=category,
                                confidence=confidence, group_source=group_source,
                                selection=self.selection)
            return make_result(FIELD_QUESTIONS[missing], 'needs_info', category, action, confidence)
        self.pending = None
        return self._execute(action, params, category, confidence, group_source)

    def _validate_message(self, action, message):
        """Returns a clarification before executing anything ambiguous or unsupported."""
        text = normalize(message)
        if action in SCHEDULE_ACTIONS:
            if has(text, r'(?:следующ|предыдущ)\w* недел\w*') or text == 'на неделе':
                return make_result('В базе есть только шаблон первой недели. Укажи один день.',
                                   'unavailable', 'schedule', action)
            if extract_week_type(message) == 2:
                return make_result('Расписание второй учебной недели пока отсутствует в базе. '
                                   'Доступна только первая неделя.', 'unavailable', 'schedule', action)
            if has(normalize(message), r'четн\w*|нечетн\w*|числител\w*|знаменател\w*'):
                return make_result('В базе нет привязки к чётным и нечётным неделям. '
                                   'Есть только шаблон первой учебной недели.', 'unavailable', 'schedule', action)
            info = date_info(message)
            if info['error']:
                return make_result(info['error'], 'needs_info', 'schedule', action)
            if has(normalize(message), r'заканчива\w*|конец|окончани\w*|освобож\w*|свобод\w*'):
                return make_result('В базе есть время начала занятий, но нет времени окончания '
                                   'и длительности. Могу показать последнюю пару и время её начала.',
                                   'unavailable', 'schedule', action)
            if re.search(r'\b\d{1,2}:\d{2}\b', message):
                return make_result('Пока ищу расписание по дням, без фильтра по часу. '
                                   'Укажи день, и я покажу время начала занятий.',
                                   'unavailable', 'schedule', action)
        if action == 'get_exam_schedule':
            if date_info(message)['mentioned'] or teacher_matches(message):
                return make_result('Пока могу вывести все экзамены выбранной группы с датами из базы. '
                                   'Фильтр экзаменов по дню или преподавателю не поддерживается.',
                                   'unavailable', 'exams', action)
        if action in PROFILE_GROUP_ACTIONS and len(extract_groups(message)) > 1:
            return make_result('Вижу несколько групп. Укажи одну, для которой нужно расписание.',
                               'needs_info', 'schedule', action)
        if action == 'get_group_schedule' and extract_group(message) and teacher_matches(message):
            return make_result('В запросе указаны и группа, и преподаватель. '
                               'Пока могу показать их расписания отдельно. Укажи одну цель запроса.',
                               'needs_info', 'schedule', action)
        if action in PROFILE_GROUP_ACTIONS and not extract_group(message):
            if has(text, r'групп[ауы]\s+(?:\d+|[а-яa-z]+\d[\w-]*)'):
                return make_result('Не распознал обозначение группы. ' + FIELD_QUESTIONS['group_name'],
                                   'needs_info', 'schedule', action)
        if action in {'get_teacher_schedule', 'find_teacher'} and len(teacher_matches(message)) > 1:
            return make_result('Уточни одного преподавателя:\n' + '\n'.join(teacher_matches(message)),
                               'needs_info', 'teachers', action)
        if action == 'find_classroom' and len(extract_classrooms(message)) > 1:
            return make_result('Укажи одну аудиторию, чтобы я показал нужный маршрут.',
                               'needs_info', 'navigation', action)
        if action == 'find_department' and len(department_matches(message)) > 1:
            return make_result('Подходят несколько факультетов. Уточни название:\n' +
                               '\n'.join(department_matches(message)), 'needs_info', 'contacts', action)
        return None

    def _choose_entity(self, action, params, message, category, confidence):
        """Spelling suggestions require user confirmation; never replace an unknown ID."""
        field, choices = None, []
        group = params.get('group_name')
        if action in PROFILE_GROUP_ACTIONS and group and group not in groups():
            field = 'group_name'
            choices = [g for g in groups() if distance_one(group, g)]
        elif action in {'find_teacher', 'get_teacher_schedule'} and not params.get('teacher_name'):
            field = 'teacher_name'
            choices = teacher_suggestions(message)
        if field and len(choices) == 1:
            self.pending = dict(kind='confirm_entity', action=action, params=params.copy(),
                                category=category, confidence=confidence, field=field,
                                value=choices[0], selection=self.selection,
                                group_source='explicit' if field == 'group_name' else None)
            return make_result(f'Возможно, ты имеешь в виду {choices[0]}? Напиши «да» или уточни значение.',
                               'needs_info', category, action, confidence)
        return None

    def _continue_pending(self, message, item):
        pending = self.pending
        text = normalize(message).strip(' .!?')
        if pending['kind'] == 'complaint_draft':
            if item.get('type') in {'database', 'static', 'escalation'}:
                self.pending = None
                return self._respond_item(item, message)
            if len(message.strip()) < 12 or len(re.findall(r'[а-яa-z]{2,}', text)) < 3:
                return make_result('Опиши проблему одним или несколькими предложениями: что произошло '
                                   'и где. Для отмены напиши «отмена».', 'needs_info', action='complaint')
            self.pending = dict(kind='complaint_confirm', description=message.strip())
            return make_result('Текст обращения:\n' + message.strip() +
                               '\n\nЗарегистрировать его? Напиши «да» или «нет».',
                               'needs_info', action='complaint')
        if pending['kind'] == 'complaint_confirm':
            if text in {'да', 'давай', 'подтверждаю', 'отправляй'}:
                self.pending = None
                return self._register('complaint', pending['description'])
            if text in {'нет', 'не надо'}:
                self.pending = None
                return make_result('Обращение не отправлено. Можно написать новый вопрос.', 'cancelled')
            return make_result('Для регистрации обращения напиши «да», для отмены «нет».',
                               'needs_info', action='complaint')
        if pending['kind'] == 'intent_choice':
            choices = pending['choices']
            text = short_reply(text)
            word = selection(text)
            if isinstance(word, int) and lesson_reply(text):
                text = str(word)
            if text.isdecimal() and 1 <= int(text) <= len(choices):
                self.pending = None
                chosen = CLASSIFIER._result(choices[int(text)-1]['id'])
                return self._respond_item(chosen, pending['message'])
            if item.get('type') not in {'fallback', 'clarification'}:
                self.pending = None
                return self._respond_item(item, message)
            return make_result('Выбери номер темы или напиши один вопрос. Для отмены напиши «отмена».', 'needs_info')
        if pending['kind'] == 'confirm_entity':
            if text in {'да', 'ага', 'верно', 'точно', 'давай'}:
                self.pending = None
                params = pending['params'].copy()
                params[pending['field']] = pending['value']
                self.selection = pending.get('selection')
                return self._start_action(pending['action'], params, pending['category'], pending['confidence'])
            if text in {'нет', 'неверно', 'не он', 'не она'}:
                self.pending = {**pending, 'kind': 'fields'}
                self.pending['params'][pending['field']] = None
                return make_result(FIELD_QUESTIONS[pending['field']], 'needs_info')
            self.pending = {**pending, 'kind': 'fields'}
            self.pending['params'][pending['field']] = None
            return self._continue_pending(message, item)
        group, teacher = extract_group(message), extract_teacher(message)
        if pending['kind'] == 'schedule_target' or pending.get('action') in SCHEDULE_ACTIONS:
            if (group or teacher) and target_reply(message, group, teacher):
                action = 'get_group_schedule' if group else 'get_teacher_schedule'
                invalid = self._validate_message(action, message)
                if invalid:
                    return invalid
                self.selection = pending.get('selection')
                day = pending.get('weekday') or pending.get('params', {}).get('weekday')
                params = {'weekday': extract_weekday(message) or day,
                          'group_name' if group else 'teacher_name': group or teacher}
                suggestion = self._choose_entity(action, params, message, 'schedule', None)
                if suggestion:
                    return suggestion
                return self._start_action(action, params, 'schedule')
        if pending['kind'] == 'schedule_target':
            if day_reply(short_reply(message)):
                invalid = self._validate_message('get_group_schedule', message)
                if invalid:
                    return invalid
                pending['weekday'] = extract_weekday(message)
            elif item.get('type') != 'fallback':
                self.pending = None
                return self._respond_item(item, message)
            return make_result('Уточни, расписание какой группы или преподавателя тебе нужно. '
                               'Для отмены напиши «отмена».', 'needs_info', 'schedule', 'followup')
        action = pending['action']
        # A clear new question can interrupt slot filling, except a parameter-only reply.
        if action == 'find_classroom' and re.fullmatch(r'\d{1,4}[а-я]?', short_reply(message)):
            message = short_reply(message)
        extracted = extract_params(action, message)
        parameter_reply = self._parameter_reply(message, extracted)
        if not parameter_reply and item.get('type') not in {'fallback'}:
            if item.get('action') != action:
                self.pending = None
                return self._respond_item(item, message)
        invalid = self._validate_message(action, message)
        if invalid:
            return invalid
        params = pending['params'].copy()
        source = pending.get('group_source')
        if action in PROFILE_GROUP_ACTIONS:
            if extracted.get('group_name'):
                source = 'explicit'
            elif source == 'profile':
                params['group_name'] = self.profile_group
        if not parameter_reply and item.get('type') == 'fallback':
            suggestion = self._choose_entity(action, params, message, pending['category'], pending['confidence'])
            if suggestion:
                return suggestion
            missing = self._missing_field(action, params)
            prompt = FIELD_QUESTIONS[missing] if missing else 'Уточни запрос или напиши «отмена».'
            return make_result(prompt, 'unknown', pending['category'], action)
        params.update({k: v for k, v in extracted.items() if v is not None})
        self.selection = self._selection(message, action)
        if self.selection is None:
            self.selection = pending.get('selection')
        suggestion = self._choose_entity(action, params, message, pending['category'], pending['confidence'])
        if suggestion:
            return suggestion
        return self._start_action(action, params, pending['category'], pending['confidence'], source)

    def _parameter_reply(self, message, params):
        if not any(value is not None for value in params.values()):
            return False
        text = normalize(message)
        if day_reply(short_reply(text)):
            return True
        if params.get('group_name') or params.get('teacher_name'):
            return target_reply(text, params.get('group_name'), params.get('teacher_name'))
        if params.get('room_number') and re.fullmatch(r'\d{1,4}[а-я]?', text):
            return True
        return bool(params.get('department_name') and len(text.split()) <= 7)

    def _selection(self, message, action):
        text = normalize(message)
        if action in SCHEDULE_ACTIONS:
            chosen = selection(text)
            if chosen not in (None, 'count') and has(text, r'где|дойти|пройти|попасть|аудитор\w*'):
                return ('route', chosen)
            return chosen
        if action == 'get_buildings':
            match = re.search(r'\b(?:корпус\w*|здани[ея])\s+([а-я]+)', text)
            if match and match[1] not in {'есть', 'находится', 'университета', 'в', 'и'}:
                return match[1]
        return None

    def _respond_item(self, item, message):
        kind, intent = item.get('type'), item.get('intent')
        action, category, confidence = item.get('action'), item.get('category', 'other'), item.get('confidence')
        if kind == 'fallback':
            return make_result(UNKNOWN, 'unknown', confidence=confidence)
        if kind != 'social' or intent == 'library_hours':
            self.topic = self.detail_needed = self.context = self.schedule = None
            if item.get('id') in {'Q02', 'Q12', 'Q14'} or intent in {'library_help', 'library_hours'}:
                self.topic = 'library'
            elif item.get('id') in {'Q11', 'Q20'}:
                self.topic = 'scholarship'
        if kind == 'clarification':
            if intent in {'complaint_draft', 'complaint'}:
                self.pending = dict(kind='complaint_draft')
                return make_result('Опиши, что произошло и где. Затем я покажу текст обращения '
                                   'для подтверждения.', 'needs_info', action='complaint')
            if intent == 'multiple':
                self.pending = dict(kind='intent_choice', choices=item['choices'], message=message)
                text = 'Вижу несколько тем. С какой начнём?\n' + '\n'.join(
                    f"{i}. {choice['label']}" for i, choice in enumerate(item['choices'], 1))
                return make_result(text, 'needs_info')
            return make_result('Что нужно узнать о библиотеке: где она находится, часы работы, '
                               'оформление читательского билета или продление книги?', 'needs_info', 'library')
        if kind == 'unsupported':
            return make_result('У меня есть учебное расписание преподавателя, но оно не подтверждает '
                               'его свободное время. Могу показать расписание или часы консультаций.', 'unavailable')
        if kind == 'social':
            if intent == 'hello':
                return make_result('Привет! ' + HELP, 'answered', action='help')
            if intent == 'thanks':
                return make_result('Пожалуйста. Если нужен другой день или преподаватель, напиши.', 'answered', action='social')
            if intent == 'groups':
                return make_result('Группы в базе:\n' + '\n'.join(groups()), 'answered', 'schedule', 'list_groups')
            if intent == 'departments':
                return make_result('Факультеты в базе:\n' + '\n'.join(r['name'] for r in fetch_all(
                    'SELECT name FROM departments ORDER BY name')), 'answered', 'contacts', 'list_departments')
            if intent == 'library_hours':
                # The only verified hours are explicitly present in Q02, never generated.
                answer = CLASSIFIER.items_by_id.get('Q02', {}).get('answer', '')
                sentences = re.findall(r'[^.!?]+[.!?]?', answer)
                hours = [s.strip() for s in sentences if has(normalize(s), r'работает|час\w*')]
                return make_result('\n'.join(hours) if hours else 'Часы работы не указаны в базе.',
                                   'answered' if hours else 'not_found', 'library', 'question')
            return make_result(HELP, 'answered', action='help')
        if kind == 'escalation':
            return self._register(intent, message, confidence)
        self.selection = self._selection(message, action)
        if action not in SCHEDULE_ACTIONS:
            self.schedule = None
        if kind == 'static':
            self.context = None
            if item.get('id') == 'Q23':
                records = fetch_all('SELECT full_name FROM teachers ORDER BY full_name')
                return make_result('Преподаватели в базе:\n' + '\n'.join(r['full_name'] for r in records),
                                   'answered' if records else 'not_found', 'teachers', 'list_teachers', confidence)
            answer = item.get('answer')
            return make_result(answer or 'Проверенный ответ пока отсутствует в базе.',
                               'answered' if answer else 'not_found', category, 'question', confidence)
        if kind != 'database' or action not in REQUIRED_FIELDS:
            return make_result('Эта функция пока недоступна.', 'unavailable')
        invalid = self._validate_message(action, message)
        params = extract_params(action, message)
        if invalid:
            # Keep useful slots so the user can correct just the problematic part.
            if action == 'get_group_schedule' and extract_group(message) and teacher_matches(message):
                self.pending = dict(kind='schedule_target', weekday=extract_weekday(message))
                return invalid
            self.pending = dict(kind='fields', action=action, params=params, category=category,
                                confidence=confidence, group_source='explicit' if extract_groups(message)
                                or has(normalize(message), r'групп[ауы]\s+\d+') else None,
                                selection=self.selection)
            return invalid
        suggestion = self._choose_entity(action, params, message, category, confidence)
        if suggestion:
            return suggestion
        if action in PROFILE_GROUP_ACTIONS and not params.get('group_name'):
            # An explicitly mentioned but malformed group must not use the profile silently.
            if has(normalize(message), r'групп[ауы]\s+(?:\d+|[а-яa-z]+\d[\w-]*)'):
                self.pending = dict(kind='fields', action=action, params=params, category=category,
                                    confidence=confidence, group_source='explicit', selection=self.selection)
                return make_result('Не распознал обозначение группы. ' + FIELD_QUESTIONS['group_name'], 'needs_info')
        if action in {'get_teacher_schedule', 'find_teacher'} and not params.get('teacher_name'):
            text = normalize(message)
            candidate = re.search(r'(?:преподавател[а-я]*|почт[ауы]|email)\s+([а-я]{4,})', text)
            if candidate and candidate[1] not in {
                'преподаватель', 'преподавателя', 'завтра', 'сегодня', 'послезавтра',
                'пожалуйста', 'когда', 'какая', 'нужна', 'нужен', 'находится', 'всех'}:
                return make_result('Преподаватель с таким именем не найден в базе. '
                                   'Проверь фамилию или напиши «список преподавателей».',
                                   'not_found', category, action, confidence)
        return self._start_action(action, params, category, confidence)

    def _register(self, intent, description, confidence=None):
        request_id = register_request(request_type=intent, description=description)
        result = make_result(f'Обращение №{request_id} зарегистрировано.\n'
                             'Ответ сотрудника появится в чате после обработки обращения.',
                             'escalated', 'other', intent, confidence)
        # Server-only metadata binds the created request, including a confirmed draft.
        result.update(request_id=request_id, request_description=description)
        return result

    def _related(self, action, field, value, category):
        """Keep the original day and lesson when opening a related lookup."""
        schedule = self.schedule
        self.selection = None
        result = self._start_action(action, {field: value}, category)
        self.schedule = schedule
        return result

    def _followup(self, message, item):
        """Resolve fragments conservatively. Complete new questions use normal routing."""
        if item.get('reason') in {'foreign_domain', 'unsupported_instruction', 'unsupported_task', 'negated_request'}:
            return None
        if item.get('type') in {'escalation', 'static', 'social', 'unsupported', 'clarification'}:
            return None
        text = short_reply(message)
        if not text:
            return None
        topic = topic_reply(self.topic, text)
        if topic:
            target = CLASSIFIER.special(topic) if topic == 'library_hours' else CLASSIFIER._result(topic)
            return self._respond_item(target, message)

        ctx = self.context or {}
        current = ctx.get('action')
        rows = ctx.get('records', [])
        schedule = self.schedule
        params = schedule['params'] if schedule else {}
        group = extract_group(message)
        teacher = extract_teacher(message)
        date = date_info(message)
        action = item.get('action')
        day = date['weekday'] if date['mentioned'] else params.get('weekday')
        if group and target_reply(message, group=group):
            if current == 'get_exam_schedule':
                return self._respond_item(CLASSIFIER._result('Q10'), message)
            action = 'get_group_schedule'
        elif teacher and target_reply(message, teacher=teacher):
            if date['mentioned'] or current == 'get_teacher_schedule' or (
                    schedule and has(normalize(message), r'а у|теперь у')):
                action = 'get_teacher_schedule'
            else:
                return None
        elif group or teacher or len(extract_groups(message)) > 1 or teacher_matches(message):
            return None

        if schedule and lesson_reply(text) and action == 'find_classroom':
            action = schedule['action']
        elif current == 'find_classroom' and re.fullmatch(r'(?:номер )?\d{1,4}[а-я]?', text):
            return self._respond_item(CLASSIFIER._result('Q01'), text.split()[-1])
        if schedule and params.get('group_name') and action == 'get_exam_schedule' and not has(text, r'мо\w*|нашей|у нас|у меня'):
            invalid = self._validate_message(action, message)
            if invalid:
                return invalid
            return self._start_action(action, {'group_name': params['group_name']}, 'exams',
                                      group_source=schedule['group_source'])
        request = detail(text)
        if schedule and request == 'room' and has(text, 'кабинет') and params.get('teacher_name'):
            request = 'teacher'
        if schedule and request == 'room' and has(text, 'кабинет') and current == 'find_classroom':
            request = 'teacher'
        if rows and current == 'find_classroom' and request == 'room':
            return make_result(format_results(current, rows, {}), 'answered', 'navigation', current)
        if rows and current in {'find_teacher', 'find_department'} and not (
                schedule and has(text, r'аудитори\w*|пара')):
            if request == 'room' and has(text, r'пройти|дойти|добраться|попасть|маршрут|туда|этаж\w*'):
                return self._related('find_classroom', 'room_number', rows[0]['office'], 'navigation')
            if request in {'teacher', 'room'} or (current == 'find_department' and text in ('часы работы', 'когда работает', 'кто декан')):
                return make_result(format_results(current, rows, {}), 'answered', item.get('category', 'contacts'), current)

        # A lesson detail must identify a single record, never the first by default.
        if schedule or current == 'get_exam_schedule':
            entries = schedule['records'] if schedule else rows
            index = schedule.get('index') if schedule else None
            if request and not (schedule and action in SCHEDULE_ACTIONS and (teacher or group)):
                if request == 'teacher' and params.get('teacher_name'):
                    return self._related('find_teacher', 'teacher_name', params['teacher_name'], 'teachers')
                if not entries:
                    return make_result('Для этого запроса нет записей. Уточни группу или день.', 'not_found')
                if index is None and len(entries) != 1:
                    if schedule:
                        self.detail_needed = request
                        return make_result(f'Какую пару ты имеешь в виду? Укажи номер от 1 до {len(entries)}.',
                                           'needs_info', 'schedule', 'followup')
                    return make_result('В расписании несколько экзаменов. Уточни фамилию или аудиторию.', 'needs_info')
                row = entries[index or 0]
                if request == 'teacher':
                    return self._related('find_teacher', 'teacher_name', row['teacher_name'], 'teachers')
                if request == 'room':
                    return self._related('find_classroom', 'room_number', row['classroom'], 'navigation')
                return make_result(format_results(schedule['action'] if schedule else current, [row], {}),
                                   'answered', 'schedule', schedule['action'] if schedule else current)

        date_only = day_reply(text)
        if current == 'get_exam_schedule' and date_only:
            return self._validate_message(current, message)
        # "His schedule" after a selected lesson refers to its teacher.
        if (schedule and not group and not teacher and not params.get('teacher_name')
                and has(text, 'его|ее|него|нее') and (date_only or action in SCHEDULE_ACTIONS)):
            index = schedule.get('index')
            if index is None and len(schedule['records']) != 1:
                self.selection = None
                return self._start_action('get_teacher_schedule', {'weekday': day}, 'schedule')
            teacher = schedule['records'][index or 0]['teacher_name']
            action = 'get_teacher_schedule'
        if current == 'find_teacher' and rows and not group and not teacher and (
                (date_only or (action == 'get_group_schedule' and has(text, 'расписание') and
                 not has(text, r'мо\w*|групп\w*|у нас|у меня'))) and not schedule or
                has(text, r'его|ее|него|нее|он|она') and
                (action in SCHEDULE_ACTIONS or is_date_followup(re.sub(r'\b(?:у него|у нее|он|она)\b', '', text)))):
            action = 'get_teacher_schedule'
            teacher = ctx['params']['teacher_name']
        if not schedule and not teacher and not group:
            return None
        use_profile = (schedule and not (group or teacher) and has(text, 'у меня|у нас')
                       and self.profile_group and (date_only or action == 'get_group_schedule'))
        if use_profile:
            action, group = 'get_group_schedule', self.profile_group

        # Do not let a previous target override an explicit new profile request.
        if has(text, r'мое|моей|моя|мою|мои|нашей|наша|групп\w*|преподавател\w*') and not (group or teacher):
            return None
        if action in SCHEDULE_ACTIONS and not (group or teacher):
            action = schedule['action']
        elif not (teacher or group):
            if action is not None or item.get('type') != 'fallback':
                return None
            if not (date_only or lesson_reply(text) or re.fullmatch(
                    r'сколько(?: их| всего)?|все(?: пары)?|целиком|полностью|повтори|раз|к скольки|'
                    r'во сколько заканчиваются|(?:на )?(?:всю |следующей |следующую |второй |вторая |первой |первую )?недел[еяию]|'
                    r'следующ(?:ая|ую)|предыдущ(?:ая|ую)|дальше', text)):
                return None
            action = schedule['action']
        invalid = self._validate_message(action, message)
        if invalid:
            return invalid
        chosen = self._selection(message, action)
        if lesson_reply(text) and re.search(r'\d+', text):
            chosen = int(re.search(r'\d+', text)[0])
            if has(text, r'где|аудитории'):
                chosen = ('route', chosen)
        if text in {'сколько', 'сколько всего'} or has(text, 'сколько их'):
            chosen = 'count'
        if text in ('повтори', 'раз') and schedule:
            chosen = schedule.get('selection')
        if schedule and has(text, r'следующая|следующую|предыдущая|предыдущую|дальше'):
            index = schedule.get('index')
            if index is None:
                return make_result('С какой пары начать? Укажи её номер.', 'needs_info', 'schedule', action)
            chosen = index if text.startswith('предыдущ') else index + 2
        self.selection = chosen
        source = None
        if action == 'get_group_schedule':
            values = dict(group_name=group or params.get('group_name'), weekday=day)
            source = 'profile' if use_profile else ('explicit' if group else schedule.get('group_source'))
        else:
            values = dict(teacher_name=teacher or params.get('teacher_name'), weekday=day)
        suggestion = self._choose_entity(action, values, message, 'schedule', None)
        if suggestion:
            return suggestion
        needed = self.detail_needed if (isinstance(chosen, int) or chosen == 'last') and not (group or teacher or date['mentioned']) else None
        result = self._start_action(action, values, 'schedule', group_source=source)
        if needed and result['status'] == 'answered':
            row = self.schedule['records'][self.schedule['index']]
            if needed == 'teacher':
                return self._related('find_teacher', 'teacher_name', row['teacher_name'], 'teachers')
            if needed == 'room':
                return self._related('find_classroom', 'room_number', row['classroom'], 'navigation')
        return result

    def _process(self, message):
        text = normalize(message).strip(' .!?')
        if text in {'/cancel', 'отмена', 'отменить', 'отмени', 'сброс', 'забудь', 'начнем заново'}:
            self.reset()
            return make_result('Текущий запрос отменён. Можно задать новый вопрос.', 'cancelled')
        if text in {'повтори', 'еще раз', 'повтори пожалуйста'} and self.last_result and (
                self.last_result['status'] in {'answered', 'needs_info', 'not_found'}):
            return self.last_result.copy()
        item = CLASSIFIER.classify(message)
        if self.pending:
            # Help, directories and social acknowledgements preserve an unfinished question.
            if item.get('type') == 'social' or item.get('id') == 'Q23':
                saved = self.pending
                response = self._respond_item(item, message)
                self.pending = saved
                return response
            return self._continue_pending(message, item)
        followup = self._followup(message, item)
        if followup is not None:
            return followup
        if day_reply(short_reply(message)):
            invalid = self._validate_message('get_group_schedule', message)
            if invalid:
                return invalid
            weekday = extract_weekday(message)
            self.selection = None
            if self.profile_group:
                return self._start_action('get_group_schedule', {'weekday': weekday}, 'schedule')
            self.pending = dict(kind='schedule_target', weekday=weekday)
            return make_result('Уточни, расписание какой группы или преподавателя тебе нужно.',
                               'needs_info', 'schedule', 'followup')
        group = extract_group(message)
        if group and item.get('type') == 'fallback' and self._parameter_reply(message, {'group_name': group}):
            return self._start_action('get_group_schedule', {'group_name': group, 'weekday': extract_weekday(message)}, 'schedule')
        return self._respond_item(item, message)

    def handle(self, message, default_group=None):
        self.profile_group = default_group or None
        start = time.perf_counter()
        if not isinstance(message, str) or not message.strip() or len(message) > 2000:
            outcome = make_result('Напиши вопрос длиной от 1 до 2000 символов.', 'unknown')
        else:
            try:
                outcome = self._process(message.strip())
            except Exception:
                self.reset()
                # No fabricated answers, SQL errors, local paths or stale success on failure.
                outcome = make_result('Не удалось получить данные. Попробуй ещё раз позже.', 'error')
        self.last_result = outcome.copy()
        try:
            log_event(category=outcome['category'], action=outcome['action'],
                      status=outcome['status'], confidence=outcome.get('confidence'),
                      duration_ms=(time.perf_counter() - start) * 1000)
        except Exception:
            pass
        return outcome['text']

    def report(self):
        return generate_report()
