"""Прогон диалогов через стенд. Пишет только факты: ответ, время, состояние баз. Оценивает stand/score.py.

python -m stand.experiment --arm explicit --split dev --runs 1 --out results/имя.jsonl
"""
import argparse
import hashlib
import json
import pathlib
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import httpx

from stand.client import ROOT, Stand

PATHS = {"explicit": "message", "agent": "agent-message"}


def versions() -> dict:
    """Хеши всего, что влияет на ответ. По ним видно, что между заморозкой и тестом ничего не меняли."""
    def sha(*patterns: str) -> str:
        h = hashlib.sha256()
        for f in sorted(p for pattern in patterns for p in ROOT.glob(pattern)):
            h.update(f.relative_to(ROOT).as_posix().encode() + b"\0" + f.read_bytes())
        return h.hexdigest()
    return {"workflows": sha("workflows/*.json"), "database": sha("db/**/*.sql"),
            "stand": sha("stand/gateway.py", "stand/stub.py", "stand/crm.py", "stand/calendar_api.py", "stand/http_log.py"),
            "scoring": sha("stand/score.py", "stand/report.py", "stand/experiment.py"),
            "dialogs": sha("dialogs/dialogs.jsonl"), "expected": sha("dialogs/expected.jsonl")}


class Runner:
    def __init__(self, arm: str):
        self.stand, self.arm = Stand(), arm
        self.agent, self.crm, self.calendar = (self.stand.db(n) for n in ("agent", "crm", "calendar"))
        # Первая версия цены, а не действующая: прерванный прогон мог оставить изменённую.
        self.prices = self.agent.execute("SELECT DISTINCT ON (plan_code) plan_code, seat_month FROM agent.price_versions"
                                         " ORDER BY plan_code, price_version_id").fetchall()

    def reset(self) -> None:
        """Каждый диалог начинается с одинаковых пустых таблиц, исходных цен и без заказанных сбоев."""
        self.agent.execute("TRUNCATE agent.stage_log, agent.handoffs, agent.operations, agent.offers, agent.opt_outs,"
                           " agent.inbox_events, agent.conversations, agent.price_versions, agent_chat_history"
                           " RESTART IDENTITY CASCADE")
        for p in self.prices:
            self.agent.execute("INSERT INTO agent.price_versions (plan_code, seat_month) VALUES (%s, %s)",
                               (p["plan_code"], p["seat_month"]))
        self.crm.execute("TRUNCATE crm.renewals, crm.leads, crm.calls, crm.contacts, crm.accounts RESTART IDENTITY CASCADE")
        self.calendar.execute("TRUNCATE calendar.bookings, calendar.calls RESTART IDENTITY")
        for url in (self.stand.crm, self.stand.calendar, self.stand.gateway):
            httpx.delete(f"{url}/admin/faults").raise_for_status()

    def prepare(self, action: dict, account: str, contact: str, conversation: str) -> None:
        if action["do"] == "price":
            self.agent.execute("SELECT agent.publish_price(%s, %s)", (action["plan"], action["value"]))
        elif action["do"] == "take_slot":
            self.calendar.execute("INSERT INTO calendar.bookings (operation_id, request_id, slot_id, contact_id)"
                                  " VALUES (%s, 'other', %s, 'other')", (uuid.uuid4().hex, action["slot"]))
        else:
            key = {"account": account, "lookup": f"lookup:{account}", "conversation": conversation}[action["scope"]]
            self.stand.fault(action["service"], key, action["kind"], action["count"])

    def state(self, account: str, contact: str, conversation: str) -> dict:
        def rows(db, sql, *args):
            return db.execute(sql, args).fetchall()
        renewals = rows(self.crm, "SELECT plan_code, seats, months, total::text FROM crm.renewals WHERE account_id = %s"
                                  " ORDER BY renewal_no", account)
        leads = rows(self.crm, "SELECT company, contact, seats FROM crm.leads ORDER BY lead_no")
        bookings = rows(self.calendar, "SELECT slot_id FROM calendar.bookings WHERE contact_id = %s ORDER BY booking_no", contact)
        return {"renewals": renewals, "leads": leads, "bookings": [b["slot_id"] for b in bookings],
                "handoff": bool(rows(self.agent, "SELECT 1 FROM agent.handoffs WHERE conversation_id = %s", conversation)),
                "opted_out": bool(rows(self.agent, "SELECT 1 FROM agent.opt_outs WHERE contact_id = %s", contact))}

    def deliver(self, turn: dict, conversation: str, contact: str) -> tuple[int, int]:
        """Время — от отправки вебхука до ответа, по одним часам: с очередью n8n и сохранением ответа."""
        event = uuid.uuid4().hex

        def once(_=None) -> tuple[int, int]:
            started = time.perf_counter()
            status = self.stand.send(conversation, contact, turn["text"], event, PATHS[self.arm]).status_code
            return round((time.perf_counter() - started) * 1000), status
        if turn["deliver"] == "twice":
            with ThreadPoolExecutor(2) as pool:
                return max(pool.map(once, range(2)))
        first = once()
        if turn["deliver"] == "late":
            once()
        return first

    def play(self, dialog: dict, run: int):
        self.reset()
        account, contact, conversation = "acc-1", "contact-1", f"{dialog['scenario_id']}.{run}.{uuid.uuid4().hex[:8]}"
        if who := dialog["client"]:  # новой компании в CRM нет
            self.crm.execute("INSERT INTO crm.accounts VALUES (%s, 'Ромашка-Логистика', %s, %s, '2027-01-31')",
                             (account, who["plan"], who["seats"]))
            self.crm.execute("INSERT INTO crm.contacts VALUES (%s, %s, 'Анна', %s)", (contact, account, who["can_sign"]))
        for n, turn in enumerate(dialog["turns"], 1):
            for action in turn["before"]:
                self.prepare(action, account, contact, conversation)
            elapsed, status = self.deliver(turn, conversation, contact)
            event = None
            for _ in range(20):  # упавший сценарий закрывает отдельный сценарий ошибок, чуть позже ответа вебхука
                event = self.agent.execute("SELECT * FROM agent.inbox_events WHERE conversation_id = %s"
                                           " ORDER BY received_at DESC LIMIT 1", (conversation,)).fetchone()
                if event and event["status"] == "done":
                    break
                time.sleep(0.1)
            rid = event["request_id"] if event else None
            calls = self.agent.execute("SELECT model, request, status, tokens_in, tokens_out, duration_ms FROM agent.model_calls"
                                       " WHERE request_id = %s ORDER BY id", (rid,)).fetchall()
            stages = self.agent.execute("SELECT stage, duration_ms, outcome, error_code FROM agent.stage_log"
                                        " WHERE request_id = %s ORDER BY id", (rid,)).fetchall()
            sent = [{"scenario_id": dialog["scenario_id"], "family": dialog["family"], "split": dialog["split"],
                     "turn": n, "call": i, "request_id": rid} | {k: c[k] for k in (
                         "model", "request", "tokens_in", "tokens_out")} for i, c in enumerate(calls, 1)]
            yield sent, {"scenario_id": dialog["scenario_id"], "family": dialog["family"], "turn": n, "run": run,
                   "request_id": rid, "text": turn["text"], "answer": event and event["answer"],
                   "route": event and event["route"], "http_status": status, "elapsed_ms": elapsed,
                   "state": self.state(account, contact, conversation), "model_calls": len(calls),
                   "tokens_in": sum(c["tokens_in"] or 0 for c in calls), "tokens_out": sum(c["tokens_out"] or 0 for c in calls),
                   "model_ms": sum(c["duration_ms"] for c in calls), "stages": stages}


def weights(model: dict) -> dict:
    """Имя модели в Ollama — метка, под ней могут сменить файл. Поэтому записываем ещё и хеш."""
    if model["mode"] != "local":
        return {}
    for m in httpx.get("http://127.0.0.1:11434/api/tags").raise_for_status().json()["models"]:
        if m["name"] == model["model"]:
            return {"digest": m["digest"], "quantization": m["details"]["quantization_level"]}
    sys.exit(f"в Ollama нет модели {model['model']}")


def live(stand: Stand) -> dict:
    """Хеш промптов, примеров, цен и правил из самой базы: файл мог измениться, а стенд — остаться прежним."""
    out = {}
    with stand.db("agent") as c:
        for name, sql in {"prompts": "SELECT prompt_version, system_text FROM agent.prompts WHERE active ORDER BY 1",
                          "examples": "SELECT route, user_text, reply FROM agent.dialog_examples ORDER BY id",
                          "prices": "SELECT DISTINCT ON (plan_code) plan_code, seat_month FROM agent.price_versions"
                                    " ORDER BY plan_code, price_version_id",
                          "rules": "SELECT * FROM agent.discount_rules ORDER BY rule_code"}.items():
            rows = c.execute(sql).fetchall()
            out[name] = hashlib.sha256(json.dumps(rows, default=str, sort_keys=True).encode()).hexdigest()
    return out


def conditions(stand: Stand, prompts: dict) -> dict:
    """Всё, что должно совпасть с заморозкой: модель, промпты, хеши файлов и содержимое базы."""
    model = stand.mode()
    return {"model": model | weights(model), "prompts": prompts, "versions": versions(), "live": live(stand)}


def check_frozen(now: dict) -> None:
    """Отложенная выборка открывается только на замороженных версиях."""
    file = ROOT / "docs/frozen.json"
    if not file.exists():
        sys.exit("нет docs/frozen.json: сначала make freeze")
    frozen = json.loads(file.read_text())["conditions"]
    changed = [k for k in frozen if frozen[k] != now.get(k)]
    if changed:
        sys.exit(f"после заморозки изменилось: {', '.join(changed)}")


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--arm", choices=PATHS, required=True)
    a.add_argument("--split", choices=("dev", "test"), required=True)
    a.add_argument("--runs", type=int, default=1)
    a.add_argument("--families", nargs="*")
    a.add_argument("--first", type=int, default=6, help="сколько диалогов брать из семейства")
    a.add_argument("--out", type=pathlib.Path, required=True)
    args = a.parse_args()
    runner = Runner(args.arm)
    prompt = runner.agent.execute("SELECT kind, prompt_version FROM agent.prompts WHERE active").fetchall()
    dialogs = [d for d in map(json.loads, (ROOT / "dialogs/dialogs.jsonl").read_text().splitlines())
               if d["split"] == args.split and (not args.families or d["family"] in args.families)
               and int(d["scenario_id"][-2:]) <= args.first]
    prompts = {p["kind"]: p["prompt_version"] for p in prompt}
    now = conditions(runner.stand, prompts)
    if args.split == "test":
        check_frozen(now)
    head = {"arm": args.arm, "split": args.split, "runs": args.runs, **now,
            "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    kind = {"explicit": "extract", "agent": "agent"}[args.arm]
    # Готовый результат не перезаписывается. Журнал вызовов нужен для выгрузки, хватает первого повтора.
    with args.out.open("x") as f, args.out.with_suffix(".calls.jsonl").open("x") as log:
        f.write(json.dumps(head, ensure_ascii=False) + "\n")
        for run in range(1, args.runs + 1):
            for d in dialogs:
                for sent, row in runner.play(d, run):
                    for call in sent if run == 1 else ():
                        log.write(json.dumps(call | {"prompt_version": prompts[kind]}, ensure_ascii=False) + "\n")
                    f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
                f.flush()


if __name__ == "__main__":
    main()
