"""Behavioural tests using read-only university data and isolated side effects."""
import json
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import agent
import parser
import database
from nlp import normalize

ROOT = Path(__file__).resolve().parents[1]
A, B = 'КРТ4-21Б', 'ТВН5-11Б'


class RecognitionTests(unittest.TestCase):
    def test_challenge_corpus(self):
        cases = json.loads((ROOT / 'tests/challenge_queries.json').read_text('utf-8'))
        for case in cases:
            with self.subTest(query=case['text'], expected=case['expected']):
                result = agent.CLASSIFIER.classify(case['text'])
                self.assertEqual(result.get('id') or result.get('intent'), case['expected'])

    def test_student_corpus(self):
        cases = json.loads((ROOT / 'tests/student_queries.json').read_text('utf-8'))
        for case in cases:
            with self.subTest(query=case['text'], expected=case['expected']):
                result = agent.CLASSIFIER.classify(case['text'])
                observed = result.get('id') or result.get('intent')
                self.assertEqual(observed, case['expected'])

    def test_format_variations(self):
        cases = json.loads((ROOT / 'tests/student_queries.json').read_text('utf-8'))
        for case in cases:
            if not case['expected'].startswith('Q'):
                continue
            for text in [case['text'].upper(), '  '+case['text']+'?!  ',
                         case['text'].replace(' ', '   ')]:
                with self.subTest(text=text):
                    result = agent.CLASSIFIER.classify(text)
                    self.assertEqual(result.get('id'), case['expected'])


class ParserTests(unittest.TestCase):
    def test_group_variations_and_unknown(self):
        for text in ['крт4-21б', 'КРТ4 – 21Б', 'КРТ 4 21 Б', 'КРТ421Б', 'KPT4-21Б']:
            with self.subTest(text=text):
                self.assertEqual(parser.extract_group(text), A)
        self.assertEqual(parser.extract_group('АБВ0-00А'), 'АБВ0-00А')
        self.assertIsNone(parser.extract_group(A+' '+B))

    def test_names_are_not_arbitrary_capitalized_words(self):
        for word in ['Расписание', 'Напиши', 'Сегодня', 'Понедельник', 'Привет', 'Громкость', 'Ветровка']:
            self.assertIsNone(parser.extract_teacher(word), word)
        for form in ['Ветров', 'Ветрова', 'Ветрову', 'Ветровым']:
            self.assertEqual(parser.extract_teacher(form), 'Ветров Арсений Павлович')
        for form in ['Ларина', 'Лариной', 'Ларину']:
            self.assertEqual(parser.extract_teacher(form), 'Ларина Софья Викторовна')
        self.assertIsNone(parser.extract_teacher('Ветров и Ларина'))

    def test_dates_are_deterministic(self):
        today = date(2026, 12, 12)
        for text, day in [('сегодня', 6), ('завтра', 7), ('послезавтра', 1), ('вчера', 5),
                          ('через 3 дня', 2), ('14.12.2026', 1), ('2026-12-14', 1),
                          ('14 декабря', 1), ('пн', 1), ('пт', 5)]:
            with self.subTest(text=text):
                info = parser.date_info(text, today)
                self.assertIsNone(info['error'])
                self.assertEqual(info['weekday'], day)

    def test_invalid_or_conflicting_dates(self):
        for text in ['31.02.2026', '29.02.2025', '12.13.2026', '00.12.2026',
                     'завтра и послезавтра', 'пн или вт', 'всю неделю',
                     '14.12.2026 во вторник', 'через 999999999 дней']:
            with self.subTest(text=text):
                self.assertIsNotNone(parser.date_info(text, date(2026, 12, 12))['error'])
        self.assertIsNone(parser.date_info('29.02.2028')['error'])

    def test_rooms_do_not_extract_group_or_dates(self):
        self.assertEqual(parser.extract_classroom('где 111'), '111')
        self.assertEqual(parser.extract_classroom('ауд. 111'), '111')
        self.assertIsNone(parser.extract_classroom('Где КРТ4-21Б'))
        self.assertIsNone(parser.extract_classroom('14.12.2026'))

    def test_keyboard_layout(self):
        self.assertEqual(normalize('hfcgbcfybt yf pfdnhf'), 'расписание на завтра')
        self.assertEqual(normalize('email'), 'email')


class DialogueTests(unittest.TestCase):
    def setUp(self):
        self.bot = agent.Agent()
        self.events = patch.object(agent, 'log_event').start()
        self.register = patch.object(agent, 'register_request', return_value=42).start()
        self.addCleanup(patch.stopall)

    def say(self, text, group=A):
        return self.bot.handle(text, default_group=group)

    def test_full_slot_conversation(self):
        self.say('Расписание', None)
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        self.say(A, None)
        self.assertEqual(self.bot.pending['params']['group_name'], A)
        self.say('пн', None)
        self.assertEqual(self.bot.last_result['status'], 'answered')
        self.assertIn('09:00', self.bot.last_result['text'])

    def test_profile_and_explicit_priority(self):
        self.say('расписание на пн')
        self.assertEqual(self.bot.schedule['params']['group_name'], A)
        self.say(f'А {B}?')
        self.assertEqual(self.bot.schedule['params']['group_name'], B)
        self.say('А на вт?')
        self.assertEqual(self.bot.schedule['params']['group_name'], B)
        self.say('мое расписание на ср')
        self.assertEqual(self.bot.schedule['params']['group_name'], A)

    def test_change_topic_while_pending(self):
        self.say('Расписание', None)
        self.say('Где библиотека?', None)
        self.assertIn('105', self.bot.last_result['text'])
        self.assertIsNone(self.bot.pending)

    def test_garbage_cannot_fill_pending_day(self):
        self.say('Расписание')
        self.say('В понедельник приготовь суп')
        self.assertEqual(self.bot.last_result['status'], 'unknown')
        self.assertIsNotNone(self.bot.pending)
        self.say('в понедельник')
        self.assertEqual(self.bot.last_result['status'], 'answered')

    def test_second_week_not_lost_during_clarification(self):
        self.say('Расписание')
        self.say('в понедельник второй недели')
        self.assertEqual(self.bot.last_result['status'], 'unavailable')
        self.say('в понедельник')
        self.assertEqual(self.bot.last_result['status'], 'answered')

    def test_invalid_date_then_correction(self):
        self.say('расписание на 31.02.2026')
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        self.say('14.12.2026')
        self.assertEqual(self.bot.last_result['status'], 'answered')
        self.assertEqual(self.bot.schedule['params']['weekday'], 1)

    def test_fuzzy_teacher_requires_confirmation(self):
        answer = self.say('почта Веторва')
        self.assertIn('Ветров', answer)
        self.assertNotIn('@', answer)
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        answer = self.say('да')
        self.assertIn('vetrov.a.p@magic.gl', answer)

    def test_fuzzy_group_requires_confirmation(self):
        self.say('расписание КРТ4-21В на пн')
        self.assertEqual(self.bot.pending['kind'], 'confirm_entity')
        self.assertIsNone(self.bot.schedule)
        self.say('да')
        self.assertEqual(self.bot.schedule['params']['group_name'], A)

    def test_unknown_entities_not_profile_substitution(self):
        self.say('расписание АБВ0-00А на пн')
        self.assertEqual(self.bot.last_result['status'], 'not_found')
        self.assertEqual(self.bot.schedule['params']['group_name'], 'АБВ0-00А')
        self.say('почта преподавателя Абракадаброва')
        self.assertNotIn('@', self.bot.last_result['text'])

    def test_multiple_intents_explicit_choice(self):
        self.say('расписание на пн и почта Ветрова')
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        self.assertEqual(self.bot.pending['kind'], 'intent_choice')
        choices = self.bot.pending['choices']
        chosen = next(i for i, c in enumerate(choices, 1) if c['id'] == 'Q07')
        self.say(str(chosen))
        self.assertEqual(self.bot.last_result['action'], 'find_teacher')
        self.assertIn('@', self.bot.last_result['text'])

    def test_same_surname_multiple_entities_not_first_match(self):
        with patch('parser.fetch_all', return_value=[{'full_name':'Иванов Иван Иванович'},
                                                    {'full_name':'Иванов Петр Петрович'}]):
            self.assertIsNone(parser.extract_teacher('Иванов'))

    def test_directory_can_help_pending_name(self):
        self.say('Контакты преподавателя')
        self.say('список преподавателей')
        self.assertIsNotNone(self.bot.pending)
        self.say('Лариной')
        self.assertIn('larina.s.v@magic.gl', self.bot.last_result['text'])

    def test_pronoun_context(self):
        self.say('расписание Ветрова на пн')
        self.say('а его почта?')
        self.assertIn('vetrov.a.p@magic.gl', self.bot.last_result['text'])

    def test_first_last_count_and_route_from_records(self):
        records = database.get_group_schedule(A, 1)
        self.say('первая пара в пн')
        self.assertIn(records[0]['subject'], self.bot.last_result['text'])
        self.assertNotIn(records[-1]['subject'], self.bot.last_result['text'])
        self.say('последняя пара в пн')
        self.assertIn(records[-1]['subject'], self.bot.last_result['text'])
        self.say('сколько пар в пн')
        self.assertIn(f'занятий: {len(records)}', self.bot.last_result['text'])
        self.say('где первая пара в пн')
        self.assertIn('Маршрут:', self.bot.last_result['text'])

    def test_no_invented_end_time(self):
        self.say('во сколько заканчиваются пары в пн')
        self.assertEqual(self.bot.last_result['status'], 'unavailable')

    def test_no_lessons_not_promised_day_off(self):
        self.say('пары в воскресенье')
        self.assertEqual(self.bot.last_result['status'], 'not_found')
        self.assertIn('не подтверждает', self.bot.last_result['text'])

    def test_multiple_groups_not_auto_selected(self):
        self.say(f'расписание {A} и {B} на пн')
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        self.assertIsNone(self.bot.schedule)

    def test_cancel_during_entity_confirmation(self):
        self.say('почта Веторва')
        self.say('отмена')
        self.assertIsNone(self.bot.pending)
        self.assertIsNone(self.bot.schedule)

    def test_social_not_registered_as_complaint(self):
        for text in ['ты тупой', 'ничего не работает', 'Как подать жалобу?', 'не нужен оператор']:
            self.say(text)
        self.register.assert_not_called()
        self.say('Зарегистрируй жалобу: не работает сайт')
        self.register.assert_called_once()

    def test_storage_errors_do_not_become_answers(self):
        with patch.object(agent, 'execute_action', side_effect=OSError('private-file-path')):
            self.say('пары в пн')
            self.assertEqual(self.bot.last_result['status'], 'error')
            self.assertNotIn('private-file-path', self.bot.last_result['text'])

    def test_logging_failure_does_not_break_answer(self):
        self.events.side_effect = OSError('log')
        self.say('почта Ветрова')
        self.assertEqual(self.bot.last_result['status'], 'answered')

    def test_empty_does_not_keep_stale_success(self):
        self.say('почта Ветрова')
        self.say('')
        self.assertEqual(self.bot.last_result['status'], 'unknown')
        self.say('x'*2001)
        self.assertEqual(self.bot.last_result['status'], 'unknown')

    def test_independent_sessions(self):
        other = agent.Agent()
        self.say('расписание на пн')
        self.assertIsNone(other.schedule)
        other.handle('А на вт?')
        self.assertIsNotNone(other.pending)

    def test_literal_sql_wildcards(self):
        self.assertEqual(database.find_teacher('%'), [])
        self.assertEqual(database.find_teacher('_'), [])
        self.assertEqual(database.find_department('%'), [])

    def test_all_groups_all_days_against_database(self):
        for group in parser.groups():
            for day, forms in parser.DAY_FORMS.items():
                with self.subTest(group=group, day=day):
                    bot = agent.Agent()
                    answer = bot.handle(f'Расписание {group} на {forms[0]}', default_group=A)
                    records = database.get_group_schedule(group, day)
                    self.assertEqual(bot.last_result['status'], 'answered' if records else 'not_found')
                    self.assertEqual(bot.schedule['params']['group_name'], group)
                    for row in records:
                        for key in ['subject', 'teacher_name', 'classroom', 'start_time']:
                            self.assertIn(row[key], answer)

    def test_all_teachers_all_days_against_database(self):
        for row in database.fetch_all('SELECT full_name FROM teachers'):
            name = row['full_name']
            for day, forms in parser.DAY_FORMS.items():
                with self.subTest(name=name, day=day):
                    bot = agent.Agent()
                    answer = bot.handle(f'Расписание преподавателя {name} на {forms[0]}', default_group=A)
                    records = database.get_teacher_schedule(name, day)
                    self.assertEqual(bot.last_result['status'], 'answered' if records else 'not_found')
                    self.assertEqual(bot.schedule['params']['teacher_name'], name)
                    for lesson in records:
                        for key in ['subject', 'group_name', 'classroom', 'start_time']:
                            self.assertIn(lesson[key], answer)

    def test_unresolved_multiple_groups_never_use_profile_after_date_reply(self):
        self.say(f'расписание {A} и {B} на пн')
        self.say('на вторник')
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        self.assertIsNone(self.bot.schedule)
        self.say(B)
        self.assertEqual(self.bot.schedule['params']['group_name'], B)

    def test_malformed_group_never_uses_profile(self):
        for text in ['расписание группы 123 на пн', 'расписание АБВ-13Б на пн']:
            bot = agent.Agent()
            bot.handle(text, default_group=A)
            self.assertNotEqual(bot.last_result['status'], 'answered')
            self.assertIsNone(bot.schedule)

    def test_quoted_or_negated_requests_have_no_side_effects(self):
        for text in ['Не передай жалобу сотруднику', 'Он сказал: соедини с оператором',
                     'не зарегистрируй обращение', 'Что значит «отправь жалобу»?']:
            self.say(text)
        self.register.assert_not_called()

    def test_unknown_text_cannot_mutate_known_slots(self):
        self.say(f'Расписание {B}')
        for text in ['картошка', 'суп в пн', 'почта Деда Мороза']:
            self.say(text)
            self.assertNotEqual(self.bot.last_result['status'], 'answered')
        self.say('отмена')
        self.assertIsNone(self.bot.pending)

    def test_no_silent_time_filter(self):
        self.say('расписание в пн на 10:00')
        self.assertEqual(self.bot.last_result['status'], 'unavailable')

    def test_complaint_draft_requires_confirmation(self):
        self.say('Хочу оставить жалобу')
        self.say('В аудитории 111 холодно и не закрывается окно')
        self.register.assert_not_called()
        self.assertEqual(self.bot.pending['kind'], 'complaint_confirm')
        self.say('да')
        self.register.assert_called_once_with(request_type='complaint',
            description='В аудитории 111 холодно и не закрывается окно')
        self.assertEqual(self.bot.last_result['request_id'], 42)
        self.assertEqual(self.bot.last_result['status'], 'escalated')

    def test_complaint_declined_does_not_write(self):
        self.say('Хочу оставить жалобу')
        self.say('В аудитории 111 холодно и не закрывается окно')
        self.say('нет')
        self.register.assert_not_called()
        self.assertIsNone(self.bot.pending)

    def test_rejected_suggestion_does_not_use_profile(self):
        self.say('расписание КРТ4-21В на пн')
        self.say('нет')
        self.say('на вторник')
        self.assertEqual(self.bot.last_result['status'], 'needs_info')
        self.assertIsNone(self.bot.schedule)

    def test_ui_service_prompts(self):
        expected = {
            'Покажи расписание моей группы': 'get_group_schedule',
            'Расписание преподавателя': 'get_teacher_schedule',
            'Помоги найти аудиторию': 'find_classroom',
            'Контакты преподавателя': 'find_teacher',
            'Расписание экзаменов': 'get_exam_schedule',
        }
        for text, action in expected.items():
            bot = agent.Agent()
            bot.handle(text, default_group=A)
            self.assertEqual(bot.last_result['action'], action, text)

    def test_first_week_does_not_mean_first_lesson(self):
        answer = self.say('Расписание КРТ4-21Б на понедельник первой недели')
        for row in database.get_group_schedule(A, 1):
            self.assertIn(row['subject'], answer)

    def test_exam_filter_not_silently_discarded(self):
        for text in ['Экзамены на завтра', 'Экзамены у Ветрова']:
            self.bot.reset()
            self.say(text)
            self.assertEqual(self.bot.last_result['status'], 'unavailable')

    def test_numbered_lesson_and_out_of_range(self):
        rows = database.get_group_schedule(A, 1)
        self.say('вторая пара в пн')
        self.assertIn(rows[1]['subject'], self.bot.last_result['text'])
        self.assertNotIn(rows[0]['subject'], self.bot.last_result['text'])
        self.say('9 пара в пн')
        self.assertEqual(self.bot.last_result['status'], 'not_found')


if __name__ == '__main__':
    unittest.main()
