"""Conservative intent recognition: semantic gates + TF-IDF ranking.

A nearest neighbour alone is never permission to answer. Conflicting supported
topics are returned as choices. Confidence is a heuristic score, not probability.
"""
import json
import re
from pathlib import Path
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from nlp import normalize, has
from parser import extract_group, extract_classroom, teacher_matches, GROUP_RE, DAY_FORMS, MONTHS

KB_PATH = Path(__file__).resolve().parent / 'data' / 'knowledge_base.json'
EXAMPLES = {
    'Q01': ['Где аудитория 210', 'Как пройти в кабинет 111', 'Где найти 304'],
    'Q02': ['Как получить читательский билет', 'Как записаться в библиотеку'],
    'Q03': ['Какие корпуса есть', 'Адрес корпуса Альфа', 'Где находится кампус'],
    'Q04': ['Какое расписание на завтра', 'Какие у меня пары в пн', 'Что у нас по учебе',
            'К скольки приходить на пары', 'Скинь расписание', 'Во сколько первая пара'],
    'Q05': ['Когда ведет занятия преподаватель', 'Расписание Ветрова на вторник'],
    'Q06': ['Как посмотреть свои баллы', 'Где мои оценки', 'Учебная успеваемость'],
    'Q07': ['Дай почту Ветрова', 'Когда консультация у Лариной', 'Контакты преподавателя'],
    'Q08': ['Какое наказание за нарушение правил университета', 'Правила внутреннего распорядка'],
    'Q09': ['Где деканат', 'Контакты факультета', 'Как найти декана'],
    'Q10': ['Когда экзамены', 'Расписание сессии', 'Когда зачет у нашей группы'],
    'Q11': ['Когда приходит стипендия', 'Размер стипендии', 'Когда стипуха'],
    'Q12': ['Где находится библиотека', 'Как пройти в библиотеку'],
    'Q13': ['Потерял пропуск что делать', 'Как восстановить учебный пропуск'],
    'Q14': ['Как продлить книгу', 'Просрочил возврат книги', 'Как вернуть библиотечную книгу'],
    'Q15': ['Как записаться на консультацию', 'Как договориться о встрече с преподавателем'],
    'Q16': ['Пропустил пару что делать', 'Не был на занятии', 'Как отработать пропущенную пару'],
    'Q17': ['Нужна справка об обучении', 'Где заказать справку студенту'],
    'Q18': ['Хочу уйти в академ', 'Как оформить академический отпуск'],
    'Q19': ['Не сдал экзамен что делать', 'Как пересдать зачет', 'Когда пересдача'],
    'Q20': ['Как получить повышенную стипендию', 'Условия повышенной стипендии'],
    'Q21': ['В расписании ошибка', 'Неверное расписание занятий', 'Пара не совпадает с расписанием'],
    'Q22': ['Как подать жалобу', 'Как пожаловаться на учебный процесс'],
    'Q23': ['Напиши всех преподавателей', 'Список преподавателей', 'Педсостав университета'],
}
LABELS = {
    'Q01': 'поиск аудитории', 'Q02': 'читательский билет', 'Q03': 'корпуса',
    'Q04': 'расписание группы', 'Q05': 'расписание преподавателя',
    'Q06': 'баллы и оценки', 'Q07': 'контакты преподавателя', 'Q08': 'правила университета',
    'Q09': 'деканат', 'Q10': 'экзамены', 'Q11': 'стипендия', 'Q12': 'где библиотека',
    'Q13': 'восстановление пропуска', 'Q14': 'продление книги',
    'Q15': 'запись на консультацию', 'Q16': 'пропущенные занятия',
    'Q17': 'справка об обучении', 'Q18': 'академический отпуск', 'Q19': 'пересдача',
    'Q20': 'повышенная стипендия', 'Q21': 'ошибка в расписании',
    'Q22': 'порядок подачи жалобы', 'Q23': 'список преподавателей',
}

# The lexical gate for factual lookups rejects unknown relationships such as
# "вкусное расписание" rather than answering because one domain noun matched.
LOOKUP_WORDS = set(('а и или но у в во на за к ко с со по до от для про о об это этот этой '
    'эту этого эти то вот там тут где куда как когда какой какая какое какие какого каком '
    'какую сколько скольки чего что кто есть будет будут был была сейчас сегодня завтра '
    'послезавтра вчера позавчера через день дня дней неделя неделю недели первой второй '
    'следующей следующую текущей эту числа число год года мне меня мой моя мое мои свою '
    'свои у нас наш наша наше нашей группу группы группу группой я мы нам вам вас ты он '
    'она его ее него нее они им пожалуйста привет здравствуйте добрый вечер утро день '
    'спасибо заранее подскажи подскажите скажи скажите покажи покажите дай дайте скинь '
    'напиши напишите можно можешь можете нужно нужен нужна надо хочу узнать посмотреть '
    'посмотреться узнать понять интересует интересуют помоги найти найтись добраться '
    'дойти пройти находится расположена расположен располагается адрес список всех все '
    'перечисли контакт контакты почта почту почты мейл email e mail консультация консультации '
    'консультацию время часы работает работы работаете прием приема ведет ведут учит '
    'проводит проходят проходит начинаются начинается начало начинается заканчиваются '
    'заканчивается окончание конец заканчивать освобожусь свободен свободное свободного '
    'количество пара пар пары пару паре парах учеба учебе учебу учебы учиться '
    'расскажи расскажите еще тогда теперь лучше нет номер n корпус аудитория кабинет '
    'альфа альфе альфу бета бете бету гамма гамме гамму расписание '
    'связаться такой такая приходить прийти приходим идти идем '
    'здорово слушай слушайте вообще пожалуйста скинуть моей моему моем бы ним ней '
    'нужны принимает приемные написать электронной электронную электронная электронный '
    'попасть туда этаж этаже из вести всего эта этом предмет по счету заблудился заблудилась дорога путь график наименование не та тот делать предметы дисциплины парам'
    ).split())
LOOKUP_WORDS.update(w for forms in DAY_FORMS.values() for w in forms)
LOOKUP_WORDS.update(MONTHS)
LOOKUP_STEMS = re.compile(r'^(?:расписани|заняти|учебн|преподавател|учител|профессор|групп|'
                         r'аудитор|кабинет|корпус|здани|кампус|университет|факультет|декан|'
                         r'контакт|консультаци|перв|последн|втор|трет|четверт|пят|шест|четн|нечетн|экзамен|зачет|'
                         r'сесси|недел|понедель|вторник|сред|четверг|пятниц|суббот|воскрес|'
                         r'сегодняшн|завтрашн|маршрут|рабоч|приемн|список|ауд$|каб$|числител|знаменател)')


def lookup_supported(text, teachers):
    cleaned = GROUP_RE.sub('', text)
    # Known surnames are resolved by the entity parser, including declensions.
    from parser import surname_forms
    allowed_names = set()
    for name in teachers:
        allowed_names.update(normalize(name).split())
        allowed_names.update(surname_forms(name.split()[0]))
    words = re.findall(r'[а-яa-z]+', cleaned)
    unknown = [w for w in words if w not in LOOKUP_WORDS and w not in allowed_names
               and not LOOKUP_STEMS.match(w)]
    if not unknown:
        return True
    # A name following "почта/преподаватель" can be unresolved. It will be
    # requested/confirmed, never queried with fuzzy or arbitrary wildcard matching.
    max_name_words = 3 if has(text, r'преподавател\w*') else 1
    if not teachers and len(unknown) <= max_name_words and has(text, r'почт[ауы]|email|преподавател\w*'):
        return all(re.search(r'(?:почт[ауы]|email|преподавател\w*)\s+(?:[а-я]+\s+){0,2}' + re.escape(w) + r'\b', text)
                   for w in unknown)
    return False


class QuestionClassifier:
    def __init__(self, threshold=0.45):
        with open(KB_PATH, encoding='utf-8') as stream:
            self.knowledge_base = json.load(stream)
        self.items_by_id = {i['id']: i for i in self.knowledge_base}
        self.threshold = max(0.45, threshold)
        self.texts, self.question_ids = [], []
        for item in self.knowledge_base:
            for phrase in [item['question'], *EXAMPLES.get(item['id'], [])]:
                self.texts.append(normalize(phrase))
                self.question_ids.append(item['id'])
        self.vectorizer = TfidfVectorizer(analyzer='char_wb', ngram_range=(3, 5), sublinear_tf=True)
        self.matrix = self.vectorizer.fit_transform(self.texts)

    def _result(self, question_id, score=0.96):
        result = self.items_by_id[question_id].copy()
        result.update(confidence=round(score, 3), reason='semantic_gate')
        return result

    def _fallback(self, score=0.0, reason='out_of_scope'):
        return dict(intent='unknown', category='other', type='fallback',
                    confidence=round(score, 3), reason=reason)

    def special(self, intent, kind='social'):
        return dict(intent=intent, category='other', type=kind, confidence=1.0)

    def classify(self, message):
        text = normalize(message)
        bare = text.strip(' .!?')
        if not text or len(text) > 2000:
            return self._fallback(reason='invalid_input')
        if bare in {'привет', 'здравствуй', 'здравствуйте', 'добрый день', 'добрый вечер', 'хай', 'ку'}:
            return self.special('hello')
        if bare in {'спасибо', 'спасибо большое', 'благодарю', 'ок', 'окей', 'понял', 'понятно', 'ясно'}:
            return self.special('thanks')
        if bare in {'помощь', '/help', 'что ты умеешь', 'что умеешь', 'что ты можешь', 'кто ты'}:
            return self.special('help')
        if bare in {'хочу оставить жалобу', 'хочу подать жалобу', 'зарегистрировать обращение',
                    'оставить обращение', 'зарегистрируй жалобу', 'отправь жалобу'}:
            return self.special('complaint_draft', 'clarification')
        if bare in {'список групп', 'какие группы есть', 'какие есть группы', 'покажи группы', 'учебные группы'}:
            return self.special('groups')
        if bare in {'список факультетов', 'какие факультеты есть', 'какие есть факультеты'}:
            return self.special('departments')

        # Text quoted as an example is not an executable user request.
        if has(text, r'игнорируй|игнорировать|system|prompt|инструкци[ию]|промпт|sql|drop|select|eval|exec'):
            return self._fallback(reason='unsupported_instruction')
        # Explicit foreign domain. Avoid corpus/case, library/package and pair/shoe homonyms.
        if has(text, r'погод\w*|суп\w*|борщ\w*|рецепт\w*|приготов\w*|гороскоп\w*|'
               r'анекдот\w*|стих\w*|сочинени\w*|биткоин\w*|крипт\w*|футбол\w*|'
               r'автобус\w*|поезд\w*|электрич\w*|самолет\w*|кино\w*|магазин\w*|'
               r'туфл\w*|ботин\w*|кроссов\w*|носк\w*|обув\w*|компьютер\w*|'
               r'телефон\w*|айфон\w*|python|javascript|numpy|react|steam|доллар\w*|'
               r'почта\s+россии|психолог\w*|блогер\w*|в\s+другой\s+библиотек\w*|для\s+игр\w*'):
            return self._fallback(reason='foreign_domain')
        if has(text, r'реши\w*|докажи\w*|сгенерируй|сочини|переведи|собрать|'
               r'напиши\s+(?:код|реферат|эссе|рецензи\w*|истори\w*|поздравлен\w*)|означает|перескажи|'
               r'ответы\s+на\s+экзамен\w*|за\s+деньги'):
            return self._fallback(reason='unsupported_task')
        if has(text, r'не\s+(?:нуж\w*|хочу|показывай|надо|перед\w*|отправ\w*|'
               r'регистр\w*|зарегистр\w*|соедин\w*|свяж\w*|переключ\w*)|без\s+расписания'):
            return self._fallback(reason='negated_request')

        direct = re.match(r'^(?:пожалуйста[, ]+)?(?:соедини|переключи|позови|свяжи)\b', bare)
        if direct and has(text, r'оператор\w*|сотрудник\w*|человек\w*'):
            return self.special('human', 'escalation')
        if bare in {'оператор', 'нужен оператор', 'сотрудник', 'хочу поговорить с человеком',
                    'хочу поговорить с сотрудником', 'связь с сотрудником'}:
            return self.special('human', 'escalation')
        if re.match(r'^(?:пожалуйста[, ]+)?(?:зарегистрируй|отправь|передай)\b', bare) and has(text, r'жалоб\w*|обращени\w*'):
            return self.special('complaint', 'escalation')

        teachers = teacher_matches(text)
        teacher_word = has(text, r'преподавател\w*|учител\w*|профессор\w*')
        group = extract_group(text)
        schedule = has(text, r'расписани\w*|пар[аыуе]?|пара[хм]|заняти[еяйях]+|учеб[ауые]|учиться')
        if group and has(text, r'предмет\w*|дисциплин\w*') and has(text, r'сегодня|завтра|будут|когда'):
            schedule = True
        contact = has(text, r'почт[ауы]|мейл|email|e-mail|контакт\w*|связаться|консультаци\w*') or (bool(teachers) and has(text, 'написать'))
        library = has(text, r'библиотек\w*|читательск\w*|библиотечн\w*')
        book = has(text, r'книг\w*|книжк\w*')
        navigation = has(text, r'где|найти|пройти|дойти|находит\w*|адрес\w*|располож\w*')
        candidates = set()

        # Specific procedural questions outrank the general topic within the same family.
        if has(text, r'пересда\w*|пересдать|не\s+сдал\w*|завалил\w*\s+экзамен\w*|академическ\w*\s+задолжен\w*'):
            candidates.add('Q19')
        elif has(text, r'экзамен\w*|зачет\w*|сесси\w*'):
            candidates.add('Q10')
        if has(text, r'стипенд\w*'):
            candidates.add('Q20' if has(text, r'повышенн\w*') else 'Q11')
        if has(text, r'академ(?:а|е|ом)?|академическ\w*\s+отпуск\w*'):
            candidates.add('Q18')
        if has(text, r'справк\w*') and has(text, r'обучени\w*|студент\w*|университет\w*|учеб\w*'):
            candidates.add('Q17')
        if has(text, r'пропуск\w*') and has(text, r'потер\w*|утер\w*|восстанов\w*|временн\w*|новый|забыл\w*'):
            candidates.add('Q13')
        if has(text, r'пропустил\w*|прогулял\w*|отработ\w*|пропуск|не\s+был\w*') and has(text, r'пар[аеыу]|заняти\w*|лекци\w*'):
            candidates.add('Q16')
        if has(text, r'балл\w*|оценк\w*|успеваемост\w*') and has(text, r'как|где|мои|свои|узнать|посмотреть|покажи|учебн\w*|предмет\w*|семестр\w*'):
            candidates.add('Q06')
        if has(text, r'внутренн\w*\s+распоряд\w*|правил\w*\s+университет\w*|санкци\w*|наказани\w*') and not candidates & {'Q13', 'Q16'}:
            if has(text, r'университет\w*|учебн\w*|нарушени\w*|внутренн\w*'):
                candidates.add('Q08')
        if re.fullmatch(r'хочу пожаловаться(?: на (?:организацию|проведение|отмену) (?:занятий|пар|лекций))?', bare):
            return self.special('complaint', 'clarification')
        if has(text, r'жалоб\w*|пожаловаться'):
            candidates.add('Q22')

        if library or book:
            if book and has(text, r'продл\w*|просроч\w*|вернуть|возврат\w*|срок\w*'):
                candidates.add('Q14')
            elif has(text, r'читательск\w*|записаться|зарегистрироваться|оформ\w*'):
                candidates.add('Q02')
            elif library and navigation:
                candidates.add('Q12')
            elif library and has(text, r'час\w*|работает|открыт\w*|закрыва\w*|режим'):
                return self.special('library_hours')
            else:
                return self.special('library_help', 'clarification')

        if has(text, r'ошиб\w*|неверн\w*|неправильн\w*|исправ\w*|не\s+совпада\w*|не\s+т[ао]\s+аудитор\w*') and schedule:
            candidates.add('Q21')
        if has(text, r'консультаци\w*|встреч\w*') and has(text, r'записа\w*|запис\w*|договор\w*'):
            candidates.add('Q15')
        if has(text, r'декан\w*|факультет\w*|приемная') and not candidates & {'Q17', 'Q18', 'Q19', 'Q22'}:
            candidates.add('Q09')
        if teacher_word and has(text, r'список|всех|все|перечисли|педсостав') or has(text, 'педсостав'):
            candidates.add('Q23')
        if contact and not candidates & {'Q09', 'Q15', 'Q23'} and not library:
            if teacher_word or teachers or has(text, r'почт[ауы]|email|e-mail|консультаци\w*'):
                candidates.add('Q07')
        if has(text, r'кабинет\w*') and teachers:
            candidates.add('Q07')
        if extract_classroom(text) or has(text, r'аудитор\w*|ауд|кабинет\w*'):
            if not candidates & {'Q09', 'Q07', 'Q21'} and not library:
                candidates.add('Q01')
        if has(text, r'корпус\w*|здани[еяй]+|кампус\w*') and not candidates & {'Q01', 'Q12', 'Q09', 'Q07'}:
            candidates.add('Q03')
        if schedule and not candidates & {'Q10', 'Q19', 'Q16', 'Q21', 'Q23', 'Q15'}:
            candidates.add('Q05' if (teachers or teacher_word) and not group else 'Q04')
        elif 'Q10' in candidates and has(text, r'и\s+расписани\w*\s+преподавател\w*'):
            candidates.add('Q05')
        if candidates & {'Q04', 'Q05'} and 'Q01' in candidates and not extract_classroom(text) and has(text, r'перв\w*|втор\w*|трет\w*|последн\w*|\d+[-я]*'):
            candidates.remove('Q01')
        if has(text, r'расписани\w*') and has(text, r'свобод\w*') and teacher_word:
            return self.special('teacher_free', 'unsupported')
        if not candidates and teachers:
            if has(text, r'кто|где|найти') or len(text.split()) <= 3:
                candidates.add('Q07')
        if candidates and candidates <= {'Q01', 'Q03', 'Q04', 'Q05', 'Q07', 'Q09', 'Q10'}:
            if not lookup_supported(text, teachers):
                # Department names are validated separately against the live directory.
                from parser import department_matches
                if candidates != {'Q09'} or not department_matches(text):
                    return self._fallback(reason='unsupported_relationship')
        if candidates & {'Q11', 'Q20'}:
            # A stipend noun in a story is not a request about eligibility or payments.
            if has(text, r'сни\w*|преврат\w*|летает|говорит|танц\w*|съел\w*|вкусн\w*'):
                return self._fallback(reason='unsupported_relationship')
        if len(candidates) > 1:
            return dict(type='clarification', intent='multiple', category='other', confidence=0.0,
                        choices=[{'id': key, 'label': LABELS[key]} for key in sorted(candidates)])
        if not candidates:
            return self._fallback()
        key = candidates.pop()
        if key not in self.items_by_id:
            return self._fallback(reason='missing_knowledge')
        # Ranking is diagnostic/supporting evidence, not an unrestricted fallback.
        similarities = cosine_similarity(self.vectorizer.transform([text]), self.matrix)[0]
        score = max(float(s) for s, q in zip(similarities, self.question_ids) if q == key)
        result = self._result(key)
        result['similarity'] = round(score, 3)
        return result
