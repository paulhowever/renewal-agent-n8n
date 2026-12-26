"""Совместный прогон: в сводку попадают только вызовы модели после отметки."""
from contextlib import nullcontext

from stand.joint import gateway_view


class FakeStand:
    def __init__(self, db):
        self._db = db

    def db(self, name):
        return nullcontext(self._db)


def test_only_calls_after_the_mark_are_counted(db):
    for i, status in enumerate((200, 200, 502)):
        db.execute("INSERT INTO agent.model_calls (request_id, conversation_id, mode, model, request, status, reply, tokens_in, tokens_out, duration_ms)"
                   " VALUES (%s, 'c', 'remote', 'm', '{}', %s, '{}', 1, 1, %s)", (f"r{i}", status, 100 * (i + 1)))
        db.execute("INSERT INTO agent.handoffs (request_id, conversation_id, reason, summary, next_step) VALUES (%s, 'c', 'model_failed', 's', 'n')", (f"r{i}",))
    first = db.execute("SELECT min(id) AS id FROM agent.model_calls").fetchone()["id"]
    got, last = gateway_view(FakeStand(db), first)
    assert got["model_calls"] == 2 and got["model_statuses"] == {"200": 1, "502": 1}
    assert got["handoffs"] == {"model_failed": 2} and last == first + 2
