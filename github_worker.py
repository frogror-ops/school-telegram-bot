"""Один запуск бота для GitHub Actions.

Каждый запуск:
1) забирает ожидающие Telegram updates и выполняет команды;
2) проверяет дневник и отправляет только новые изменения;
3) отправляет ежедневные сообщения, если наступило нужное время.
Состояние хранится в data/ и переносится между запусками через GitHub Actions cache.
"""
import asyncio
import datetime as dt
import logging
import os
from pathlib import Path
from zoneinfo import ZoneInfo

# Все изменяемые файлы должны попадать в Actions cache.
os.environ.setdefault("STATE_FILE", "data/state.json")
os.environ.setdefault("SCHEDULE_FILE", "data/schedule_state.json")
os.environ.setdefault("VERSION_FILE", "data/version.txt")
os.environ.setdefault("INFOHOUR_FILE", "infohour_teacher.txt")
os.environ.setdefault("TZ", "Europe/Minsk")

import bot as app  # noqa: E402

log = logging.getLogger("github_worker")
TZ = ZoneInfo(os.getenv("TZ", "Europe/Minsk"))
DATA = Path("data")
OFFSET_FILE = DATA / "telegram_offset.txt"
DAILY_SENT_FILE = DATA / "daily_sent.txt"
MORNING_SENT_FILE = DATA / "morning_sent.txt"


def read_text(path: Path, default: str = "") -> str:
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        return default


def write_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


async def process_telegram_updates() -> None:
    """Обрабатывает команды через getUpdates; offset сохраняется в cache."""
    raw_offset = read_text(OFFSET_FILE, "0")
    try:
        offset = int(raw_offset)
    except ValueError:
        offset = 0

    # Не используем долгий polling: Actions job ограничен по времени.
    updates = await app.bot.get_updates(
        offset=offset,
        timeout=1,
        allowed_updates=app.dp.resolve_used_update_types(),
    )
    for update in updates:
        try:
            await app.dp.feed_update(app.bot, update)
        except Exception:
            log.exception("Не удалось обработать Telegram update_id=%s", update.update_id)
        # Продвигаем offset, чтобы не зациклиться на одном ошибочном сообщении.
        offset = update.update_id + 1
        write_text(OFFSET_FILE, str(offset))


def due(now: dt.datetime, hhmm: str) -> bool:
    """True после указанного времени в тот же день.

    GitHub Actions может задержать cron более чем на 35 минут. Отправка
    всё равно произойдёт при первом следующем запуске; *_sent.txt защищает
    от повторов в течение дня.
    """
    hour, minute = map(int, hhmm.split(":"))
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return now >= target


async def run_daily_jobs() -> None:
    now = dt.datetime.now(TZ)
    today = now.date().isoformat()

    # Расписание на следующий учебный день.
    if now.weekday() in (0, 1, 2, 3, 4, 6) and due(now, os.getenv("DAILY_TIME", "14:50")):
        if read_text(DAILY_SENT_FILE) != today:
            success = await app.daily_job()
            if success:
                write_text(DAILY_SENT_FILE, today)

    # Утренний список уроков.
    if now.weekday() < 5 and due(now, os.getenv("MORNING_TIME", "07:30")):
        if read_text(MORNING_SENT_FILE) != today:
            success = await app.morning_job()
            if success:
                write_text(MORNING_SENT_FILE, today)


async def main() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    # Каждый новый commit получает свой номер версии: бот сообщит об обновлении.
    commit = os.getenv("GITHUB_SHA", "").strip()
    if commit:
        app.BOT_VERSION = commit[:7]
    from aiogram.types import BotCommand
    await app.bot.set_my_commands([
        BotCommand(command="today", description="Сегодня: уроки и ДЗ"),
        BotCommand(command="tomorrow", description="Завтра: уроки и ДЗ"),
        BotCommand(command="week", description="Вся неделя"),
        BotCommand(command="nextweek", description="Следующая неделя"),
        BotCommand(command="hw", description="Только домашка на 7 дней"),
        BotCommand(command="holidays", description="Каникулы в Беларуси"),
        BotCommand(command="weather", description="Погода на сегодня"),
        BotCommand(command="help", description="Список команд"),
    ])
    await app.announce_version()
    await process_telegram_updates()
    hourly_ok = await app.hourly_check()
    if not hourly_ok:
        raise RuntimeError("Проверка электронного дневника не прошла; см. ошибки выше.")
    await run_daily_jobs()
    await app.bot.session.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    asyncio.run(main())
