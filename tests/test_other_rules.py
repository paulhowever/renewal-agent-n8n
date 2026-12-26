"""Правила тарифа, лида и встречи."""
import pytest

from tests.js import run
from tests.test_rules import EMPTY

PLANS = [{"plan_code": "start", "title": "Старт", "description": "Отчёты", "seat_month": "390.00"},
         {"plan_code": "team", "title": "Команда", "description": "Роли", "seat_month": "690.00"}]


def turn(text, intent="other", state=None, **slots):
    return {"Вход": {"text": text, "intent": intent, "slots": EMPTY | slots, "state": state or {}}}


def test_tariff_list_has_prices_from_the_database_and_keeps_the_talk_state():
    got = run("tariff_answer.js", {"plans": PLANS, "quote": None}, turn("Какие тарифы?", state={"awaiting": "renewal_consent"}))
    assert "«Старт» — 390,00 ₽" in got["answer"] and "«Команда» — 690,00 ₽" in got["answer"]
    assert got["state"] == {"awaiting": "renewal_consent"}


def test_tariff_total_and_conflict():
    q = {"status": "ok", "total": "102009.60", "discount_percent": "12.00", "rule_title": "год, от 10 мест"}
    args = turn("Сколько стоит «Команда» на 14 мест на год?", plan="team", seats=14, months=12)
    assert "102 009,60 ₽" in run("tariff_answer.js", {"plans": PLANS, "quote": q}, args)["answer"]
    got = run("tariff_answer.js", {"plans": PLANS, "quote": {"status": "rule_conflict"}}, args)
    assert (got["route"], got["reason"]) == ("handoff", "rule_conflict")


def test_lead_asks_only_for_what_is_missing():
    got = run("lead_fields.js", {}, turn("Хотим подключить компанию Орион", "new_lead", company="Орион"))
    assert got["ready"] is False
    assert "Орион" not in got["answer"] and "зовут" in got["answer"] and "мест" in got["answer"]
    got = run("lead_fields.js", {}, turn("Мария, 20 мест", state=got["state"], contact="Мария", seats=20))
    assert got["ready"] is True
    assert got["lead"] == {"company": "Орион", "contact": "Мария", "seats": 20}


def test_lead_fields_invented_by_the_model_are_dropped():
    got = run("lead_fields.js", {}, turn("Хотим подключиться", "new_lead", company="ООО Пример", contact="Иван", seats=10))
    assert got["ready"] is False
    assert got["state"]["company"] is None and got["state"]["contact"] is None and got["state"]["seats"] is None


SLOTS = [{"slot_id": f"s-{d}-{h}", "starts_at": f"2027-01-{d}T{h:02d}:00:00+03:00"}
         for d in (11, 12, 13) for h in (10, 11, 13, 15)]
CAL = {"statusCode": 200, "body": {"now": "2027-01-11T09:00:00+03:00", "slots": SLOTS}}


def meet(text, intent="meeting", state=None, **slots):
    return run("meeting_time.js", CAL, turn(text, intent, state, **slots))


def test_time_zone_is_asked_not_assumed():
    got = meet("Запишите на встречу завтра в 15:00", time="15:00", timezone="Europe/Moscow")
    assert got["step"] == "talk" and "часов" in got["answer"]
    got = meet("Екатеринбург", "other", got["state"])
    assert got["step"] == "talk" and "15:00" in got["answer"] and "13:00 по Москве" in got["answer"]
    assert got["state"]["slot_id"] == "s-12-13" and got["state"]["awaiting"] == "meeting_consent"


@pytest.mark.parametrize("text,slot", [
    ("завтра в 15:00 по Москве", "s-12-15"), ("в среду в 11:00, Москва", "s-13-11"),
    ("13 января в 10:00 мск", "s-13-10"), ("сегодня в 13:00 по Москве", "s-11-13"), ("12.01 в 15:00 мск", "s-12-15")])
def test_dates_are_resolved_by_code(text, slot):
    hour = text.split(":")[0][-2:]
    assert meet(text, time=f"{hour}:00")["state"]["slot_id"] == slot


def test_busy_time_offers_the_nearest_free_slots():
    got = meet("завтра в 12:00 мск", time="12:00")
    assert "занято" in got["answer"] and "1)" in got["answer"] and "3)" in got["answer"]
    assert meet("второй", "other", got["state"])["state"]["slot_id"] == got["state"]["options"][1]


def test_booking_needs_clear_consent():
    state = meet("завтра в 15:00 мск", time="15:00")["state"]
    assert meet("Да, записывайте", "confirm", state)["step"] == "book"
    assert meet("Наверное, подумаю", "confirm", state)["step"] == "talk"
    assert meet("Нет, не надо", "decline", state)["state"] == {}


def test_silent_calendar_goes_to_a_person():
    got = run("meeting_time.js", {"error": "timeout"}, turn("завтра в 15:00 мск", "meeting"))
    assert (got["step"], got["reason"]) == ("handoff", "calendar_unavailable")


@pytest.mark.parametrize("city,zone", [("Омск", "Asia/Omsk"), ("Мы в Томске", "Asia/Tomsk"), ("Москва", "Europe/Moscow"),
                                       ("мск", "Europe/Moscow"), ("мск+2", "Etc/GMT-5"), ("Петербург", "Europe/Moscow")])
def test_city_inside_another_city_name(city, zone):
    asked = meet("Запишите на встречу завтра в 15:00", time="15:00")
    assert meet(city, "other", asked["state"])["state"]["timezone"] == zone


def test_time_with_a_dot_is_not_a_date():
    got = meet("Созвон в среду в 13.00 по Москве", time="13:00")
    assert got["state"]["slot_id"] == "s-13-13"


# ---------- вторая независимая проверка 26.12.2026, до заморозки ----------
def test_total_for_other_terms_marks_the_open_offer():
    q = {"status": "ok", "total": "57657.60", "discount_percent": "12.00", "rule_title": "год, от 10 мест"}
    offer = {"awaiting": "renewal_consent", "plan_code": "team", "seats": 14, "months": 12, "offer_id": "o"}
    args = {"seats": 14, "months": 12}
    got = run("tariff_answer.js", {"plans": PLANS, "quote": q}, turn("А «Старт» на 14 мест на год?", "tariff", offer, plan="start", **args))
    assert got["state"] == offer | {"compared": True}
    got = run("tariff_answer.js", {"plans": PLANS, "quote": q}, turn("А «Команда» на 14 мест на год?", "tariff", offer, plan="team", **args))
    assert got["state"] == offer


LEAD = {"awaiting": "lead_fields", "company": "Орион", "contact": "Мария", "seats": None}


@pytest.mark.parametrize("text,intent,seats", [("Нет, 20 мест нам не нужно, передумали", "decline", 20),
                                               ("Нет, передумали, не надо", "decline", None), ("20 мест уже не нужно", "other", 20)])
def test_a_refusal_never_creates_a_lead(text, intent, seats):
    got = run("lead_fields.js", {}, turn(text, intent, LEAD, seats=seats))
    assert (got["ready"], got["state"], "не оформляю" in got["answer"]) == (False, {}, True)


def test_lead_question_is_not_asked_forever():
    state = LEAD
    for _ in range(2):
        got = run("lead_fields.js", {}, turn("ммм", "other", state))
        assert got["route"] == "new_lead"
        state = got["state"]
    got = run("lead_fields.js", {}, turn("ммм", "other", state))
    assert (got["route"], got["reason"], "answer" in got) == ("handoff", "not_understood", False)


def test_hour_equal_to_the_day_does_not_book_another_time():
    offered = meet("12 января в 15:00 мск", time="15:00")
    assert offered["state"]["awaiting"] == "meeting_consent"
    assert meet("Да, в 12", "confirm", offered["state"])["step"] == "talk"
    assert meet("Да, 12 января в 15:00 подходит", "confirm", offered["state"], time="15:00")["step"] == "book"


def test_a_day_the_client_cannot_do_is_not_offered():
    got = meet("Завтра не могу, давайте в среду в 11:00, Москва", time="11:00")
    assert got["state"]["slot_id"] == "s-13-11"


def test_reading_is_not_the_city_of_chita():
    assert "часовом поясе" in meet("Читали ваше предложение, хотим встречу завтра в 15:00", time="15:00")["answer"]
    assert meet("Мы в Чите, завтра в 15:00", time="15:00")["state"]["timezone"] == "Asia/Yakutsk"
