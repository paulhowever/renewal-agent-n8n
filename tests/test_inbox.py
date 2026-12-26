"""Приём событий: одна доставка обрабатывается один раз, а оборванная обработка не теряется."""
from concurrent.futures import ThreadPoolExecutor

ACCEPT = "SELECT * FROM agent.accept_event(%s, %s, %s, %s, %s)"


def accept(c, event="ev-1", execution="1"):
    return c.execute(ACCEPT, (event, "conv-1", "contact-1", "Да, оформляйте", execution)).fetchone()


def finish(c, request_id, text="Продлили", execution="1"):
    return c.execute("SELECT agent.finish_event(%s, %s, %s, %s) ok",
                     (request_id, execution, text, "renewal")).fetchone()["ok"]


def test_concurrent_deliveries_have_one_winner(connect):
    conns = [connect() for _ in range(8)]
    with ThreadPoolExecutor(8) as pool:
        got = list(pool.map(lambda p: accept(p[1], execution=str(p[0])), enumerate(conns)))
    assert sorted(g["decision"] for g in got) == ["in_progress"] * 7 + ["process"]
    assert len({g["request_id"] for g in got}) == 1


def test_late_repeat_returns_the_stored_answer(db):
    first = accept(db)
    finish(db, first["request_id"])
    again = accept(db, execution="2")
    assert again["decision"] == "replay"
    assert again["answer"] == "Продлили"


def test_interrupted_event_is_taken_over_after_the_lease(db):
    first = accept(db)
    assert accept(db, execution="2")["decision"] == "in_progress"
    db.execute("UPDATE agent.inbox_events SET lease_until = clock_timestamp() - interval '1 second'")
    taken = accept(db, execution="3")
    assert taken["decision"] == "process"
    assert taken["request_id"] == first["request_id"]
    assert taken["attempt"] == 2


def test_the_old_owner_cannot_overwrite_after_takeover(db):
    first = accept(db)
    db.execute("UPDATE agent.inbox_events SET lease_until = clock_timestamp() - interval '1 second'")
    accept(db, execution="3")
    assert finish(db, first["request_id"], "старый ответ", execution="1") is False
    assert finish(db, first["request_id"], "новый ответ", execution="3") is True
