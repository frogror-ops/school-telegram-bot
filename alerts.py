"""Логика уведомлений: важные задания, утренний список, изменения в расписании."""
import datetime as dt
import re

# (шаблон, как назвать в сообщении). Проверяется по тексту домашнего задания.
BIG_PATTERNS = [
    (r"контрольн", "контрольная"),
    (r"контрол\w*\s+по\b", "контроль"),
    (r"самостоятельн", "самостоятельная"),
    (r"проверочн", "проверочная"),
    (r"диктант", "диктант"),
    (r"сочинени", "сочинение"),
    (r"изложени", "изложение"),
    (r"зач[её]т", "зачёт"),
    (r"экзамен", "экзамен"),
    (r"\bтест", "тест"),
    (r"\bопрос", "опрос"),
    (r"проект", "проект"),
    (r"реферат|доклад|презентаци", "доклад/презентация"),
    (r"лабораторн|практическ\w*\s+работ", "лабораторная/практическая"),
    (r"наизусть", "выучить наизусть"),
    (r"принест|принеси|принос|взять с собой|иметь с собой", "принести"),
    (r"\bсдать\b|сдача", "сдать"),
]
# "Дописать контроль" это доделать уже написанную работу, а не новая контрольная
IGNORE = re.compile(r"допис\w*\s+контрол\w*", re.I)

_COMPILED = [(re.compile(p, re.I), label) for p, label in BIG_PATTERNS]


def big_labels(homework: str) -> list[str]:
    text = IGNORE.sub("", homework or "")
    out = []
    for rx, label in _COMPILED:
        if rx.search(text) and label not in out:
            out.append(label)
    return out


def big_tasks(lessons) -> list[tuple]:
    """[(урок, [метки])] для уроков с важными заданиями."""
    res = []
    for l in lessons:
        labels = big_labels(l.homework)
        if labels:
            res.append((l, labels))
    return res


def fmt_big(title: str, lessons) -> str | None:
    items = big_tasks(lessons)
    if not items:
        return None
    lines = [title]
    for l, labels in items:
        lines.append(f"• {l.subject} [{', '.join(labels)}]: {l.homework}")
    return "\n".join(lines)


def bring_list(lessons) -> list[str]:
    """Что взять с собой: форма на физру и предметы из ДЗ со словом 'принести'."""
    items = []
    for l in lessons:
        if "физическая культура" in l.subject.lower():
            items.append("спортивная форма (физкультура)")
        if re.search(r"принест|принеси|принос|взять с собой|иметь с собой", l.homework or "", re.I):
            items.append(f"{l.subject}: {l.homework}")
    return items


def fmt_morning(day_title: str, lessons) -> str:
    lines = [f"Доброе утро! Сегодня {day_title}.", "", "Уроки:"]
    for l in lessons:
        lines.append(f"{l.number}. {l.subject}")
    hw = [l for l in lessons if l.homework]
    if hw:
        lines += ["", "Домашка на сегодня:"]
        lines += [f"• {l.subject}: {l.homework}" for l in hw]
    bring = bring_list(lessons)
    if bring:
        lines += ["", "Взять с собой:"]
        lines += [f"• {b}" for b in bring]
    big = fmt_big("Важное сегодня:", lessons)
    if big:
        lines += ["", big]
    return "\n".join(lines)


def schedule_map(lessons) -> dict[str, dict[str, str]]:
    """Снимок предметов и заменённых педагогов по номеру урока."""
    return {
        l.number: {
            "subject": l.subject,
            "teacher": getattr(l, "teacher_replacement", "") or "",
        }
        for l in lessons
    }


def diff_schedule(old: dict, new: dict) -> list[str]:
    """Сравнивает и предметы, и сведения о замене педагога."""
    lines = []
    for n in sorted(set(old) | set(new), key=lambda x: int(x)):
        before, after = old.get(n), new.get(n)
        if before is None and after is not None:
            subject = after.get("subject", "") if isinstance(after, dict) else str(after)
            lines.append(f"Добавили: {n}. {subject}")
            continue
        if after is None and before is not None:
            subject = before.get("subject", "") if isinstance(before, dict) else str(before)
            lines.append(f"Убрали: {n}. {subject}")
            continue
        if before is None or after is None:
            continue
        # Поддержка старого формата сохранённого schedule_state.json (строки).
        if not isinstance(before, dict):
            before = {"subject": str(before), "teacher": ""}
        if not isinstance(after, dict):
            after = {"subject": str(after), "teacher": ""}
        old_subject, new_subject = before.get("subject", ""), after.get("subject", "")
        old_teacher, new_teacher = before.get("teacher", ""), after.get("teacher", "")
        if old_subject != new_subject:
            lines.append(f"Замена предмета: {n}. {old_subject} → {new_subject}")
        if old_teacher != new_teacher and new_teacher:
            lines.append(f"Замена педагога: {n}. {new_subject or old_subject} → {new_teacher}")
    return lines


def fmt_homework_updates(items: list[tuple[dt.date, str, str, list[str], str]]) -> str:
    """Группирует новые/изменённые задания по дате, не повторяя дату у каждого урока.

    Элемент: (дата, тип изменения, предмет, важные метки, текст ДЗ).
    """
    if not items:
        return ""

    weekdays = [
        "Понедельник", "Вторник", "Среда", "Четверг",
        "Пятница", "Суббота", "Воскресенье",
    ]
    by_day: dict[dt.date, list[tuple[str, str, list[str], str]]] = {}
    for day, kind, subject, labels, homework in items:
        by_day.setdefault(day, []).append((kind, subject, labels, homework))

    lines = ["📚 Обновления домашнего задания", ""]
    for day in sorted(by_day):
        lines.append(f"{weekdays[day.weekday()]}, {day:%d.%m}")
        for kind, subject, labels, homework in by_day[day]:
            status = "Новое" if kind == "Новое ДЗ" else "Изменено"
            mark = f" [ВАЖНО: {', '.join(labels)}]" if labels else ""
            lines.append(f"• {status}: {subject}{mark}")
            lines.append(f"  {homework}")
        lines.append("")
    return "\n".join(lines).strip()
