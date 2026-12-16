"""Школьные каникулы Беларуси на 2026/2027 учебный год (без дополнительных для младших классов)."""
import datetime as dt

HOLIDAYS = [
    ("🍂 Осенние", dt.date(2026, 11, 1), dt.date(2026, 11, 8)),
    ("❄️ Зимние", dt.date(2026, 12, 25), dt.date(2027, 1, 10)),
    ("🌱 Весенние", dt.date(2027, 3, 21), dt.date(2027, 3, 28)),
    ("☀️ Летние", dt.date(2027, 6, 1), dt.date(2027, 8, 31)),
]

def format_holidays(today: dt.date) -> str:
    lines = ["📅 Школьные каникулы в Беларуси · 2026/2027", ""]
    for name, start, end in HOLIDAYS:
        days = (end - start).days + 1
        if today < start:
            status = f"через {(start - today).days} дн."
        elif today <= end:
            status = f"идут сейчас · осталось {(end - today).days + 1} дн."
        else:
            status = "завершились"
        lines.append(f"{name}: {start:%d.%m.%Y} – {end:%d.%m.%Y} · {days} дн.\n   {status}")
    upcoming = next((h for h in HOLIDAYS if h[2] >= today), None)
    if upcoming:
        delta = max(0, (upcoming[1] - today).days)
        lines += ["", f"⏳ Ближайшие: {upcoming[0]}"]
        lines.append(f"До начала: {delta} дн." if delta else "Каникулы уже начались!")
    lines += ["", "Для отдельных выпускных классов летние сроки могут отличаться."]
    return "\n".join(lines)
