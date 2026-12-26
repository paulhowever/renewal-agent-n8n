"""Календарь: неизвестный слот — понятный отказ, а не ошибка сервера."""
from fastapi.testclient import TestClient

from stand.calendar_api import create_app


def test_unknown_slot_is_refused_with_a_reason(calendar_db, pg_uri):
    """Агентский узел выдумал slot-1 и получил 500: по такому ответу модель не поймёт, что исправить."""
    with TestClient(create_app(pg_uri), raise_server_exceptions=False) as c:
        got = c.post("/bookings", json={"slot_id": "slot-1", "contact_id": "c-1"},
                     headers={"Idempotency-Key": "meeting:1", "X-Request-Id": "req-1"})
    assert (got.status_code, "slot_id" in got.json()["detail"]) == (422, True)
