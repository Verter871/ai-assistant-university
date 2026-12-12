"""Small, deterministic Russian normalizer. Never fuzzy-correct identifiers."""
import re
import unicodedata

# Only observed, unambiguous spelling/slang substitutions. No arbitrary word guessing.
ALIASES = {
    'расписаниее': 'расписание', 'расписанние': 'расписание',
    'расписние': 'расписание', 'расписнаие': 'расписание',
    'расписанияе': 'расписание', 'расписанеи': 'расписание',
    'распис': 'расписание', 'расписон': 'расписание', 'расписуха': 'расписание',
    'расписанье': 'расписание',
    'расписане': 'расписание', 'распесание': 'расписание',
    'расписаниею': 'расписание', 'расписаньице': 'расписание',
    'завтро': 'завтра', 'завтр': 'завтра', 'зфтра': 'завтра',
    'севодня': 'сегодня', 'седня': 'сегодня', 'сёдня': 'сегодня',
    'сегодняшнее': 'сегодняшнее', 'послезавтро': 'послезавтра',
    'понеделник': 'понедельник', 'панедельник': 'понедельник',
    'вторнк': 'вторник', 'пятнецу': 'пятницу',
    'препод': 'преподаватель', 'препода': 'преподавателя',
    'преподу': 'преподавателю', 'преподы': 'преподаватели',
    'преподов': 'преподавателей', 'преподователь': 'преподаватель',
    'преподователя': 'преподавателя', 'преподаватля': 'преподавателя',
    'аудитрия': 'аудитория', 'аудиториюю': 'аудиторию',
    'аудитори': 'аудитория', 'аудиторя': 'аудитория',
    'библеотека': 'библиотека', 'библеотеку': 'библиотеку',
    'библиатека': 'библиотека', 'библиотка': 'библиотека',
    'степендия': 'стипендия', 'стипуха': 'стипендия',
    'степуха': 'стипендия', 'стипуху': 'стипендию',
    'деканад': 'деканат', 'диканат': 'деканат',
    'экзамин': 'экзамен', 'экзы': 'экзамены', 'экз': 'экзамен',
    'кансультация': 'консультация', 'консультацыя': 'консультация',
    'пж': 'пожалуйста', 'пжлст': 'пожалуйста', 'плиз': 'пожалуйста',
    'чо': 'что', 'че': 'что', 'чё': 'что', 'щас': 'сейчас',
    'скок': 'сколько', 'спс': 'спасибо', 'здарова': 'привет',
    'скиньте': 'покажите', 'электронку': 'почту', 'мыло': 'почта',
}
KEYBOARD = str.maketrans(
    "qwertyuiop[]asdfghjkl;'zxcvbnm,.",
    'йцукенгшщзхъфывапролджэячсмитьбю')
LAYOUT_ANCHORS = re.compile(
    r'\b(?:распис\w*|пар[аыу]|аудитор\w*|библиотек\w*|стипенд\w*|'
    r'преподав\w*|почт[ауы]|декан\w*|экзамен\w*|привет|спасибо)\b')


def normalize(message):
    text = unicodedata.normalize('NFKC', str(message)).casefold().replace('ё', 'е')
    text = re.sub('[\u200b-\u200f\ufeff]', '', text)
    text = re.sub(r'\bno(?=\s*\d)', 'номер', text)
    text = re.sub('[‐‑‒–—−]', '-', text)
    # Correct a whole mistyped keyboard layout only with a domain anchor.
    if not re.search('[а-я]', text) and re.search('[a-z]', text):
        candidate = text.translate(KEYBOARD)
        if LAYOUT_ANCHORS.search(candidate):
            text = candidate
    text = re.sub(r'[а-яa-z]+', lambda m: ALIASES.get(m[0], m[0]), text)
    return re.sub(r'\s+', ' ', text).strip()


def has(text, pattern):
    """All semantic rules use token boundaries, never arbitrary substrings."""
    return bool(re.search(r'(?<!\w)(?:' + pattern + r')(?!\w)', text))


def distance_one(left, right):
    """Levenshtein <=1, also one adjacent transposition; suggestions only."""
    if left == right:
        return True
    if abs(len(left) - len(right)) > 1:
        return False
    if len(left) == len(right):
        indices = [i for i, (a, b) in enumerate(zip(left, right)) if a != b]
        return len(indices) == 1 or (len(indices) == 2 and
            indices[1] == indices[0] + 1 and
            left[indices[0]] == right[indices[1]] and
            left[indices[1]] == right[indices[0]])
    short, long = sorted((left, right), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))
