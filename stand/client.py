"""Доступ к поднятому стенду снаружи: вебхук, симуляторы и базы. Нужен демо, тестам и прогонам."""
import os
import pathlib
import uuid

import httpx
import psycopg
from psycopg.rows import dict_row

ROOT = pathlib.Path(__file__).resolve().parents[1]


def settings() -> dict[str, str]:
    """local.env лежит рядом с проектом; переменные окружения важнее файла."""
    file = ROOT / "local.env"
    pairs = [line.split("=", 1) for line in file.read_text().splitlines() if "=" in line] if file.exists() else []
    return dict(pairs) | dict(os.environ)


class Stand:
    def __init__(self) -> None:
        env = settings()

        def url(name: str, port: str) -> str:
            return env.get(f"STAND_{name}", f"http://127.0.0.1:{env.get(name + '_PORT', port)}")

        def dsn(name: str) -> str:
            return env.get(f"{name.upper()}_DSN") or (
                f"postgresql://{name}:{env[name.upper() + '_DB_PASSWORD']}@127.0.0.1:{env.get('PG_PORT', '55432')}/{name}")

        self.n8n, self.crm = url("N8N", "15678"), url("CRM", "18101")
        self.calendar, self.gateway = url("CALENDAR", "18102"), url("GATEWAY", "18103")
        self._dsn = {n: dsn(n) for n in ("agent", "crm", "calendar")}

    def db(self, name: str) -> psycopg.Connection:
        return psycopg.connect(self._dsn[name], autocommit=True, row_factory=dict_row)

    def mode(self) -> dict:
        return httpx.get(f"{self.gateway}/health").raise_for_status().json()

    def send(self, conversation: str, contact: str, text: str, event: str | None = None,
             path: str = "message") -> httpx.Response:
        return httpx.post(f"{self.n8n}/webhook/{path}", timeout=90, json={
            "event_id": event or uuid.uuid4().hex, "conversation_id": conversation, "contact_id": contact,
            "text": text})

    def fault(self, service: str, key: str, kind: str, count: int = 1) -> None:
        httpx.post(f"{getattr(self, service)}/admin/faults",
                   json={"key": key, "kind": kind, "count": count}).raise_for_status()
