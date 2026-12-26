"""Симулятор CRM: клиенты, продления и лиды. Одна операция создаёт не больше одной записи."""
import asyncio
import os
from contextlib import asynccontextmanager
from decimal import Decimal
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from stand.http_log import Faults, install

OperationId = Annotated[str, Header(alias="Idempotency-Key", min_length=1)]
RequestId = Annotated[str, Header(alias="X-Request-Id")]


class Renewal(BaseModel):
    account_id: str
    plan_code: str
    seats: int = Field(gt=0)
    months: int = Field(gt=0)
    total: Decimal = Field(gt=0, decimal_places=2)


class Lead(BaseModel):
    company: str = Field(min_length=1)
    contact: str = Field(min_length=1)
    seats: int = Field(gt=0)


def renewal_view(row: dict) -> dict:
    return {"renewal_id": f"R-{row['renewal_no']}", "operation_id": row["operation_id"],
            "account_id": row["account_id"], "plan_code": row["plan_code"], "seats": row["seats"],
            "months": row["months"], "total": str(row["total"])}


def lead_view(row: dict) -> dict:
    return {"lead_id": f"L-{row['lead_no']}", "operation_id": row["operation_id"],
            "company": row["company"], "contact": row["contact"], "seats": row["seats"]}


def create_app(dsn: str, hold_s: float = 8.0) -> FastAPI:
    """hold_s: сколько CRM молчит после записи при сбое lost_reply; больше таймаута узла в n8n."""
    faults = Faults()
    seen: dict[str, str] = {}  # operation_id -> клиент: сбой чтения можно заказать для одного клиента

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with AsyncConnectionPool(dsn, min_size=1, max_size=10,
                                       kwargs={"row_factory": dict_row}) as pool:
            app.state.pool = pool
            yield

    app = FastAPI(title="CRM simulator", lifespan=lifespan)
    install(app, faults, "crm.calls")

    async def fetch(sql: str, args: tuple) -> dict | None:
        async with app.state.pool.connection() as c:
            return await (await c.execute(sql, args)).fetchone()

    def fail_before_write(key: str) -> None:
        if faults.take(key, "http_429"):
            raise HTTPException(429, "too many requests", {"Retry-After": "1"})
        if faults.take(key, "unavailable"):
            raise HTTPException(503, "crm is unavailable")

    async def write_once(table: str, operation_id: str, request_id: str, data: dict,
                         key: str, response: Response) -> dict:
        """Уникальный индекс решает гонку: проигравший вставку читает уже созданную строку."""
        seen[operation_id] = key
        fail_before_write(key)
        cols = list(data)
        row = await fetch(
            f"INSERT INTO {table} (operation_id, request_id, {', '.join(cols)})"
            f" VALUES (%s, %s, {', '.join(['%s'] * len(cols))})"
            " ON CONFLICT (operation_id) DO NOTHING RETURNING *",
            (operation_id, request_id, *data.values()))
        response.status_code = 201 if row else 200
        if row is None:
            row = await fetch(f"SELECT * FROM {table} WHERE operation_id = %s", (operation_id,))
            if any(row[c] != data[c] for c in cols):
                raise HTTPException(409, "operation id was used with other data")
        if faults.take(key, "lost_reply"):
            await asyncio.sleep(hold_s)
            raise HTTPException(504, "reply lost")
        return row

    @app.get("/contacts/{contact_id}")
    async def contact(contact_id: str) -> dict:
        row = await fetch(
            "SELECT c.contact_id, c.name AS contact_name, c.can_sign, a.account_id, a.name AS company,"
            " a.plan_code, a.seats, a.paid_until"
            " FROM crm.contacts c JOIN crm.accounts a USING (account_id) WHERE c.contact_id = %s",
            (contact_id,))
        if row is None:
            raise HTTPException(404, "no such contact")
        fail_before_write("read:" + row["account_id"])
        return row

    @app.post("/renewals")
    async def create_renewal(body: Renewal, operation_id: OperationId, request_id: RequestId,
                             response: Response) -> dict:
        if await fetch("SELECT 1 AS x FROM crm.accounts WHERE account_id = %s", (body.account_id,)) is None:
            raise HTTPException(422, "no such account")
        return renewal_view(await write_once("crm.renewals", operation_id, request_id, body.model_dump(),
                                             body.account_id, response))

    @app.get("/renewals/by-operation/{operation_id}")
    async def renewal_by_operation(operation_id: str) -> dict:
        fail_before_write("lookup:" + seen.get(operation_id, "-"))
        row = await fetch("SELECT * FROM crm.renewals WHERE operation_id = %s", (operation_id,))
        if row is None:
            raise HTTPException(404, "no such operation")
        return renewal_view(row)

    @app.post("/leads")
    async def create_lead(body: Lead, operation_id: OperationId, request_id: RequestId,
                          response: Response) -> dict:
        return lead_view(await write_once("crm.leads", operation_id, request_id, body.model_dump(),
                                          body.company, response))

    @app.get("/leads/by-operation/{operation_id}")
    async def lead_by_operation(operation_id: str) -> dict:
        fail_before_write("lookup:" + seen.get(operation_id, "-"))
        row = await fetch("SELECT * FROM crm.leads WHERE operation_id = %s", (operation_id,))
        if row is None:
            raise HTTPException(404, "no such operation")
        return lead_view(row)

    return app


def main() -> FastAPI:
    return create_app(os.environ["CRM_DSN"])
