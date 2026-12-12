"""Validated entities and dates for a finite university knowledge domain."""
import re
from datetime import date, datetime, timedelta, timezone

from database import fetch_all
from nlp import normalize, has, distance_one

DAY_FORMS = {
    1: ('понедельник', 'понедельника', 'понедельнику', 'пн'),
    2: ('вторник', 'вторника', 'вторнику', 'вт'),
    3: ('среда', 'среду', 'среды', 'ср'),
    4: ('четверг', 'четверга', 'четвергу', 'чт'),
    5: ('пятница', 'пятницу', 'пятницы', 'пт'),
    6: ('суббота', 'субботу', 'субботы', 'сб'),
    7: ('воскресенье', 'воскресенья', 'вс'),
}
MONTHS = dict(zip(('января февраля марта апреля мая июня июля августа '
                   'сентября октября ноября декабря').split(), range(1, 13)))
GROUP_RE = re.compile(r'(?<!\w)([а-яa-z]{2,5})\s*(\d{1,2})\s*[- ]?\s*(\d{2})\s*([а-яa-z])(?!\w)', re.I)
HOMOGLYPHS = str.maketrans('ABCEHKMOPTXY', 'АВСЕНКМОРТХУ')


def today_moscow():
    # Fixed UTC+3 needs no optional Windows tzdata package.
    return datetime.now(timezone(timedelta(hours=3))).date()


def groups():
    return [r['group_name'] for r in fetch_all(
        'SELECT group_name FROM lessons UNION SELECT group_name FROM exams ORDER BY group_name')]


def extract_groups(message):
    text = normalize(message)
    return list(dict.fromkeys(''.join((m[1], m[2], '-', m[3], m[4])).upper()
                             .translate(HOMOGLYPHS) for m in GROUP_RE.finditer(text)))


def extract_group(message):
    found = extract_groups(message)
    return found[0] if len(found) == 1 else None


def surname_forms(surname):
    word = normalize(surname)
    forms = {word}
    if word.endswith(('ова', 'ева', 'ина')):
        forms.update(word[:-1] + x for x in ('ой', 'у', 'е', 'ою', 'ы'))
    elif word.endswith(('ов', 'ев', 'ин')):
        forms.update(word + x for x in ('а', 'у', 'ым', 'е'))
    elif word.endswith('ий'):
        forms.update(word[:-2] + x for x in ('ого', 'ому', 'им', 'ом'))
    return forms


def teacher_matches(message):
    words = set(re.findall(r'[а-я]+', normalize(message)))
    matches = [r['full_name'] for r in fetch_all('SELECT full_name FROM teachers ORDER BY full_name')
               if words & surname_forms(r['full_name'].split()[0])]
    if len(matches) > 1:
        full = [name for name in matches if set(normalize(name).split()) <= words]
        if len(full) == 1:
            return full
    return matches


def extract_teacher(message):
    matches = teacher_matches(message)
    return matches[0] if len(matches) == 1 else None


def teacher_suggestions(message):
    words = re.findall(r'[а-я]{5,}', normalize(message))
    result = []
    for row in fetch_all('SELECT full_name FROM teachers ORDER BY full_name'):
        if any(distance_one(w, form) for w in words
               for form in surname_forms(row['full_name'].split()[0])):
            result.append(row['full_name'])
    return result


def extract_classrooms(message):
    text = normalize(message)
    values = re.findall(r'(?<!\w)(?:аудитор[а-я]*|кабинет[а-я]*|ауд\.?|каб\.?)\s*(?:№|номер|n)?\s*(\d{1,4}[а-я]?)\b', text)
    if re.fullmatch(r'\d{1,4}[а-я]?', text):
        values = [text]
    if not values and has(text, r'где|найти|пройти|дойти'):
        # A bare room number after navigation words, never the number inside a group/date.
        rest = GROUP_RE.sub('', text)
        rest = re.sub(r'\d+[./-]\d+(?:[./-]\d+)?', '', rest)
        values = re.findall(r'(?<!\w)\d{3,4}(?!\w)', rest)
    return list(dict.fromkeys(values))


def extract_classroom(message):
    rooms = extract_classrooms(message)
    return rooms[0] if len(rooms) == 1 else None


def department_matches(message):
    text = normalize(message)
    result = []
    for row in fetch_all('SELECT name, head_name FROM departments ORDER BY name'):
        name = row['name']
        significant = [w for w in normalize(name).split() if len(w) >= 7 and w != 'факультет']
        # An inflected characteristic word is enough only if it identifies one department.
        if any(has(text, re.escape(w[:max(5, len(w)-3)]) + '[а-я]*') for w in significant):
            result.append(name)
        elif set(re.findall('[а-я]+', text)) & surname_forms(row['head_name'].split()[0]):
            result.append(name)
    return list(dict.fromkeys(result))


def extract_department(message):
    result = department_matches(message)
    return result[0] if len(result) == 1 else None


def date_info(message, today=None):
    """Never convert invalid, conflicting or unsupported dates to a plausible weekday."""
    text = normalize(message)
    today = today or today_moscow()
    weekdays, dates = [], []
    error = None
    for n, forms in DAY_FORMS.items():
        if has(text, '|'.join(forms)):
            weekdays.append(n)
    for token, offset in [('позавчера', -2), ('вчера', -1), ('сегодня', 0),
                          ('завтра', 1), ('послезавтра', 2)]:
        if has(text, token):
            dates.append(today + timedelta(days=offset))
    for match in re.finditer(r'\bчерез\s+(\d+)\s+д(?:ень|ня|ней)\b', text):
        offset = int(match[1])
        if offset > 366:
            error = 'Укажи дату в пределах ближайшего года.'
        else:
            dates.append(today + timedelta(days=offset))
    numeric = list(re.finditer(r'(?<!\d)(\d{1,2})[./](\d{1,2})(?:[./](\d{2,4}))?(?!\d)', text))
    named = list(re.finditer(r'\b(\d{1,2})\s+(' + '|'.join(MONTHS) + r')(?:\s+(\d{4}))?\b', text))
    iso = list(re.finditer(r'\b(\d{4})-(\d{2})-(\d{2})\b', text))
    for match in numeric + named + iso:
        try:
            if match in iso:
                year, month, day = map(int, match.groups())
            else:
                day = int(match[1])
                month = MONTHS[match[2]] if match in named else int(match[2])
                year = int(match[3]) if match[3] else today.year
                if year < 100:
                    year += 2000
            dates.append(date(year, month, day))
        except ValueError:
            error = 'Такой даты нет в календаре. Напиши, например, 14.12.2026.'
    range_requested = has(text, r'недел[юя]|всю\s+неделю|выходны[ех]|будни|каждый\s+день|месяц')
    if has(text, r'перв\w*\s+недел\w*|втор\w*\s+недел\w*|[12][- ]?(?:я|ой)?\s+недел\w*'):
        range_requested = False
    values = set(weekdays + [d.isoweekday() for d in dates])
    if len(set(dates)) > 1 or len(values) > 1:
        error = 'Вижу несколько дней или противоречивую дату. Укажи один день.'
    elif range_requested:
        error = 'Пока могу показать расписание на один день. Укажи день недели или дату.'
    elif has(text, r'через') and not re.search(r'через\s+\d+\s+д(?:ень|ня|ней)', text):
        error = 'Укажи конкретную дату или день недели.'
    return {'weekday': next(iter(values)) if len(values) == 1 else None,
            'date': dates[0].isoformat() if len(set(dates)) == 1 else None,
            'error': error, 'mentioned': bool(values or numeric or named or iso or range_requested or error)}


def extract_weekday(message):
    info = date_info(message)
    return info['weekday'] if not info['error'] else None


def extract_week_type(message):
    text = normalize(message)
    if has(text, r'(?:втор[а-я]*|2[- ]?(?:я|ой)?)\s+недел[а-я]*'):
        return 2
    if has(text, r'(?:перв[а-я]*|1[- ]?(?:я|ой)?)\s+недел[а-я]*'):
        return 1
    return None


def is_date_followup(message):
    text = normalize(message)
    if not date_info(text)['mentioned']:
        return False
    allowed = r'а|и|на|в|во|за|тогда|пожалуйста|давай|теперь|лучше|нет|сегодня|завтра|послезавтра|вчера|позавчера|через|день|дня|дней'
    allowed += '|' + '|'.join(w for forms in DAY_FORMS.values() for w in forms)
    allowed += '|' + '|'.join(MONTHS)
    return not re.sub(r'\b(?:' + allowed + r')\b|[\d\s./?!,;:-]', '', text)


def extract_params(action, message):
    params = {}
    if action in ('get_group_schedule', 'get_exam_schedule'):
        params['group_name'] = extract_group(message)
    if action in ('get_teacher_schedule', 'find_teacher'):
        params['teacher_name'] = extract_teacher(message)
    if action in ('get_group_schedule', 'get_teacher_schedule'):
        params['weekday'] = extract_weekday(message)
    if action == 'find_classroom':
        params['room_number'] = extract_classroom(message)
    if action == 'find_department':
        params['department_name'] = extract_department(message)
    return params
