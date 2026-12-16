import datetime as dt
from diary_parser import Lesson
import alerts


def test_schedule_map_detects_teacher_replacement():
    before = {"4": {"subject": "Английский язык", "teacher": ""}}
    after = {"4": {"subject": "Английский язык", "teacher": "Иванова Анна"}}
    changes = alerts.diff_schedule(before, after)
    assert any("Замена педагога" in line for line in changes)


def test_lesson_has_teacher_replacement_field():
    lesson = Lesson("2", "История", "§ 1")
    assert lesson.teacher_replacement == ""


def test_homework_updates_are_grouped_by_date():
    day1 = dt.date(2026, 12, 16)
    day2 = dt.date(2026, 12, 17)
    message = alerts.fmt_homework_updates([
        (day1, "Новое ДЗ", "Математика", ["тест"], "стр. 149–150"),
        (day1, "Новое ДЗ", "История", [], "§ 13, стр. 79–84"),
        (day2, "ДЗ изменили", "Английский язык", [], "упр. 6b"),
    ])
    assert message.count("Среда, 16.12") == 1
    assert message.count("Четверг, 17.12") == 1
    assert "• Новое: Математика [ВАЖНО: тест]" in message
    assert "• Новое: История" in message
    assert "• Изменено: Английский язык" in message
