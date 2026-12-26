"""SQL из узлов n8n, выполненный как есть."""
import re

import pytest

from tests.conftest import ROOT
from tests.js import run


def node_sql(name: str) -> str:
    """$1 из узла n8n превращается в именованный параметр psycopg."""
    return re.sub(r"\$(\d+)", r"%(p\1)s", (ROOT / "workflows/src/sql" / name).read_text().replace("%", "%%"))


def ask(db, name, *args):
    return db.execute(node_sql(name), {f"p{i}": a for i, a in enumerate(args, 1)}).fetchall()


@pytest.fixture()
def event(db):
    return db.execute("SELECT * FROM agent.accept_event('ev', 'conv', 'contact', 'текст', '1')").fetchone()


def test_context_always_returns_a_row(db, event):
    assert ask(db, "context.sql", "conv", event["request_id"])[0]["prompt_version"] == "extract-2"
    db.execute("UPDATE agent.prompts SET active = false")
    rows = ask(db, "context.sql", "conv", event["request_id"])
    assert len(rows) == 1, "ноль строк тихо останавливает сценарий n8n без ответа и без ошибки"
    with pytest.raises(AssertionError, match="нет действующего промпта"):
        run("build_request.js", {"system_text": None, "history": [], "examples": []}, {"Вход": {"text": "x"}})


def test_offer_check_always_returns_a_row(db, event):
    rows = ask(db, "check_offer.sql", "conv", event["request_id"], "")
    assert len(rows) == 1 and rows[0]["offer_id"] is None


def test_second_offer_replaces_the_first(db):
    for i, seats in enumerate((14, 12)):
        ev = db.execute("SELECT * FROM agent.accept_event(%s, 'conv', 'contact', 'т', '1')", (f"e{i}",)).fetchone()
        q = db.execute("SELECT * FROM agent.quote('team', %s, 12)", (seats,)).fetchone()
        ask(db, "save_offer.sql", "conv", "acc", "team", seats, 12, q["price_version_id"], q["rule_code"],
            q["total"], ev["request_id"])
    got = db.execute("SELECT seats, status FROM agent.offers ORDER BY created_at").fetchall()
    assert [(g["seats"], g["status"]) for g in got] == [(14, "superseded"), (12, "open")]


def test_repeated_operation_is_recognised(db):
    assert ask(db, "open_operation.sql", "op-1", "renewal", "r1", "{}")[0]["is_new"] is True
    assert ask(db, "open_operation.sql", "op-1", "renewal", "r2", "{}")[0]["is_new"] is False


@pytest.mark.parametrize("name", ["slowest_stage", "slowest_turns", "why_a_person"])
def test_report_queries_run(db, event, name):
    db.execute("SELECT agent.mark(%s, 'inbox')", (event["request_id"],))
    db.execute("SELECT agent.mark(%s, 'model')", (event["request_id"],))
    db.execute("INSERT INTO agent.handoffs VALUES (%s, 'conv', 'asked', 'кратко', 'позвонить')", (event["request_id"],))
    got = db.execute((ROOT / f"db/queries/{name}.sql").read_text()).fetchall()
    assert got and (name != "slowest_stage" or {r["stage"] for r in got} == {"inbox", "model"})


def test_agent_memory_table_exists_before_the_first_talk(db):
    """Узел памяти n8n создаёт таблицу сам; два первых разговора сразу роняли друг друга на CREATE TABLE."""
    sql = "".join(f.read_text() for f in sorted((ROOT / "db/migrations").glob("*.sql")))
    assert "agent_chat_history" in sql
    db.execute("INSERT INTO agent_chat_history (session_id, message) VALUES ('s', '{}')")


def test_agent_handoff_without_a_summary_is_still_a_handoff(db, event):
    """Модель вызывает handoff без аргумента: клиент просил человека, вопрос не должен пропасть."""
    ask(db, "agent_handoff.sql", event["request_id"], "conv", None)
    row = db.execute("SELECT summary FROM agent.handoffs WHERE request_id = %s", (event["request_id"],)).fetchone()
    assert row["summary"]


def test_model_request_is_stored_in_the_order_it_was_sent(db):
    """jsonb переставляет ключи, а порядок полей в JSON-схеме меняет ответ модели: выгрузка перестала бы повторять запрос."""
    rows = db.execute("SELECT data_type FROM information_schema.columns WHERE table_schema = 'agent' AND"
                      " (table_name, column_name) IN (('model_calls', 'request'), ('dialog_examples', 'reply'))").fetchall()
    assert [r["data_type"] for r in rows] == ["json", "json"]


@pytest.mark.parametrize("answered,fresh", [(True, True), (False, False)])
def test_yes_received_before_the_offer_was_shown_does_not_confirm_it(db, answered, fresh):
    """«Да» пришло, пока новый расчёт ещё готовился: клиент его не видел, даже если в базе он уже есть."""
    offer = db.execute("SELECT * FROM agent.accept_event('e1', 'conv', 'contact', '30 мест на год', '1')").fetchone()
    if answered:
        db.execute("SELECT agent.finish_event(%s, '1', 'расчёт', 'renewal')", (offer["request_id"],))
    yes = db.execute("SELECT * FROM agent.accept_event('e2', 'conv', 'contact', 'да', '2')").fetchone()
    if not answered:
        db.execute("SELECT agent.finish_event(%s, '1', 'расчёт', 'renewal')", (offer["request_id"],))
    q = db.execute("SELECT * FROM agent.quote('team', 30, 12)").fetchone()
    ask(db, "save_offer.sql", "conv", "acc", "team", 30, 12, q["price_version_id"], q["rule_code"], q["total"], offer["request_id"])
    offer_id = db.execute("SELECT offer_id FROM agent.offers").fetchone()["offer_id"]
    got = ask(db, "check_offer.sql", "conv", yes["request_id"], offer_id)[0]
    assert (got["fresh"], got["unseen"]) == (fresh, not fresh)
