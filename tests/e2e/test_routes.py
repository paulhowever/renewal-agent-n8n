"""Остальные маршруты: тариф, лид, встреча, отказ, человек. На заглушке и на локальной модели одни и те же."""
import time
import uuid


def leads(t):
    return t.crm.execute("SELECT * FROM crm.leads WHERE operation_id LIKE %s ORDER BY lead_no",
                         ("lead:" + t.id + "%",)).fetchall()


def bookings(t):
    return t.calendar.execute("SELECT * FROM calendar.bookings WHERE contact_id = %s", (t.contact,)).fetchall()


def test_tariff_price_comes_from_the_database(talk):
    got = talk().say("Какие у вас тарифы?")
    assert got["route"] == "tariff_answer"
    assert "«Бизнес» — 1 190,00 ₽" in got["answer"]


def test_tariff_question_inside_a_renewal_does_not_lose_it(talk):
    t = talk()
    t.say("Нас было 8, станет 14. Сколько будет стоить продление на год?")
    assert t.say("А что входит в тариф Бизнес?")["route"] == "tariff_answer"
    assert "Продлили: 14 мест" in t.say("Да, оформляйте")["answer"]
    assert len(t.renewals()) == 1


def test_new_lead_is_asked_and_saved_once(talk):
    t, company = talk(), "Орион" + uuid.uuid4().hex[:6]
    assert "сколько нужно мест" in t.say(f"Хотим подключить сервис, компания {company}")["answer"]
    text, event = "Меня зовут Мария, нужно 20 мест", uuid.uuid4().hex
    t.fault("crm", company, "lost_reply")
    assert "Записал заявку L-" in t.post(text, event).json()["answer"]
    t.post(text, event)
    assert [(r["company"], r["contact"], r["seats"]) for r in leads(t)] == [(company, "Мария", 20)]


def test_meeting_is_booked_after_zone_slot_and_consent(talk):
    t = talk()
    t.free("s-2027-01-12-13")
    assert "часовом поясе" in t.say("Хотим созвон завтра в 15:00")["answer"]
    assert "13:00 по Москве" in t.say("Екатеринбург")["answer"]
    assert bookings(t) == []
    t.fault("calendar", t.contact, "lost_reply")
    assert "Записал: вторник, 12 января, 15:00 вашего времени" in t.say("Да, подтверждаю")["answer"]
    assert [b["slot_id"] for b in bookings(t)] == ["s-2027-01-12-13"]


def test_slot_taken_between_offer_and_consent_offers_another(talk):
    t = talk()
    t.free("s-2027-01-14-11")
    t.say("Созвон 14.01 в 11:00 по Москве")
    t.calendar.execute("INSERT INTO calendar.bookings (operation_id, request_id, slot_id, contact_id)"
                       " VALUES (%s, 'x', 's-2027-01-14-11', 'other')", (uuid.uuid4().hex,))
    got = t.say("Да, подтверждаю")
    assert "только что заняли" in got["answer"] and "Записал" not in got["answer"]
    assert bookings(t) == []


def test_opt_out_stops_the_bot_and_the_open_offer(talk):
    t = talk()
    t.say("Нас было 8, станет 14. Сколько будет стоить продление на год?")
    assert t.say("Больше не пишите мне")["route"] == "opt_out"
    assert t.say("Да, оформляйте")["route"] == "handoff"
    assert t.handoff()["reason"] == "opted_out_contact_wrote"
    assert t.renewals() == []


def test_request_for_a_person_has_a_note(talk):
    t = talk()
    t.say("Нас станет 14, хотим продлить")
    assert t.say("Позовите менеджера")["route"] == "handoff"
    h = t.handoff()
    assert h["reason"] == "client_asked" and "14" in h["summary"] and h["next_step"]


def test_unclear_message_is_asked_once_then_handed_over(talk):
    t = talk()
    # Живая модель может сразу решить, что нужен человек. Действий в любом случае нет, а второй раз не переспрашиваем.
    assert t.say("Ыыы")["route"] in ("clarify", "handoff")
    assert t.say("Ыыы")["route"] == "handoff"
    assert t.renewals() == [] and leads(t) == []


def test_silent_calendar_goes_to_a_person(talk):
    t = talk()
    t.fault("calendar", t.contact, "unavailable")
    assert t.say("Хотим созвон завтра в 15:00 по Москве")["route"] == "handoff"


def test_a_crashed_workflow_is_closed_by_the_error_workflow(talk):
    """Сломанное состояние роняет узел: клиент не получает «готово», а событие уходит человеку."""
    t = talk()
    t.say("Какие у вас тарифы?")
    t.agent.execute("UPDATE agent.conversations SET state = 'null' WHERE conversation_id = %s", (t.id,))
    event = uuid.uuid4().hex
    t.post("Да", event)
    for _ in range(40):
        if t.handoff():
            break
        time.sleep(0.25)
    assert t.handoff()["reason"] == "workflow_error"
    assert "менеджеру" in t.post("Да", event).json()["answer"]


def test_second_company_in_one_conversation_is_a_second_lead(talk):
    t = talk()
    t.say("Хотим подключить сервис, компания Орион, меня зовут Мария, нужно 20 мест")
    got = t.say("Хотим подключить ещё одну: компания Вега, меня зовут Пётр, нужно 5 мест")
    assert "Вега" in got["answer"]
    assert [(r["company"], r["seats"]) for r in leads(t)] == [("Орион", 20), ("Вега", 5)]
