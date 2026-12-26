"""Общее для симуляторов: журнал обращений и заказанные сбои."""
import time
from collections import defaultdict
from typing import Literal

from fastapi import FastAPI, Request
from pydantic import BaseModel, Field

FaultKind = Literal["lost_reply", "http_429", "unavailable"]


class Fault(BaseModel):
    key: str
    kind: FaultKind
    count: int = Field(ge=1, le=1000)


class Faults:
    """Сбой задаёт тест или демо для одного клиента; каждый срабатывает заданное число раз."""

    def __init__(self) -> None:
        self._left: dict[tuple[str, str], int] = defaultdict(int)

    def add(self, fault: Fault) -> None:
        self._left[(fault.key, fault.kind)] += fault.count

    def take(self, key: str, kind: FaultKind) -> bool:
        if self._left[(key, kind)] <= 0:
            return False
        self._left[(key, kind)] -= 1
        return True

    def clear(self) -> None:
        self._left.clear()


def install(app: FastAPI, faults: Faults, table: str) -> None:
    @app.middleware("http")
    async def log_call(request: Request, call_next):
        """Обращение пишется при получении: у потерянного ответа тоже должен остаться след."""
        path = request.url.path
        if path.startswith(("/admin", "/health")):
            return await call_next(request)
        started = time.perf_counter()
        async with app.state.pool.connection() as c:
            row = await (await c.execute(
                f"INSERT INTO {table} (request_id, method, path) VALUES (%s, %s, %s) RETURNING id",
                (request.headers.get("x-request-id", "-"), request.method, path))).fetchone()
        response = await call_next(request)
        ms = round((time.perf_counter() - started) * 1000)
        async with app.state.pool.connection() as c:
            await c.execute(f"UPDATE {table} SET outcome = %s, duration_ms = %s WHERE id = %s",
                            (str(response.status_code), ms, row["id"]))
        return response

    @app.post("/admin/faults", status_code=204)
    async def add_fault(fault: Fault) -> None:
        faults.add(fault)

    @app.delete("/admin/faults", status_code=204)
    async def clear_faults() -> None:
        faults.clear()

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}
