"""Телеграм-бот для одного чата: расписание + ДЗ с e-schools.by.

- каждый день в DAILY_TIME (по умолчанию 14:50 МСК) пишет расписание и ДЗ
  на следующий учебный день
- раз в час проверяет, не добавили/изменили ли ДЗ на ближайшие дни,
  и пишет только новое
- команды: /today, /tomorrow, /id (/id работает в любом чате, чтобы узнать CHAT_ID)
- все остальные сообщения и команды из чужих чатов игнорируются
"""
import asyncio
import datetime as dt
import json
import logging
import os
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher
from aiogram.filters import Command
from aiogram.types import Message
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from dotenv import load_dotenv

import alerts
import eschools
import holidays
import weather

load_dotenv()

BOT_TOKEN = os.environ["BOT_TOKEN"]
CHAT_ID = int(os.environ["CHAT_ID"])
TZ = ZoneInfo(os.getenv("TZ", "Europe/Minsk"))
DAILY_TIME = os.getenv("DAILY_TIME", "14:50")
STATE_FILE = Path(os.getenv("STATE_FILE", "state.json"))
SCHEDULE_FILE = Path(os.getenv("SCHEDULE_FILE", "schedule_state.json"))
INFOHOUR_FILE = Path(os.getenv("INFOHOUR_FILE", "infohour_teacher.txt"))
VERSION_FILE = Path(os.getenv("VERSION_FILE", "data/version.txt"))
BOT_VERSION = "2026.12.16.3"
UPDATE_NOTES = [
    "исправлены переносы строк в расписании",
    "шаблон ведущего информационного часа больше не выводится как ФИО",
    "ошибки сайта больше не показывают технический текст",
    "проверка изменений расписания и замен запускается каждые 5 минут",
    "добавлены уведомления об обновлении бота",
]
MORNING_TIME = os.getenv("MORNING_TIME", "07:30")
LOOKAHEAD_DAYS = 7

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

bot = Bot(BOT_TOKEN)
dp = Dispatcher()

WEEKDAYS = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]


# ---------- состояние (что уже отправляли) ----------
def load_state() -> dict | None:
    if not STATE_FILE.exists():
        return None
    try:
        value = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else None
    except (OSError, json.JSONDecodeError):
        log.warning("Файл состояния повреждён; создам новую базовую копию", exc_info=True)
        return None


def save_state(state: dict) -> None:
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = STATE_FILE.with_suffix(STATE_FILE.suffix + ".tmp")
    temp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(STATE_FILE)


def load_infohour_teacher() -> str:
    try:
        value = INFOHOUR_FILE.read_text(encoding="utf-8").strip()
        value = next((line.strip() for line in value.splitlines()
                      if line.strip() and not line.lstrip().startswith("#")), "")
        if not value:
            return ""
        # Не показываем подсказку-шаблон как имя учителя.
        if value.casefold().startswith(("впиши", "укажи", "имя и фамилию")):
            return ""
        return value
    except OSError:
        return ""




# ---------- даты ----------
def today() -> dt.date:
    return dt.datetime.now(TZ).date()


def next_school_day(after: dt.date) -> dt.date:
    d = after + dt.timedelta(days=1)
    while d.weekday() >= 5:  # пропускаем сб и вс
        d += dt.timedelta(days=1)
    return d


# ---------- работа с сайтом (синхронная, гоняем в потоке) ----------
def _fetch_days(days: list[dt.date]) -> dict[dt.date, list[eschools.Lesson]]:
    return eschools.get_days(days)


async def fetch_days(days: list[dt.date]):
    return await asyncio.to_thread(_fetch_days, days)


# ---------- форматирование ----------
def fmt_day(day: dt.date, lessons: list[eschools.Lesson]) -> str:
    head = f"{WEEKDAYS[day.weekday()]}, {day.strftime('%d.%m')}"
    if not lessons:
        return f"{head}\nУроков не найдено."
    lines = [head, ""]
    teacher = load_infohour_teacher()
    for lesson in lessons:
        lines.append(f"{lesson.number}. {lesson.subject}")
        if teacher and "информационный час" in lesson.subject.lower():
            lines.append(f"   Ведёт: {teacher}")
        lines.append(f"   ДЗ: {lesson.homework}" if lesson.homework else "   ДЗ: —")
    return "\n".join(lines)


# ---------- проверка: только в нужном чате ----------
def allowed(m: Message) -> bool:
    return m.chat.id == CHAT_ID


@dp.message(Command("id"))
async def cmd_id(m: Message):
    await m.answer(f"CHAT_ID этого чата: {m.chat.id}")


@dp.message(Command("holidays"))
async def cmd_holidays(m: Message):
    if allowed(m):
        await m.answer(holidays.format_holidays(today()))



@dp.message(Command("weather"))
async def cmd_weather(m: Message):
    if not allowed(m):
        return
    city = os.getenv("WEATHER_CITY", "").strip()
    if not city:
        try:
            city = Path("weather_city.txt").read_text(encoding="utf-8").strip()
        except OSError:
            city = ""
    if not city:
        await m.answer("Укажи город в файле weather_city.txt рядом с bot.py (например, Минск).")
        return
    await m.answer("Получаю прогноз погоды…")
    try:
        result = await asyncio.to_thread(weather.forecast, city)
    except Exception as e:
        log.exception("weather fetch failed")
        await m.answer("Не удалось получить прогноз. Проверь подключение — я попробую снова позже.")
        return
    await m.answer(result)



async def reply_day(m: Message, day: dt.date):
    try:
        data = await fetch_days([day])
    except Exception as e:
        log.exception("fetch failed")
        await m.answer("Не удалось загрузить данные электронного дневника. Попробую позже.")
        return
    await send_long(m, fmt_day(day, data[day]))


@dp.message(Command("today"))
async def cmd_today(m: Message):
    if allowed(m):
        await reply_day(m, today())


@dp.message(Command("tomorrow"))
async def cmd_tomorrow(m: Message):
    if allowed(m):
        await reply_day(m, next_school_day(today()))


def week_days(base: dt.date) -> list[dt.date]:
    """Пн-пт недели, в которой лежит base (в сб/вс берётся следующая неделя)."""
    if base.weekday() >= 5:
        base += dt.timedelta(days=7 - base.weekday())
    monday = base - dt.timedelta(days=base.weekday())
    return [monday + dt.timedelta(days=i) for i in range(5)]


async def send_long(m: Message, text: str):
    for i in range(0, len(text), 3900):  # лимит Telegram 4096 символов
        await m.answer(text[i:i + 3900])


async def send_chat_long(text: str):
    """Отправляет служебное сообщение частями, не превышая лимит Telegram."""
    for i in range(0, len(text), 3900):
        await bot.send_message(CHAT_ID, text[i:i + 3900])


async def reply_week(m: Message, days: list[dt.date]):
    await m.answer("Загружаю с сайта, это займёт около полминуты...")
    try:
        data = await fetch_days(days)
    except Exception as e:
        log.exception("fetch failed")
        await m.answer("Не удалось загрузить данные электронного дневника. Попробую позже.")
        return
    await send_long(m, "\n\n".join(fmt_day(d, data[d]) for d in days))


@dp.message(Command("week"))
async def cmd_week(m: Message):
    if allowed(m):
        await reply_week(m, week_days(today()))


@dp.message(Command("nextweek"))
async def cmd_nextweek(m: Message):
    if allowed(m):
        await reply_week(m, week_days(today() + dt.timedelta(days=7)))


@dp.message(Command("hw"))
async def cmd_hw(m: Message):
    """Только домашние задания на ближайшие 7 дней, без пустых уроков."""
    if not allowed(m):
        return
    await m.answer("Загружаю с сайта, это займёт около полминуты...")
    start = today()
    days = [start + dt.timedelta(days=i) for i in range(7)]
    days = [d for d in days if d.weekday() < 5]
    try:
        data = await fetch_days(days)
    except Exception as e:
        log.exception("fetch failed")
        await m.answer("Не удалось загрузить данные электронного дневника. Попробую позже.")
        return
    blocks = []
    for d in days:
        hw = [l for l in data[d] if l.homework]
        if hw:
            lines = [f"{WEEKDAYS[d.weekday()]}, {d.strftime('%d.%m')}"]
            lines += [f"• {l.subject}: {l.homework}" for l in hw]
            blocks.append("\n".join(lines))
    await send_long(m, "\n\n".join(blocks) if blocks else "Домашних заданий пока нет.")


HELP = (
    "/today: расписание и ДЗ на сегодня\n"
    "/tomorrow: на следующий учебный день\n"
    "/week: вся неделя\n"
    "/nextweek: следующая неделя\n"
    "/hw: только домашка на ближайшие 7 дней\n"
    "/holidays: каникулы в Беларуси\n"
    "/weather: погода (город задаётся в weather_city.txt)\n"
    "/help: этот список\n\n"
    "Сам бот: в 14:50 пишет расписание и ДЗ на завтра с предупреждением о контрольных, "
    "диктантах и т.п.; в 7:30 присылает список на сегодня и что взять с собой; "
    "примерно каждые 5 минут проверяет новое ДЗ и изменения в расписании."
)


@dp.message(Command("help", "start"))
async def cmd_help(m: Message):
    if allowed(m):
        await m.answer(HELP)


# ---------- задачи по расписанию ----------
async def daily_job():
    day = next_school_day(today())
    try:
        data = await fetch_days([day])
    except Exception:
        log.exception("daily fetch failed")
        await bot.send_message(CHAT_ID, "Не смог получить расписание с сайта, проверю позже.")
        return
    await bot.send_message(CHAT_ID, "Расписание и ДЗ на завтра:\n\n" + fmt_day(day, data[day]))
    warn = alerts.fmt_big(f"ВНИМАНИЕ! Завтра ({WEEKDAYS[day.weekday()]} {day.strftime('%d.%m')}) важное:", data[day])
    if warn:
        await bot.send_message(CHAT_ID, warn)
    return True


async def morning_job():
    """Утром: уроки на сегодня, домашка, что взять с собой."""
    day = today()
    if day.weekday() >= 5:
        return
    try:
        data = await fetch_days([day])
    except Exception:
        log.exception("morning fetch failed")
        return False
    lessons = data[day]
    if not lessons:
        return True
    title = f"{WEEKDAYS[day.weekday()].lower()}, {day.strftime('%d.%m')}"
    message = alerts.fmt_morning(title, lessons)
    teacher = load_infohour_teacher()
    if teacher and any("информационный час" in l.subject.lower() for l in lessons):
        message += f"\n\nВедущий информационного часа: {teacher}"
    await bot.send_message(CHAT_ID, message)
    return True


async def hourly_check():
    """Ищет новое/изменённое ДЗ и расписание только в текущем/будущем окне.

    Если сайт не отдал хотя бы одну запрошенную учебную дату, состояние не
    перезаписывается: иначе следующий успешный опрос сочтёт старое ДЗ новым.
    """
    start = today()
    days = [start + dt.timedelta(days=i) for i in range(LOOKAHEAD_DAYS)]
    days = [d for d in days if d.weekday() < 5]
    try:
        data = await fetch_days(days)
    except Exception:
        log.exception("hourly fetch failed; состояние оставлено без изменений")
        return False

    missing = [d for d in days if d not in data]
    if missing:
        log.error(
            "Дневник вернул неполные данные (%s); состояние не обновляю",
            ", ".join(d.isoformat() for d in missing),
        )
        return False

    old = load_state()
    first_run = old is None
    state = {}
    updates: list[tuple[dt.date, str, str, list[str], str]] = []
    # Итерируем именно запрошенные даты, а не произвольные ключи ответа.
    for day in days:
        if day < start:
            continue
        for lesson in data[day]:
            if not lesson.homework:
                continue
            key = f"{day.isoformat()}|{lesson.number}|{lesson.subject}"
            state[key] = lesson.homework
            if not first_run and old.get(key) != lesson.homework:
                kind = "Новое ДЗ" if key not in old else "ДЗ изменили"
                updates.append((day, kind, lesson.subject, alerts.big_labels(lesson.homework), lesson.homework))

    # Сначала отправляем уведомление, затем сохраняем его состояние. Если
    # Telegram временно недоступен, следующий цикл повторит отправку.
    if updates:
        message = alerts.fmt_homework_updates(updates)
        await send_chat_long(message)
    save_state(state)

    # --- изменения в расписании ---
    try:
        old_sched = json.loads(SCHEDULE_FILE.read_text(encoding="utf-8")) if SCHEDULE_FILE.exists() else None
    except (OSError, json.JSONDecodeError):
        log.warning("Файл состояния расписания повреждён; снимок будет создан заново", exc_info=True)
        old_sched = None
    new_sched = {}
    changes = []
    for day in days:
        lessons = data[day]
        key = day.isoformat()
        current = alerts.schedule_map(lessons)
        if not current and old_sched and old_sched.get(key):
            current = old_sched[key]  # пустая страница не считается отменой всех уроков
        new_sched[key] = current
        if old_sched and old_sched.get(key) and current:
            diff = alerts.diff_schedule(old_sched[key], current)
            if diff:
                changes.append(
                    f"Изменение в расписании: {WEEKDAYS[day.weekday()]} {day:%d.%m}\n"
                    + "\n".join(diff)
                )
    if changes:
        await send_chat_long("\n\n".join(changes))
    SCHEDULE_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp = SCHEDULE_FILE.with_suffix(SCHEDULE_FILE.suffix + ".tmp")
    temp.write_text(json.dumps(new_sched, ensure_ascii=False, indent=1), encoding="utf-8")
    temp.replace(SCHEDULE_FILE)
    return True


async def announce_version():
    """Пишет в чат только при первом запуске новой версии."""
    try:
        previous = VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        previous = ""
    VERSION_FILE.parent.mkdir(parents=True, exist_ok=True)
    VERSION_FILE.write_text(BOT_VERSION, encoding="utf-8")
    if previous != BOT_VERSION:
        if previous:
            body = "\n".join(f"• {item}" for item in UPDATE_NOTES)
            message = f"🆕 Обновление бота · {BOT_VERSION}\n\nДобавили и исправили:\n{body}"
        else:
            message = f"🤖 Бот запущен · версия {BOT_VERSION}"
        await bot.send_message(CHAT_ID, message)


async def main():
    hh, mm = map(int, DAILY_TIME.split(":"))
    sched = AsyncIOScheduler(timezone=TZ)
    sched.add_job(daily_job, "cron", hour=hh, minute=mm, day_of_week="mon-fri,sun")  # пт и вс -> покажет понедельник
    sched.add_job(hourly_check, "interval", minutes=5, id="change_monitor", max_instances=1, coalesce=True)
    mh, mmin = map(int, MORNING_TIME.split(":"))
    sched.add_job(morning_job, "cron", hour=mh, minute=mmin, day_of_week="mon-fri")
    from aiogram.types import BotCommand
    await bot.set_my_commands([
        BotCommand(command="today", description="Сегодня: уроки и ДЗ"),
        BotCommand(command="tomorrow", description="Завтра: уроки и ДЗ"),
        BotCommand(command="week", description="Вся неделя"),
        BotCommand(command="nextweek", description="Следующая неделя"),
        BotCommand(command="hw", description="Только домашка на 7 дней"),
        BotCommand(command="holidays", description="Каникулы в Беларуси"),
        BotCommand(command="weather", description="Погода на сегодня"),
        BotCommand(command="help", description="Список команд"),
    ])
    sched.start()
    await announce_version()
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
