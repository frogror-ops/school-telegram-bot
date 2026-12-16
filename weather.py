"""Погода по названию города через бесплатный Open-Meteo API (без API-ключа)."""
import json
from urllib.parse import urlencode
from urllib.request import Request, urlopen

def _get(url):
    req = Request(url, headers={"User-Agent": "SchoolTelegramBot/1.0"})
    with urlopen(req, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))

def geocode(city):
    data = _get("https://geocoding-api.open-meteo.com/v1/search?" + urlencode({
        "name": city, "count": 1, "language": "ru", "format": "json"
    }))
    results = data.get("results") or []
    if not results:
        raise ValueError("Город не найден. Попробуй указать название точнее.")
    place = results[0]
    return place["latitude"], place["longitude"], place.get("name", city), place.get("country", "")

def describe(code):
    if code == 0: return "ясно"
    if code in (1, 2): return "переменная облачность"
    if code == 3: return "пасмурно"
    if code in (45, 48): return "туман"
    if code in (51, 53, 55, 56, 57): return "морось"
    if code in (61, 63, 65, 66, 67): return "дождь"
    if code in (71, 73, 75, 77): return "снег"
    if code in (80, 81, 82): return "ливень"
    if code in (85, 86): return "снегопад"
    if code in (95, 96, 99): return "гроза"
    return "неизвестные условия"

def forecast(city):
    lat, lon, name, country = geocode(city)
    data = _get("https://api.open-meteo.com/v1/forecast?" + urlencode({
        "latitude": lat, "longitude": lon,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
        "forecast_days": 1, "timezone": "auto"
    }))
    cur = data["current"]
    day = data["daily"]
    return (
        f"🌦 Погода: {name}" + (f", {country}" if country else "") + "\n"
        f"Сейчас: {cur['temperature_2m']:+.0f}°C, {describe(cur['weather_code'])}\n"
        f"Ощущается как: {cur['apparent_temperature']:+.0f}°C\n"
        f"Влажность: {cur['relative_humidity_2m']}% · ветер: {cur['wind_speed_10m']} км/ч\n\n"
        f"Сегодня: {describe(day['weather_code'][0])}\n"
        f"Температура: {day['temperature_2m_min'][0]:+.0f}…{day['temperature_2m_max'][0]:+.0f}°C\n"
        f"Вероятность осадков: {day['precipitation_probability_max'][0]}%"
    )
