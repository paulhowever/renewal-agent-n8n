"""Тесты на поднятом стенде: настоящий n8n, PostgreSQL и симуляторы."""
import uuid

import httpx
import pytest

from stand.client import Stand


class Talk:
    """Один разговор: шлёт реплики и смотрит, что на самом деле записано."""

    def __init__(self, stand: Stand, dbs: dict, plan: str, seats: int, can_sign: bool, path: str):
        self.stand, self.path = stand, path
        self.agent, self.crm, self.calendar = dbs["agent"], dbs["crm"], dbs["calendar"]
        tag = uuid.uuid4().hex[:12]
        self.id, self.contact, self.account = f"conv-{tag}", f"contact-{tag}", f"acc-{tag}"
        # Свой клиент у каждого теста: тесты идут параллельно и не делят сбои.
        self.crm.execute("INSERT INTO crm.accounts VALUES (%s, 'Тестовая компания', %s, %s, '2027-01-31')",
                         (self.account, plan, seats))
        self.crm.execute("INSERT INTO crm.contacts VALUES (%s, %s, 'Тест', %s)",
                         (self.contact, self.account, can_sign))

    def post(self, text: str, event: str) -> httpx.Response:
        return self.stand.send(self.id, self.contact, text, event, self.path)

    def say(self, text: str) -> dict:
        r = self.post(text, uuid.uuid4().hex)
        assert r.status_code == 200, r.text
        return r.json()

    def fault(self, service: str, key: str, kind: str, count: int = 1) -> None:
        self.stand.fault(service, key, kind, count)

    def renewals(self) -> list[dict]:
        return self.crm.execute("SELECT * FROM crm.renewals WHERE account_id = %s", (self.account,)).fetchall()

    def free(self, slot_id: str) -> None:
        """Слот общий для всех разговоров: освобождаем его, чтобы тест проходил и на стенде с прошлыми данными."""
        self.calendar.execute("DELETE FROM calendar.bookings WHERE slot_id = %s", (slot_id,))

    def handoff(self) -> dict | None:
        return self.agent.execute("SELECT * FROM agent.handoffs WHERE conversation_id = %s ORDER BY created_at DESC",
                                  (self.id,)).fetchone()

    def writes(self) -> int:
        ids = [r["request_id"] for r in self.renewals()]
        return self.crm.execute("SELECT count(*) n FROM crm.calls WHERE method = 'POST' AND request_id = ANY(%s)",
                                (ids,)).fetchone()["n"]


@pytest.fixture()
def talk():
    stand = Stand()
    dbs = {n: stand.db(n) for n in ("agent", "crm", "calendar")}
    yield lambda plan="team", seats=8, can_sign=True, path="message": Talk(stand, dbs, plan, seats, can_sign, path)
    for c in dbs.values():
        c.close()
