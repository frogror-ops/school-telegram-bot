import datetime as dt

import pytest

pytest.importorskip("selenium")
import eschools


class DummyDriver:
    def quit(self):
        pass


def test_get_days_fails_instead_of_returning_empty_for_unloaded_week(monkeypatch):
    requested = dt.date(2026, 12, 16)
    previous_week = {dt.date(2026, 12, 7): []}

    monkeypatch.setattr(eschools, "make_driver", lambda: DummyDriver())
    monkeypatch.setattr(eschools, "login", lambda _driver: None)
    monkeypatch.setattr(eschools, "read_week", lambda _driver: previous_week)
    monkeypatch.setattr(eschools, "chevrons", lambda _driver: [])

    with pytest.raises(RuntimeError, match="Дневник не загрузил запрошенные даты"):
        eschools.get_days([requested])
