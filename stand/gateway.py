"""Шлюз модели: один адрес для n8n, три режима за ним, журнал каждого вызова.

stub — имитация по правилам; local — модель на этом компьютере; remote — любой OpenAI-совместимый сервер.
request_id стоит в пути, потому что узел AI Agent не умеет передавать свой заголовок на каждый запрос.
"""
import json
import os
import time
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg_pool import AsyncConnectionPool
from pydantic import BaseModel, Field

from stand import stub

Mode = Literal["stub", "local", "remote"]


class ModelFault(BaseModel):
    key: str
    kind: Literal["invalid_json", "http_429"]
    count: int = Field(ge=1, le=100)


def create_app(dsn: str, mode: Mode, model: str = "stub", base_url: str = "", timeout_s: float = 12.0) -> FastAPI:
    left: dict[tuple[str, str], int] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with (AsyncConnectionPool(dsn, min_size=1, max_size=10) as pool,
                    httpx.AsyncClient(timeout=timeout_s) as client):
            app.state.pool, app.state.client = pool, client
            yield

    app = FastAPI(title="Model gateway", lifespan=lifespan)

    def take(key: str, kind: str) -> bool:
        n = left.get((key, kind), 0)
        left[(key, kind)] = max(n - 1, 0)
        return n > 0

    async def answer(conversation_id: str, body: dict) -> tuple[int, dict]:
        if take(conversation_id, "http_429"):
            return 429, {"error": {"message": "too many requests"}}
        if mode == "stub":
            status, reply = 200, stub.complete(body)
        else:
            try:
                r = await app.state.client.post(f"{base_url}/chat/completions", json=body)
                status, reply = r.status_code, r.json()
            except (httpx.HTTPError, json.JSONDecodeError) as e:
                return 502, {"error": {"message": type(e).__name__}}
        if status == 200 and take(conversation_id, "invalid_json"):
            reply["choices"][0]["message"]["content"] = '{"intent": "renewal", "seats": '
        return status, reply

    @app.post("/r/{conversation_id}/{request_id}/v1/chat/completions")
    async def chat(conversation_id: str, request_id: str, request: Request) -> JSONResponse:
        body = await request.json() | {"model": model, "stream": False}
        started = time.perf_counter()
        status, reply = await answer(conversation_id, body)
        ms = round((time.perf_counter() - started) * 1000)
        usage = reply.get("usage") or {}
        text = json.dumps(reply["choices"][0]["message"] if status == 200 else reply, ensure_ascii=False)
        async with app.state.pool.connection() as c:
            await c.execute(
                "INSERT INTO agent.model_calls (request_id, conversation_id, mode, model, request, status, reply,"
                " tokens_in, tokens_out, duration_ms) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (request_id, conversation_id, mode, model, json.dumps(body, ensure_ascii=False), status, text,
                 usage.get("prompt_tokens"), usage.get("completion_tokens"), ms))
        return JSONResponse(reply, status)

    @app.post("/admin/faults", status_code=204)
    async def add_fault(fault: ModelFault) -> None:
        left[(fault.key, fault.kind)] = fault.count

    @app.delete("/admin/faults", status_code=204)
    async def clear_faults() -> None:
        left.clear()

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True, "mode": mode, "model": model}

    return app


def main() -> FastAPI:
    return create_app(os.environ["AGENT_DSN"], os.environ["MODEL_MODE"], os.environ.get("MODEL_NAME", "stub"),
                      os.environ.get("MODEL_BASE_URL", ""))
