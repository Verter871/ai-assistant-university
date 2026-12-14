"""Short replies have meaning only inside a matching conversation."""
import re

from nlp import has, normalize
from parser import GROUP_RE, is_date_followup, surname_forms

POLITE = (r'а|и|ну|тогда|теперь|давай|лучше|нет|да|пожалуйста|можно|можешь|'
          r'скажи|покажи|подскажи|мне|дай|скинь|хочу|узнать|все-таки|именно|еще')


def short_reply(message):
    text = normalize(message)
    return re.sub(r'\s+', ' ', re.sub(r'\b(?:' + POLITE + r')\b|[,!?]', ' ', text)).strip(' .')


def target_reply(message, group=None, teacher=None):
    """Allow only an identifier, a date and conversational filler."""
    rest = short_reply(message)
    if group:
        rest = GROUP_RE.sub('', rest)
        rest = re.sub(r'\b(?:я|из|у|моя|моей|группа|группы|группу|для|учусь)\b', ' ', rest)
    if teacher:
        names = surname_forms(teacher.split()[0]) | set(normalize(teacher).split())
        rest = re.sub(r'\b(?:у|для|про|преподаватель|преподавателя|' + '|'.join(map(re.escape, names)) + r')\b', ' ', rest)
    rest = normalize(rest).strip(' .-')
    return not rest or is_date_followup(rest)


def day_reply(text):
    rest = re.sub(r'\b(?:что|будет|там|у него|у нее|у меня|у нас|или|по парам|сколько их)\b', ' ', text)
    return is_date_followup(rest)


def lesson_reply(text):
    stem = r'(?:перв|втор|трет|четверт|пят|шест|седьм|восьм|девят|десят|последн)'
    ending = r'(?:ая|ую|ой|ое|ей|ье|ья|ью|ьей|яя|юю|ее|ий|ый)'
    return re.fullmatch(r'(?:(?:на|во?|когда|во сколько|номер|у кого|кто ведет|где|какая|что на|что за|кто на|кто будет вести|в какой аудитории) )?'
                        r'(?:\d{1,2}(?:-?(?:я|ая|ой|ю|ую))?|' + stem + ending + r')'
                        r'(?: пар[аыуе]| заняти[еяи])?', text)


def lesson_number(text):
    number = re.search(r'\b(\d{1,2})(?:-?(?:я|ая|ой|ю|ую))?\s+(?:пар[аыуе]|заняти[ея])\b', text)
    if number:
        return int(number[1])
    for n, stem in enumerate(('перв', 'втор', 'трет', 'четверт', 'пят', 'шест', 'седьм',
                              'восьм', 'девят', 'десят', 'последн'), 1):
        # Do not mistake "в пятницу пары" or "в четверг пары" for an ordinal.
        if has(text, stem + r'(?:ая|ую|ой|ое|ей|ье|ья|ью|ьей|яя|юю|ее|ий|ый)(?:\s+(?:пар[аыуе]|заняти[еяи]))?') and not has(text, stem + r'\w*\s+недел\w*'):
            return 'last' if stem == 'последн' else n
    return None


def selection(text):
    if has(text, r'сколько\s+(?:(?:у нас|у меня|всего|там|будет|сегодня|завтра)\s+)*(?:пар|занятий)|количество\s+(?:пар|занятий)'):
        return 'count'
    if has(text, r'к скольки|во сколько начинаются (?:пары|занятия)'):
        return 1
    return lesson_number(text)


def detail(text):
    if re.fullmatch(r'(?:(?:в какой|в какой она|в какую|какая|где|где находится|где будет|в каком|какой|где эта|где эта самая) )?'
                    r'(?:аудитори[яию]|кабинет|корпус|этаж|она|это|пара)|'
                    r'где(?: это| именно| она| она находится| проходит| будет| будет пара)?|'
                    r'(?:как )?(?:туда |до нее |до него )?(?:дойти|попасть|пройти|добраться)(?: туда| до нее| до него)?|'
                    r'в какой аудитории она|на каком этаже|маршрут|адрес|как туда|куда идти|как найти|где находится', text):
        return 'room'
    if re.fullmatch(r'(?:(?:какая|какой|какие|когда|где|как|кто|у кого|во сколько) )?'
                    r'(?:(?:у него|у нее|его|ее|он|она|с ним|с ней) )?'
                    r'(?:почт[ауы]|контакты|email|e-mail|кабинет|консультаци[ияю]|принимает|'
                    r'преподаватель|ведет(?: пару)?|будет вести|связаться|написать|найти)'
                    r'(?: у него| у нее| преподавателя| с ним| с ней| ему| ей)?|'
                    r'где (?:он|она)(?: находится)?|кто (?:он|она)|почта у кого', text):
        return 'teacher'
    if re.fullmatch(r'во сколько(?: начало| она| начинается)?|когда начало|что за пара|какой предмет|время|когда она|когда начинается', text):
        return 'lesson'
    return None


def topic_reply(topic, text):
    if topic == 'library':
        if re.fullmatch(r'(?:часы|время|режим|график)(?: работы)?|(?:когда|до скольки|во сколько|как|со скольки) (?:она )?(?:открыта|работает|закрывается|открывается)|до скольки', text):
            return 'library_hours'
        if (detail(text) == 'room' and not has(text, 'он|него')) or text in ('расположение', 'местоположение', 'где она находится'):
            return 'Q12'
        if re.fullmatch(r'(?:как )?(?:(?:туда |в нее )?записаться(?: туда)?|(?:оформить |получить |сделать )?(?:билет|читательский билет)|оформление читательского билета)', text):
            return 'Q02'
        if text in ('продление', 'продление книги', 'как продлить', 'как ее продлить'):
            return 'Q14'
    if topic == 'scholarship':
        if re.fullmatch(r'(?:как получить |условия )?повышенн(?:ая|ую|ой)', text):
            return 'Q20'
        if text in ('сколько', 'размер', 'когда', 'когда платят', 'когда выплата', 'обычная', 'базовая'):
            return 'Q11'
