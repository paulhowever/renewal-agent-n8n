"""Эталон не доходит до модели: проверяем не код, а журнал того, что ей действительно ушло."""
import pytest

KEY = ("answer_checks", "expected_state", "routes_ok", "schema_version")


@pytest.mark.parametrize("path", ["message", "agent-message"])
def test_model_never_receives_the_answer_key(talk, path):
    t = talk(path=path)
    t.say("Нас было 8, станет 14. Сколько будет стоить продление на год?")
    mine = t.agent.execute("SELECT request::text AS r FROM agent.model_calls WHERE conversation_id = %s", (t.id,)).fetchall()
    assert mine and all("станет 14" in m["r"] for m in mine), "журнал пуст или не тот"
    assert "102009" not in mine[0]["r"] and "102 009" not in mine[0]["r"]  # до расчёта суммы в запросе нет
    everything = t.agent.execute("SELECT request::text AS r FROM agent.model_calls").fetchall()
    assert not [m for m in everything if any(k in m["r"] for k in KEY)]
