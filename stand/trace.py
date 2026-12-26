"""Журнал одного обращения: этапы n8n, вызовы модели и обращения к CRM и календарю по общему request_id."""
import sys

from stand.client import Stand


def show(stand: Stand, request_id: str) -> None:
    with stand.db("agent") as c:
        event = c.execute("SELECT * FROM agent.inbox_events WHERE request_id = %s", (request_id,)).fetchone()
        if event is None:
            sys.exit(f"нет обращения {request_id}")
        stages = c.execute("SELECT * FROM agent.stage_log WHERE request_id = %s ORDER BY id", (request_id,)).fetchall()
        calls = c.execute("SELECT * FROM agent.model_calls WHERE request_id = %s ORDER BY id", (request_id,)).fetchall()
    print(f"{request_id}  доставок обработано: {event['attempt']}  маршрут: {event['route']}")
    for s in stages:
        note = f"  {s['error_code']}" if s["error_code"] else ""
        print(f"  n8n     {s['stage']:<14}{s['duration_ms']:>6} мс  {s['outcome']}{note}")
    for m in calls:
        print(f"  модель  {m['mode'] + '/' + m['model']:<14}{m['duration_ms']:>6} мс  HTTP {m['status']}")
    for name, title in (("crm", "CRM"), ("calendar", "кален.")):
        with stand.db(name) as c:
            for r in c.execute(f"SELECT * FROM {name}.calls WHERE request_id = %s ORDER BY id", (request_id,)):
                ms = "—" if r["duration_ms"] is None else r["duration_ms"]
                print(f"  {title:<8}{r['method'] + ' ' + r['path'].split('/')[1]:<14}{ms:>6} мс  {r['outcome']}")


if __name__ == "__main__":
    show(Stand(), sys.argv[1])
