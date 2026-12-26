"""Совместный прогон: стенд + отдельный сервер модели. Повторяет нагрузку и сохраняет, что видел шлюз.

python -m stand.joint --rates 1.0 2.0 --repeats 3 --out results/joint
Результаты лежат отдельно и в таблицы отложенного теста не попадают.
"""
import argparse
import json
import pathlib
from collections import Counter
from datetime import datetime, timezone

from stand.client import ROOT, Stand
from stand.load import run
from stand.score import percentile


def gateway_view(stand: Stand, since: int) -> tuple[dict, int]:
    """Вызовы модели и передачи человеку после отметки since."""
    with stand.db("agent") as db:
        calls = db.execute("SELECT id, request_id, status, duration_ms, tokens_in, tokens_out FROM agent.model_calls"
                           " WHERE id > %s ORDER BY id", (since,)).fetchall()
        people = db.execute("SELECT reason FROM agent.handoffs WHERE request_id = ANY(%s)", ([c["request_id"] for c in calls],)).fetchall()
    ms = [c["duration_ms"] for c in calls]
    return {"model_calls": len(calls), "model_statuses": dict(Counter(str(c["status"]) for c in calls)),
            "model_p50_ms": percentile(ms, 50), "model_p95_ms": percentile(ms, 95),
            "handoffs": dict(Counter(p["reason"] for p in people)), "each_call": calls}, max([since, *(c["id"] for c in calls)])


def main() -> None:
    a = argparse.ArgumentParser()
    a.add_argument("--rates", nargs="+", required=True)
    a.add_argument("--repeats", type=int, default=3)
    a.add_argument("--out", type=pathlib.Path, default=ROOT / "results/joint")
    args = a.parse_args()
    stand = Stand()
    with stand.db("agent") as db:
        last = db.execute("SELECT coalesce(max(id), 0) AS id FROM agent.model_calls").fetchone()["id"]
    for repeat in range(1, args.repeats + 1):
        for rate in args.rates:
            started = datetime.now(timezone.utc).isoformat(timespec="seconds")
            got = run(json.loads((ROOT / f"load/arrivals-joint-{rate}.json").read_text()))
            got |= {"started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            seen, last = gateway_view(stand, last)
            with (args.out / f"load-{rate}-{repeat}.json").open("x") as f:  # каждый прогон сохраняется сразу
                f.write(json.dumps(got | {"repeat": repeat} | seen, ensure_ascii=False, indent=1) + "\n")
            print(json.dumps({k: v for k, v in (got | {"repeat": repeat} | seen).items() if not k.startswith("each_")}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
