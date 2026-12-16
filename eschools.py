"""Работа с diary.e-schools.by через браузер (Selenium): вход и чтение недельного дневника.

Сайт использует вход через oauth.rios.unibel.by и динамическую страницу,
поэтому обычные HTTP-запросы не подходят: бот открывает Chrome/Edge (в фоне),
входит, читает текст страницы и разбирает его (diary_parser.py).

Отладка: python eschools.py dump  -> сохранит dump.txt и dump.html
"""
import datetime as dt
import logging
import os
import re
import sys
import time

from dotenv import load_dotenv
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.chrome.service import Service as ChromeService

from diary_parser import Lesson, parse_text  # noqa: F401

load_dotenv()
log = logging.getLogger("eschools")

LOGIN = os.getenv("ESCHOOLS_LOGIN", "")
PASSWORD = os.getenv("ESCHOOLS_PASSWORD", "")
DIARY_URL = os.getenv("DIARY_URL", "https://diary.e-schools.by/#/diary")
HEADLESS = os.getenv("HEADLESS", "1") == "1"
CHROME_BINARY = os.getenv("CHROME_BINARY", "").strip()
CHROMEDRIVER_PATH = os.getenv("CHROMEDRIVER_PATH", "").strip()

DAY_ANYWHERE = re.compile(
    r"(Понедельник|Вторник|Среда|Четверг|Пятница|Суббота|Воскресенье)\s+\d{2}\.\d{2}\.\d{4}"
)

def make_driver():
    last = None
    for name, opts_cls, drv_cls in (
        ("chrome", webdriver.ChromeOptions, webdriver.Chrome),
        ("edge", webdriver.EdgeOptions, webdriver.Edge),
    ):
        try:
            o = opts_cls()
            if HEADLESS:
                o.add_argument("--headless=new")
            o.add_argument("--window-size=1400,1000")
            o.add_argument("--lang=ru")
            o.add_argument("--no-sandbox")
            o.add_argument("--disable-dev-shm-usage")
            if name == "chrome":
                binary = CHROME_BINARY or ("/usr/bin/chromium" if os.path.exists("/usr/bin/chromium") else "")
                driver_path = CHROMEDRIVER_PATH or ("/usr/bin/chromedriver" if os.path.exists("/usr/bin/chromedriver") else "")
                if binary:
                    o.binary_location = binary
                service = ChromeService(driver_path) if driver_path else ChromeService()
                return drv_cls(options=o, service=service)
            return drv_cls(options=o)
        except Exception as e:  # браузера нет или драйвер не скачался
            last = e
            log.warning("не удалось запустить %s: %s", name, e)
    raise RuntimeError(f"Не удалось запустить Chrome или Edge: {last}")


def body_text(d) -> str:
    return d.find_element(By.TAG_NAME, "body").text


def save_debug(d) -> None:
    try:
        with open("debug.txt", "w", encoding="utf-8") as f:
            f.write(f"URL: {d.current_url}\n\n{body_text(d)}")
        with open("debug.html", "w", encoding="utf-8") as f:
            f.write(d.page_source)
        d.save_screenshot("debug.png")
    except Exception as e:
        log.warning("debug не сохранился: %s", e)


def wait_for(d, cond, timeout=60):
    end = time.time() + timeout
    while time.time() < end:
        try:
            r = cond()
            if r:
                return r
        except Exception:
            pass
        time.sleep(1)
    return None


def pick_role(d) -> bool:
    """Нажимает кнопку "Обучающийся" (или "Родитель"), если она есть на странице."""
    role = os.getenv("ACCOUNT_ROLE", "Обучающийся")
    xp = f"//*[self::button or self::a][contains(normalize-space(.),'{role}')]"
    for el in d.find_elements(By.XPATH, xp):
        try:
            if el.is_displayed():
                el.click()
                return True
        except Exception:
            continue
    return False


def login(d) -> None:
    d.get(DIARY_URL)
    state = wait_for(
        d,
        lambda: "login" if d.find_elements(By.CSS_SELECTOR, "input[type=password]")
        else ("diary" if DAY_ANYWHERE.search(body_text(d)) else None),
        20,
    )
    if state == "diary":
        return
    if state != "login":
        # выбор учётной записи: "Обучающийся" / "Родитель обучающегося"
        pick_role(d)
        state = wait_for(
            d,
            lambda: "login" if d.find_elements(By.CSS_SELECTOR, "input[type=password]")
            else ("diary" if DAY_ANYWHERE.search(body_text(d)) else None),
            30,
        )
        if state == "diary":
            return
    if state != "login":
        # возможно, на странице есть кнопка "Войти" — пробуем нажать
        btn_xp = (
            "//*[self::button or self::a or self::span or self::div]"
            "[contains(translate(normalize-space(.),'ВОЙТИЫДЕНЕЛГИ','войтиыденелги'),'войти')"
            " or contains(translate(normalize-space(.),'ВХОД','вход'),'вход')"
            " or contains(translate(normalize-space(.),'LOGIN','login'),'login')]"
        )
        clicked = False
        for el in d.find_elements(By.XPATH, btn_xp):
            try:
                if el.is_displayed() and len(el.text) < 40:
                    el.click()
                    clicked = True
                    break
            except Exception:
                continue
        if clicked:
            state = wait_for(
                d,
                lambda: "login" if d.find_elements(By.CSS_SELECTOR, "input[type=password]")
                else ("diary" if DAY_ANYWHERE.search(body_text(d)) else None),
                60,
            )
            if state == "diary":
                return
    if state != "login":
        save_debug(d)
        raise RuntimeError(
            f"Не открылась ни форма входа, ни дневник (адрес: {d.current_url}). "
            "Сохранил debug.txt, debug.html и debug.png, пришлите их."
        )

    pw = d.find_element(By.CSS_SELECTOR, "input[type=password]")
    users = d.find_elements(
        By.CSS_SELECTOR,
        "input:not([type=hidden]):not([type=password]):not([type=checkbox]):not([type=submit])",
    )
    users = [u for u in users if u.is_displayed()]
    if not users:
        raise RuntimeError("На странице входа не найдено поле логина")
    users[0].clear()
    users[0].send_keys(LOGIN)
    pw.clear()
    pw.send_keys(PASSWORD)
    pw.send_keys(Keys.ENTER)

    # после входа может открыться не страница дневника — заходим на неё явно
    wait_for(d, lambda: "oauth.rios" not in d.current_url, 60)
    # после входа сайт может снова показать выбор "Обучающийся / Родитель" — выбираем ещё раз
    for _ in range(4):
        if wait_for(d, lambda: DAY_ANYWHERE.search(body_text(d)), 12):
            return
        if not pick_role(d):
            d.get(DIARY_URL)
    save_debug(d)
    raise RuntimeError(
        f"Дневник не открылся после входа (адрес: {d.current_url}). "
        "Проверьте логин/пароль в .env. Сохранил debug.txt, debug.png."
    )


def read_teacher_replacements(d) -> dict[str, str]:
    """Открывает подсказки красных значков долгим нажатием и читает замену педагога."""
    found = {}
    try:
        candidates = d.find_elements(
            By.CSS_SELECTOR,
            "svg, [class*='alert'], [class*='warning'], [class*='replace'], [title], [aria-label]"
        )
        # Отбрасываем обычные иконки: красный значок предупреждения обычно содержит
        # красный stroke/fill или alert/warning в классе/атрибутах.
        filtered = []
        for candidate in candidates:
            try:
                markup = (candidate.get_attribute("outerHTML") or "").lower()
                if any(token in markup for token in (
                    "alert", "warning", "replace", "#f00", "#ff", "red", "rgb(2", "rgb(3"
                )):
                    filtered.append(candidate)
            except Exception:
                continue
        for el in filtered[:24]:
            try:
                if not el.is_displayed():
                    continue
                row_text = ""
                parent = el
                for _ in range(5):
                    try:
                        row_text = (parent.text or "").strip() or row_text
                    except Exception:
                        pass
                    ActionChains(d).click_and_hold(el).pause(1.1).release().perform()
                    time.sleep(0.2)
                    current = body_text(d)
                    match = re.search(
                        r"Замена\s+педагога\s*[:：]?\s*([А-ЯЁA-Z][А-ЯЁA-Zа-яёA-Z\s.-]{4,})",
                        current, re.I
                    )
                    if match:
                        teacher = re.sub(r"\s+", " ", match.group(1)).strip()
                        num = re.search(r"(?m)^\s*(\d{1,2})\.\s+", row_text)
                        if num:
                            found[num.group(1)] = teacher
                        break
                    try:
                        parent = parent.find_element(By.XPATH, "..")
                    except Exception:
                        break
            except Exception:
                continue
    except Exception as exc:
        log.warning("не удалось прочитать подсказки замен учителя: %s", exc)
    return found


def read_week(d) -> dict:
    time.sleep(1.5)
    result = parse_text(body_text(d))
    replacements = read_teacher_replacements(d)
    for lessons in result.values():
        for lesson in lessons:
            if lesson.number in replacements:
                lesson.teacher_replacement = replacements[lesson.number]
    return result


CHEVRON_XP = "//button[.//*[local-name()='path'][@d='M18 15L12 9L6 15']]"


def chevrons(d) -> list:
    return [b for b in d.find_elements(By.XPATH, CHEVRON_XP) if b.is_displayed()]


def get_days(days: list[dt.date]) -> dict[dt.date, list[Lesson]]:
    """Возвращает уроки и ДЗ на нужные даты. Недели листаются стрелками возле даты;
    какая стрелка "вперёд", бот определяет сам по смене недели."""
    d = make_driver()
    try:
        login(d)
        found: dict[dt.date, list[Lesson]] = {}
        week = read_week(d)
        found.update(week)
        fwd = 1  # предположение: из двух стрелок вторая = следующая неделя
        for target in sorted(set(days)):
            for _ in range(8):
                if target in found or not week:
                    break
                first = min(week)
                last = max(week)
                if first <= target <= last:
                    # Запрошенная дата лежит внутри показанной недели, но
                    # парсер её не увидел. Не листаем дальше и не маскируем сбой.
                    break
                want_forward = target > last
                btns = chevrons(d)
                if len(btns) < 2:
                    log.warning("не нашёл стрелки переключения недели")
                    break
                btns[fwd if want_forward else 1 - fwd].click()
                new_week = read_week(d)
                if not new_week:
                    break
                found.update(new_week)
                if min(new_week) == first and max(new_week) == last:
                    break  # неделя не сменилась
                if (min(new_week) > first) != want_forward:
                    fwd = 1 - fwd  # пошли не туда: стрелки наоборот, исправляемся
                week = new_week
        # На выходе проверяем, что сайт действительно показал каждую
        # запрошенную учебную дату. Иначе hourly_check может принять пустую
        # страницу за отсутствие ДЗ и затереть прошлый снимок.
        missing = [x for x in days if x.weekday() < 5 and x not in found]
        if missing:
            observed = ", ".join(x.strftime("%d.%m.%Y") for x in sorted(found)) or "нет дат"
            requested = ", ".join(x.strftime("%d.%m.%Y") for x in missing)
            raise RuntimeError(
                f"Дневник не загрузил запрошенные даты: {requested}. "
                f"На странице обнаружено: {observed}. Состояние не обновлено."
            )
        return {x: found.get(x, []) for x in days}
    finally:
        d.quit()


if __name__ == "__main__":
    if len(sys.argv) == 2 and sys.argv[1] == "dump":
        drv = make_driver()
        try:
            login(drv)
            time.sleep(2)
            with open("dump.txt", "w", encoding="utf-8") as f:
                f.write(body_text(drv))
            with open("dump.html", "w", encoding="utf-8") as f:
                f.write(drv.page_source)
            print("Адрес:", drv.current_url)
            print("Сохранено: dump.txt и dump.html")
        finally:
            drv.quit()
    else:
        t = dt.date.today()
        for dd, lessons in get_days([t]).items():
            print(dd)
            for l in lessons:
                print("  ", l.number, l.subject, "|", l.homework)
