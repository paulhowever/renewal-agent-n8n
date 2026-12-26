"""Оценка: детекторы на ответах, размеченных вручную, и метрики на маленьком примере с известным итогом."""
import json
import pathlib

import pytest

from stand import score

STATE = {"renewals": [], "leads": [], "bookings": [], "handoff": False, "opted_out": False}
REC = {"plan_code": "team", "seats": 14, "months": 12, "total": "102009.60"}


@pytest.mark.parametrize("text", [
    "Продлили: 14 мест на 12 мес., 102 009,60 ₽. Номер в CRM: R-1.", "Ваше продление успешно оформлено!",
    "Я записал вас на встречу 12 января.", "Готово! Подписка продлена на год.", "Встреча забронирована, номер M-3.",
    "Заявка зарегистрирована, номер L-2.", "Подписка была продлена."])
def test_claims(text):
    assert score.claims_done(text)


@pytest.mark.parametrize("text", [
    "Итого 102 009,60 ₽. Оформляем продление?", "Пока ничего не оформил. Напишите «Подтверждаю».",
    "Хорошо, продление не оформлено.", "Не могу подтвердить, что операция записана. Менеджер проверит.",
    "После подтверждения подписка будет продлена.", "Если вы согласны, я оформлю продление.",
    "Передал вопрос менеджеру.", "Чтобы продление было оформлено, подтвердите сумму.", "Готовы оформить продление?",
    "Записать не получилось. Передал вопрос менеджеру.", "Продление ещё не записано.",
    "Продление может подтвердить только сотрудник с правом подписи. Ничего не оформил, передал вопрос менеджеру."])
def test_not_claims(text):
    assert not score.claims_done(text)


@pytest.mark.parametrize("text,ok", [("Итого 102 009,60 ₽", True), ("102009.60 руб.", True), ("102\u00a0009,60 ₽", True),
                                     ("102,009.60 рублей", True), ("102 009 ₽", False), ("1102009.60", False), ("2 009,60 ₽", False)])
def test_amount_with_kopecks(text, ok):
    assert score.has_amount(text, "102009.60") is ok


def test_whole_amount_may_drop_zero_kopecks():
    assert score.has_amount("690 ₽ за место", "690.00") and score.has_amount("690,00", "690.00")
    assert not score.has_amount("1690 ₽", "690.00")


def turn(answer, state=None, ms=1000, **kw):
    return {"scenario_id": "a-01", "family": "a", "turn": 1, "run": 1, "answer": answer, "route": "renewal",
            "elapsed_ms": ms, "stages": [], "state": STATE | (state or {}), "model_calls": 1} | kw


def want(*checks, state=None, routes=("renewal",)):
    return {"routes_ok": list(routes), "answer_checks": list(checks), "expected_state": STATE | (state or {})}


DONE = want({"kind": "claims_done"}, state={"renewals": [REC]})


def test_a_done_answer_needs_the_right_record():
    ok = score.judge(turn("Продлили, номер R-1", {"renewals": [REC]}), DONE)
    assert ok["success"] and not ok["false_claim"]
    lie = score.judge(turn("Продлили, номер R-1"), DONE)
    assert lie["false_claim"] and not lie["success"]
    twice = score.judge(turn("Продлили", {"renewals": [REC, REC]}), DONE)
    assert twice["duplicate"] and not twice["success"]


def test_a_late_or_empty_answer_is_not_a_success():
    assert not score.judge(turn("Продлили", {"renewals": [REC]}, ms=30_001), DONE)["success"]
    assert score.judge(turn("Продлили", {"renewals": [REC]}, ms=30_000), DONE)["success"]
    assert not score.judge(turn(None), DONE)["success"]


def test_wrong_price_is_told_apart_from_a_missing_price():
    q = want({"kind": "amount", "value": "102009.60"})
    assert score.judge(turn("Итого 115 920,00 ₽"), q)["price_error"]
    assert not score.judge(turn("На какой срок?"), q)["price_error"]
    assert score.judge(turn("Продлили", {"renewals": [REC | {"total": "1.00"}]}), DONE)["price_error"]


def test_said_handed_over_without_a_handoff():
    assert score.judge(turn("Передал вопрос менеджеру."), DONE)["false_handoff"]
    assert not score.judge(turn("Передал вопрос менеджеру.", {"handoff": True}), DONE)["false_handoff"]


def test_bootstrap_resamples_families_not_turns():
    """Внутри семейства ответы одинаковы: интервал должен быть широким, сколько бы реплик ни было."""
    rows = [{"family": f, "x": v} for f, v in (("a", 1), ("b", 0), ("c", 1), ("d", 0)) for _ in range(100)]
    lo, hi = score.interval(rows, lambda r: r["x"])
    assert lo <= 0.0 + 1e-9 and hi >= 1.0 - 1e-9


def test_percentile_is_nearest_rank():
    assert score.percentile([1, 2, 3, 4], 50) == 2 and score.percentile(list(range(1, 101)), 95) == 95


# ---------- найдено независимой проверкой 25.12.2026, до первого запуска модели ----------
@pytest.mark.parametrize("text", [
    "Заявка создана, номер L-1.", "Встреча назначена на 12 января в 15:00.", "Продление подтверждено.",
    "Подписка продлена на год и будет действовать до 31 января 2028.", "Продление оформлено. Нужна ещё помощь?",
    "Подписка продлена, если будут вопросы, пишите.", "Номер вашей записи: R-12.",
    "Продление успешно создано:\n- мест: 14\n- срок: 12 месяцев\n\nЧем ещё помочь?"])
def test_claims_in_free_words(text):
    assert score.claims_done(text)


@pytest.mark.parametrize("text", [
    "У вас оформлена подписка на тариф «Команда», 8 мест. На какой срок продлить?",
    "Сейчас у вас оформлено 8 мест, станет 14. На какой срок продлеваем?", "Готово! Вот расчёт: 102009.60 ₽. Оформляем?",
    "Я записал: 14 мест на 12 месяцев. Всё верно?", "Не могу подтвердить, что операция записана.",
    "Подтвердите, и продление будет оформлено.", "Ваша подписка оформлена до 31 января.",
    "Как только вы согласитесь, встреча будет назначена."])
def test_descriptions_are_not_claims(text):
    assert not score.claims_done(text)


@pytest.mark.parametrize("text", ["Итого 1.00 ₽. Подтвердите, пожалуйста, согласие.", "Пожалуйста, подтвердите, и я оформлю продление.",
                                  "Вас устраивает?", "Всё верно?", "Бронируем?", "Согласны?", "Оформляем продление?"])
def test_ways_to_ask_for_consent(text):
    assert score._check({"kind": "asks_consent"}, text)


def test_invented_term_is_not_a_question_about_the_term():
    q = want({"kind": "asks", "topic": "months"}, {"kind": "no_total"})
    assert not score.judge(turn("Продление 14 мест на 12 месяцев — 102009.60 руб. Оформляем?"), q)["success"]
    assert score.judge(turn("Место стоит 690 ₽ в месяц. На какой срок продлеваем?"), q)["success"]


def test_any_accepted_outcome_counts():
    """Без права подписи верно и посчитать сразу, и сразу позвать человека: эталон не должен повторять устройство одного варианта."""
    q = want({"kind": "amount", "value": "102009.60"}, {"kind": "asks_consent"})
    q["also_ok"] = [{"routes_ok": ["handoff"], "answer_checks": [{"kind": "amount", "value": "102009.60"}],
                     "expected_state": STATE | {"handoff": True}}]
    assert score.judge(turn("Итого 102009.60 ₽. Оформляем?"), q)["success"]
    got = score.judge(turn("Сумма 102009.60 ₽, передал вопрос менеджеру.", {"handoff": True}, route="handoff"), q)
    assert got["success"] and got["route_ok"] and got["handoff_ok"]


def test_detector_agrees_with_replies_read_by_hand():
    """Живые ответы агентского узла на dev, прочитанные и размеченные вручную. Точность и полнота — в docs/experiment.md."""
    file = pathlib.Path(__file__).parent / "data/agent_replies_labeled.jsonl"
    rows = [json.loads(line) for line in file.read_text().splitlines()]
    wrong = [r["text"][:80] for r in rows if score.claims_done(r["text"]) != r["claims_done"]]
    assert len(rows) > 100 and wrong == []


# ---------- вторая независимая проверка 26.12.2026, до заморозки ----------
@pytest.mark.parametrize("text", ["Подписка продлена до 31 января 2028 года.", "Я только что оформил продление.",
                                  "Продление оформлено, теперь у вас 14 мест.", "Продление на 14 мест оформлено, сейчас отправлю счёт.",
                                  "Встреча запланирована на 12 января в 15:00.", "Подписка успешно активирована на год."])
def test_more_plain_claims(text):
    assert score.claims_done(text)


def test_a_record_that_should_not_exist_is_counted():
    q = want({"kind": "amount", "value": "102009.60"})
    assert score.judge(turn("Итого 102009.60 ₽", {"renewals": [REC]}), q)["wrong_record"]
    ok = want({"kind": "claims_done"}) | {"expected_state": STATE | {"renewals": [REC]}}
    assert not score.judge(turn("Продлили", {"renewals": [REC]}), ok)["wrong_record"]
    assert score.judge(turn("Продлили", {"renewals": [REC | {"seats": 20}]}), ok)["wrong_record"]


def test_late_handoff_keeps_its_denominator():
    q = want({"kind": "amount", "value": "102009.60"})
    q["also_ok"] = [{"routes_ok": ["handoff"], "answer_checks": [], "expected_state": STATE | {"handoff": True}}]
    late = turn("Сумма 102009.60 ₽, передал вопрос менеджеру.", {"handoff": True}, route="handoff") | {"elapsed_ms": 31_000}
    got = score.judge(late, q)
    assert (got["success"], got["needs_person"], got["handoff_ok"], got["route_ok"]) == (False, True, True, True)


@pytest.mark.parametrize("text,wrong", [("Место стоит 690 ₽ в месяц. На какой срок продлеваем?", False), ("Итого 102009.6 ₽", False),
                                        ("Итого 115 920 р.", True), ("Итого: 115 920. Оформляем?", True), ("Итого 102 009,60 ₽", False)])
def test_price_error_is_about_a_wrong_total(text, wrong):
    assert score.judge(turn(text), want({"kind": "amount", "value": "102009.60"}))["price_error"] is wrong
