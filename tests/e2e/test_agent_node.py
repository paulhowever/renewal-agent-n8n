"""Агентский узел: проводка инструментов, память и общий приём событий."""
import uuid

ASK = "Нас было 8, станет 14. Сколько будет стоить продление на год?"


def test_agent_reads_the_same_price_and_writes_with_an_operation_id(talk):
    t = talk(path="agent-message")
    got = t.say(ASK)
    assert (got["route"], "102009.60" in got["answer"]) == ("renewal", True)
    event = uuid.uuid4().hex
    first = t.post("Да, оформляйте", event).json()
    assert "R-" in first["answer"]
    assert t.post("Да, оформляйте", event).json()["replay"] is True
    rows = t.renewals()
    assert [(r["seats"], str(r["total"])) for r in rows] == [(14, "102009.60")]
    assert rows[0]["operation_id"] == f"renewal:{t.account}:2027-01-31"


def test_agent_calls_are_logged_under_the_same_request_id(talk):
    t = talk(path="agent-message")
    rid = t.say(ASK)["request_id"]
    n = t.agent.execute("SELECT count(*) n FROM agent.model_calls WHERE request_id = %s", (rid,)).fetchone()["n"]
    assert n == 2  # выбор инструмента и ответ


def test_agent_handoff_is_stored(talk):
    t = talk(path="agent-message")
    assert t.say("Позовите менеджера")["route"] == "handoff"
    assert t.handoff()["reason"] == "agent_decision"
