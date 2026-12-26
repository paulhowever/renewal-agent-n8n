"""Симулятор календаря: свободные слоты и бронь. Слот занимает только одна операция."""
import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Response
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel

from stand.crm import OperationId, RequestId
from stand.http_log import Faults, install


class Booking(BaseModel):
    slot_id: str
    contact_id: str


def view(row: dict) -> dict:
    return {"booking_id": f"M-{row['booking_no']}", "operation_id": row["operation_id"],
            "slot_id": row["slot_id"], "contact_id": row["contact_id"]}


def create_app(dsn: str, hold_s: float = 8.0) -> FastAPI:
    faults = Faults()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with AsyncConnectionPool(dsn, min_size=1, max_size=10,
                                       kwargs={"row_factory": dict_row}) as pool:
            app.state.pool = pool
            yield

    app = FastAPI(title="Calendar simulator", lifespan=lifespan)
    install(app, faults, "calendar.calls")

    async def rows(sql: str, args: tuple = ()) -> list[dict]:
        async with app.state.pool.connection() as c:
            return await (await c.execute(sql, args)).fetchall()

    @app.get("/slots")
    async def slots(contact_id: str) -> dict:
        if faults.take(contact_id, "unavailable"):
            raise HTTPException(503, "calendar is unavailable")
        free = await rows("SELECT s.slot_id, s.starts_at FROM calendar.slots s, calendar.clock c"
                          " WHERE s.starts_at > c.now"
                          " AND NOT EXISTS (SELECT 1 FROM calendar.bookings b WHERE b.slot_id = s.slot_id)"
                          " ORDER BY s.starts_at")
        return {"now": (await rows("SELECT now FROM calendar.clock"))[0]["now"], "slots": free}

    @app.post("/bookings")
    async def book(body: Booking, operation_id: OperationId, request_id: RequestId, response: Response) -> dict:
        if faults.take(body.contact_id, "http_429"):
            raise HTTPException(429, "too many requests", {"Retry-After": "1"})
        if not await rows("SELECT 1 AS x FROM calendar.slots WHERE slot_id = %s", (body.slot_id,)):
            raise HTTPException(422, "no such slot, take slot_id from GET /slots")
        new = await rows("INSERT INTO calendar.bookings (operation_id, request_id, slot_id, contact_id)"
                         " VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING *",
                         (operation_id, request_id, body.slot_id, body.contact_id))
        response.status_code = 201 if new else 200
        found = new or await rows("SELECT * FROM calendar.bookings WHERE operation_id = %s", (operation_id,))
        if not found or found[0]["slot_id"] != body.slot_id:
            raise HTTPException(409, "slot is taken" if not found else "operation id was used with other data")
        if faults.take(body.contact_id, "lost_reply"):
            await asyncio.sleep(hold_s)
            raise HTTPException(504, "reply lost")
        return view(found[0])

    @app.get("/bookings/by-operation/{operation_id}")
    async def by_operation(operation_id: str) -> dict:
        found = await rows("SELECT * FROM calendar.bookings WHERE operation_id = %s", (operation_id,))
        if not found:
            raise HTTPException(404, "no such operation")
        return view(found[0])

    return app


def main() -> FastAPI:
    return create_app(os.environ["CALENDAR_DSN"])
