"""Разбор текста недельного дневника e-schools.by в уроки и ДЗ по датам.

Работает по тексту страницы (не по HTML-разметке), поэтому не зависит от вёрстки.
Формат: заголовок дня "Понедельник 07.12.2026", затем уроки:
    1. Предмет
    <домашнее задание, если есть>
    08:30
"""
import datetime as dt
import re
from dataclasses import dataclass


@dataclass
class Lesson:
    number: str
    subject: str
    homework: str
    teacher_replacement: str = ""


DAY_RE = re.compile(
    r"^(Понедельник|Вторник|Среда|Четверг|Пятница|Суббота|Воскресенье)\s+(\d{2})\.(\d{2})\.(\d{4})$"
)
LESSON_RE = re.compile(r"^(\d{1,2})\.\s+(.+)$")
TIME_RE = re.compile(r"^\d{1,2}:\d{2}$")
MARK_RE = re.compile(r"^\d{1,2}(/\d{1,2})?$")  # одиночная отметка
SKIP = {"Начало", "Предмет", "Домашнее задание", "Отметка", "Сообщения классного руководителя"}


def parse_text(text: str) -> dict[dt.date, list[Lesson]]:
    days: dict[dt.date, list[Lesson]] = {}
    cur = None
    lesson = None
    expected = 1
    for raw in text.splitlines():
        line = raw.strip()
        if line == "Сообщения классного руководителя":
            lesson = None  # дальше идёт текст сообщения, это не ДЗ
            continue
        if not line or line in SKIP:
            continue
        m = DAY_RE.match(line)
        if m:
            day = dt.date(int(m.group(4)), int(m.group(3)), int(m.group(2)))
            cur = days.setdefault(day, [])
            lesson, expected = None, 1
            continue
        if cur is None:
            continue
        if TIME_RE.match(line):
            lesson = None
            continue
        m = LESSON_RE.match(line)
        if m and int(m.group(1)) == expected:
            lesson = Lesson(m.group(1), m.group(2), "")
            cur.append(lesson)
            expected += 1
            continue
        if lesson is not None and not MARK_RE.match(line):
            lesson.homework = f"{lesson.homework} {line}".strip()
    return days
