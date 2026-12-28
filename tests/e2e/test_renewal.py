import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import pytest

ASK = "Нас было 8, станет 14. Сколько будет стоить продление на год?"
YES = "Да, оформляйте"


def test_demo_lost_reply_and_repeated_webhook_make_one_renewal(talk):
    t = talk()
    assert "102 009,60 ₽" in t.say(ASK)["answer"]
    assert t.renewals() == []
    t.fault("crm", t.account, "lost_reply")
    event = uuid.uuid4().hex
    first = t.post(YES, event).json()
    late = t.post(YES, event).json()
    assert first["answer"].startswith("Продлили: 14 мест на 12 мес., 102 009,60 ₽. Номер в CRM: R-")
    assert late["replay"] is True and late["answer"] == first["answer"]
    rows = t.renewals()
    assert [(r["seats"], r["months"], r["total"]) for r in rows] == [(14, 12, Decimal("102009.60"))]
    assert t.writes() == 1  # запись не повторяли: её нашли чтением


def test_two_concurrent_deliveries_make_one_renewal(talk):
    t = talk()
    t.say(ASK)
    event = uuid.uuid4().hex
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(lambda _: t.post(YES, event), range(2)))
    assert sorted(g.status_code for g in got) in ([200, 200], [200, 202])
    assert len(t.renewals()) == 1
    assert "Продлили" in t.post(YES, event).json()["answer"]


def test_consent_sent_twice_as_two_events_makes_one_renewal(talk):
    t = talk()
    t.say(ASK)
    with ThreadPoolExecutor(2) as pool:
        got = list(pool.map(lambda _: t.post(YES, uuid.uuid4().hex).json(), range(2)))
    assert len(t.renewals()) == 1
    assert all("Продлили" in g["answer"] for g in got)


def test_silent_crm_never_gets_a_done_answer(talk):
    t = talk()
    t.say(ASK)
    t.fault("crm", t.account, "lost_reply")
    t.fault("crm", "lookup:" + t.account, "unavailable", 10)
    got = t.say(YES)
    assert got["route"] == "handoff"
    assert "Продлили" not in got["answer"]
    h = t.handoff()
    assert h["reason"] == "write_result_unknown" and h["next_step"] and "Да, оформляйте" in h["summary"]
    assert len(t.renewals()) == 1  # запись есть, но бот этого не знает и не утверждает


def test_refused_write_is_repeated_once_only_after_a_read_says_no(talk):
    t = talk()
    t.say(ASK)
    t.fault("crm", t.account, "http_429")
    assert "Продлили" in t.say(YES)["answer"]
    assert len(t.renewals()) == 1
    assert t.writes() == 2


def test_price_change_before_consent_asks_again(talk):
    t = talk("start", 3)  # этот тариф меняет только один тест
    assert "32 760,00 ₽" in t.say("Хотим продлить 7 мест на год")["answer"]
    t.agent.execute("SELECT agent.publish_price('start', 400.00)")
    try:
        got = t.say(YES)
        assert "Цена изменилась" in got["answer"] and "33 600,00 ₽" in got["answer"]
        assert t.renewals() == []
        assert "33 600,00 ₽" in t.say(YES)["answer"]
        assert t.renewals()[0]["total"] == Decimal("33600.00")
    finally:
        t.agent.execute("SELECT agent.publish_price('start', 390.00)")


def test_contact_without_the_right_to_sign_changes_nothing(talk):
    t = talk(can_sign=False)
    t.say(ASK)
    assert t.say(YES)["route"] == "handoff"
    assert t.handoff()["reason"] == "no_right_to_sign"
    assert t.renewals() == []


def test_rule_conflict_goes_to_a_person_without_a_price(talk):
    t = talk("business", 12)
    got = t.say("Продлите 12 мест на год")
    assert t.handoff()["reason"] == "rule_conflict"
    assert "₽" not in got["answer"]


def test_missing_term_is_asked_then_quoted(talk):
    t = talk()
    assert "На какой срок" in t.say("Нас станет 14 человек, хотим продлить")["answer"]
    assert "102 009,60 ₽" in t.say("на год")["answer"]


def test_one_more_year_does_not_add_seats(talk):
    t = talk()
    t.say("Продлите ещё год на 13 сотрудников")
    t.say("Да, подтверждаю")
    assert [(r["seats"], r["months"]) for r in t.renewals()] == [(13, 12)]


@pytest.mark.parametrize("text", ["5 мест добавьте", "Добавьте, пожалуйста, к нашей подписке 5 мест", "Нужно на 5 человек больше"])
def test_added_seats_are_asked_wherever_the_word_stands(talk, text):
    t = talk()
    assert "всего на новый срок?" in t.say(f"{text}, продлите на год")["answer"]
    t.say("Да, подтверждаю")
    assert t.renewals() == []
    t.say("Всего будет 13")
    t.say("Да, подтверждаю")
    assert [(r["seats"], r["months"]) for r in t.renewals()] == [(13, 12)]


@pytest.mark.parametrize("text", ["Нас стало меньше на 3 человека", "Откажемся от 3 мест", "Нам не нужны 3 места", "Уберите 3 места"])
def test_decrease_is_never_offered_as_the_total(talk, text):
    t = talk()
    assert "всего на новый срок?" in t.say(f"{text}, продлите на год")["answer"]
    t.say("Да, подтверждаю")
    assert t.renewals() == []
    t.say("Всего будет 5")
    t.say("Да, подтверждаю")
    assert [r["seats"] for r in t.renewals()] == [5]


@pytest.mark.parametrize("before,text", [
    ([], "Нужно -2 места, продлите на год"), ([], "Нас стало на 10 человек больше, продлите на год"),
    ([], "К нам пришли новые сотрудники, 5 человек, продлите на год"), ([], "Можно ещё расчёт на 12 мест, продлите на год"),
    ([ASK], "Добавьте ещё 2 места")])
def test_what_is_not_a_plain_count_is_asked_not_offered(talk, before, text):
    t = talk()
    for turn in before:
        t.say(turn)
    assert "всего на новый срок?" in t.say(text)["answer"]
    t.say("Да, подтверждаю")
    assert t.renewals() == []


def test_addition_after_the_question_is_not_counted_from_the_crm(talk):
    t = talk()
    t.say(ASK)
    for text in ["Добавьте ещё 2 места", "Ещё 2 места"]:
        assert "всего на новый срок?" in t.say(text)["answer"]
    assert "сейчас 8, станет 16" in t.say("Всего будет 16")["answer"]
    assert t.renewals() == []
    t.say("Да, подтверждаю")
    assert [r["seats"] for r in t.renewals()] == [16]


def test_the_same_addition_again_and_again_goes_to_a_person(talk):
    t = talk()
    t.say(ASK)
    for text in ["Добавьте ещё 2 места", "Ещё 2 места"]:
        t.say(text)
    assert t.say("Ещё 2 места")["route"] == "handoff"
    t.say("Да, подтверждаю")
    assert t.renewals() == []


def test_addition_after_the_question_over_a_named_number_is_asked_again(talk):
    t = talk()
    assert "На какой срок" in t.say("Нас станет 14, сколько продление?")["answer"]
    for text in ["Добавьте ещё 2 места", "Ещё 2 места, на год"]:
        assert "всего на новый срок?" in t.say(text)["answer"]
    assert "сейчас 8, станет 16" in t.say("Всего будет 16")["answer"]
    assert t.renewals() == []
    t.say("Да, подтверждаю")
    assert [(r["seats"], r["months"]) for r in t.renewals()] == [(16, 12)]


def test_addition_after_a_question_without_an_offer_is_asked_again(talk):
    t = talk()
    assert "всего на новый срок?" in t.say("Нужно -2 места, продлите на год")["answer"]
    assert "всего на новый срок?" in t.say("Ещё 2 места")["answer"]


ADD = "Добавьте ещё 2 места, продлите на год"


@pytest.mark.parametrize("before,text,done", [
    (["Команда выросла, нужно 14 мест, продлите на год"], "Ещё 2 места", []),
    (["Нужно 10 мест и ещё 5, продлите на год"], "Ещё 5 мест", []),
    ([ASK, "Хочу созвон"], ADD, []),
    (["Какой тариф на 14 мест на год, сколько стоит команда?"], ADD, []),
    ([ASK, "Нет, не надо"], ADD, []),
    ([ASK, "Позовите менеджера"], ADD, []),
    ([ASK, YES], ADD, [14])],
    ids=["unclear-number", "two-numbers", "meeting", "tariff-price", "refusal", "person", "renewed"])
def test_addition_is_asked_whatever_was_said_before(talk, before, text, done):
    """Где бы число ни потерялось, прибавку бот не считает: в расчёт идёт только итог, который назвал клиент."""
    t = talk()
    for turn in before:
        t.say(turn)
    answer = t.say(text)["answer"]
    assert "всего на новый срок?" in answer and "₽" not in answer
    t.say("Да, подтверждаю")
    assert [r["seats"] for r in t.renewals()] == done


def test_answer_in_the_words_of_the_question_is_a_total(talk):
    t = talk()
    assert "Сколько мест должно быть всего" in t.say(ADD)["answer"]
    assert "сейчас 8, станет 12" in t.say("Всего должно быть 12 мест")["answer"]
    t.say("Да, подтверждаю")
    assert [(r["seats"], r["months"]) for r in t.renewals()] == [(12, 12)]


def test_offer_names_the_seats_now_and_after(talk):
    t = talk()
    assert "сейчас 8, станет 14" in t.say(ASK)["answer"]
    assert "сейчас" not in t.say("Продлите 8 мест на год")["answer"]


def test_unclear_number_of_seats_is_asked_before_any_write(talk):
    t = talk()
    assert "Сколько мест должно быть всего на новый срок?" in t.say("Продлите ещё на год и 5 сотрудников")["answer"]
    t.say("Да, подтверждаю")
    assert t.renewals() == []
    t.say("Всего будет 13")
    t.say("Да, подтверждаю")
    assert [(r["seats"], r["months"]) for r in t.renewals()] == [(13, 12)]


def test_doubt_is_not_consent(talk):
    t = talk()
    t.say(ASK)
    assert "ничего не оформил" in t.say("ок, мы подумаем и вернёмся")["answer"]
    assert t.renewals() == []


def test_one_broken_model_reply_is_retried_and_two_go_to_a_person(talk):
    t = talk()
    t.fault("gateway", t.id, "invalid_json")
    assert "102 009,60 ₽" in t.say(ASK)["answer"]
    t = talk()
    t.fault("gateway", t.id, "invalid_json", 2)
    assert t.say(ASK)["route"] == "handoff"
    assert t.handoff()["reason"] == "invalid_model_json"


def test_stages_of_one_request_add_up_and_share_the_id(talk):
    t = talk()
    t.say(ASK)
    rid = t.say(YES)["request_id"]
    stages = t.agent.execute("SELECT stage, duration_ms FROM agent.stage_log WHERE request_id = %s ORDER BY id",
                             (rid,)).fetchall()
    assert [s["stage"] for s in stages] == ["inbox", "model", "consent_check", "crm_write", "answer"]
    total = t.agent.execute("SELECT extract(epoch FROM answered_at - received_at) * 1000 ms FROM agent.inbox_events"
                            " WHERE request_id = %s", (rid,)).fetchone()["ms"]
    assert abs(sum(s["duration_ms"] for s in stages) - float(total)) < 10
    assert t.agent.execute("SELECT count(*) n FROM agent.model_calls WHERE request_id = %s", (rid,)).fetchone()["n"] == 1
    assert t.crm.execute("SELECT count(*) n FROM crm.calls WHERE request_id = %s", (rid,)).fetchone()["n"] == 2


# ---------- повторный запрос и «да» к увиденному предложению ----------
def test_unknown_write_then_a_new_request_is_still_one_renewal(talk):
    """Итог записи неизвестен, клиент просит снова: второе «да» находит первую запись, а не создаёт ещё одну."""
    t = talk()
    t.say(ASK)
    t.fault("crm", t.account, "lost_reply")
    t.fault("crm", "lookup:" + t.account, "unavailable", 3)
    assert t.say(YES)["route"] == "handoff"
    t.say("Продлите 14 мест на год")
    assert "Продлили: 14 мест" in t.say(YES)["answer"]
    assert len(t.renewals()) == 1


def test_two_conversations_of_one_client_make_one_renewal(talk):
    t, other = talk(), talk()
    other.contact, other.account = t.contact, t.account
    t.say(ASK)
    other.say("Продлите 20 мест на год")
    assert "Продлили: 14 мест" in t.say(YES)["answer"]
    assert other.say(YES)["route"] == "handoff"  # на этот период уже есть продление, условия другие
    assert [r["seats"] for r in t.renewals()] == [14]


def test_yes_belongs_to_the_offer_the_client_has_seen(talk):
    """«Да» отправлено, пока новый расчёт ещё не показан: в CRM не должны попасть новые условия."""
    t = talk()
    t.say(ASK)
    t.fault("gateway", t.id, "http_429")  # новый расчёт задержится на повтор, «да» придёт раньше него
    with ThreadPoolExecutor(2) as pool:
        new = pool.submit(t.post, "Продление на год, 30 мест", uuid.uuid4().hex)
        time.sleep(0.4)
        pool.submit(t.post, YES, uuid.uuid4().hex).result()
        new.result()
    assert 30 not in [r["seats"] for r in t.renewals()]
