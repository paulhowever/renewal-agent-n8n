"""Нагрузка: вебхуки по сохранённому расписанию, потом сверка CRM. Имена и суммы вымышлены.

python -m stand.load plan --rate 0.2 --count 20 --out load/arrivals-0.2.json   — составить расписание
python -m stand.load run load/arrivals-0.2.json --out results/load-….json      — отправить и сверить
"""
import argparse
import json
import pathlib
import random
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from stand.client import ROOT, Stand
from stand.score import LIMIT_MS, percentile


def plan(rate: float, count: int, seed: int) -> dict:
    """Пуассоновский поток новых разговоров. Реплики — из выборки dev: отложенные диалоги для нагрузки не берём."""
    rng, at, arrivals = random.Random(seed), 0.0, []
    expected = {(e["scenario_id"], e["turn"]): e for e in map(
        json.loads, (ROOT / "dialogs/expected.jsonl").read_text().splitlines())}
    ready = [d for d in map(json.loads, (ROOT / "dialogs/dialogs.jsonl").read_text().splitlines())
             if d["split"] == "dev" and d["family"] in ("seats_up", "seats_down", "same_seats")]
    for _ in range(count):
        at += rng.expovariate(rate)
        d = rng.choice(ready)
        arrivals.append({"at_s": round(at, 3), "scenario_id": d["scenario_id"], "client": d["client"],
                         "turns": [t["text"] for t in d["turns"]],
                         "renewals": expected[d["scenario_id"], len(d["turns"])]["expected_state"]["renewals"]})
    return {"rate_per_s": rate, "seed": seed, "arrivals": arrivals}


def run(schedule: dict) -> dict:
    stand, tag = Stand(), uuid.uuid4().hex[:8]
    people = [(f"acc-load-{tag}-{i}", f"contact-load-{tag}-{i}", a) for i, a in enumerate(schedule["arrivals"])]
    with stand.db("crm") as crm:
        for account, contact, a in people:
            crm.execute("INSERT INTO crm.accounts VALUES (%s, 'Нагрузка', %s, %s, '2027-01-31')",
                        (account, a["client"]["plan"], a["client"]["seats"]))
            crm.execute("INSERT INTO crm.contacts VALUES (%s, %s, 'Анна', %s)", (contact, account, a["client"]["can_sign"]))
    started = time.perf_counter()

    def talk(person) -> list[dict]:
        """Поток открытый: новый разговор начинается по расписанию, даже если прежние ещё ждут ответа."""
        _, contact, a = person
        time.sleep(max(0.0, a["at_s"] - (time.perf_counter() - started)))
        out = []
        for text in a["turns"]:
            sent = time.perf_counter()
            try:
                status = stand.send(contact, contact, text).status_code
            except Exception as e:  # обрыв под нагрузкой — тоже результат
                status = type(e).__name__
            out.append({"status": status, "ms": round((time.perf_counter() - sent) * 1000), "sent_s": round(sent - started, 3)})
        return out

    with ThreadPoolExecutor(len(people)) as pool:
        turns = [t for ts in pool.map(talk, people) for t in ts]
    with stand.db("crm") as crm:
        rows = crm.execute("SELECT account_id, plan_code, seats, months, total::text FROM crm.renewals"
                           " WHERE account_id LIKE %s", (f"acc-load-{tag}-%",)).fetchall()
    got = {account: [{k: r[k] for k in r if k != "account_id"} for r in rows if r["account_id"] == account]
           for account, _, _ in people}
    ms = [t["ms"] for t in turns]
    return {"model": stand.mode(), "rate_per_s": schedule["rate_per_s"], "seed": schedule["seed"],
            "conversations": len(people), "crm_right": sum(got[acc] == a["renewals"] for acc, _, a in people),
            "crm_duplicates": sum(len(v) > 1 for v in got.values()),
            "crm_missing": sum(bool(a["renewals"]) and not got[acc] for acc, _, a in people),
            "turns": len(turns), "http_errors": sum(t["status"] != 200 for t in turns),
            "late": sum(t["ms"] > LIMIT_MS for t in turns),
            "p50_ms": percentile(ms, 50), "p95_ms": percentile(ms, 95), "each_turn": turns}


def main() -> None:
    a = argparse.ArgumentParser()
    sub = a.add_subparsers(dest="do", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--rate", type=float, required=True)
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--seed", type=int, default=20261225)
    r = sub.add_parser("run")
    r.add_argument("schedule", type=pathlib.Path)
    for x in (p, r):
        x.add_argument("--out", type=pathlib.Path, required=True)
    args = a.parse_args()
    got = plan(args.rate, args.count, args.seed) if args.do == "plan" else run(json.loads(args.schedule.read_text()))
    with args.out.open("x") as f:
        f.write(json.dumps(got, ensure_ascii=False, indent=1) + "\n")
    if args.do == "run":
        print({k: v for k, v in got.items() if k != "each_turn"})


if __name__ == "__main__":
    main()
