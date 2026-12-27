"""Правила, которые решают вместо модели: проверка JSON, маршрут, условия, согласие."""
import json

import pytest

from tests.js import run

EMPTY = {"seats": None, "months": None, "plan": None, "company": None,
         "contact": None, "date": None, "time": None, "timezone": None}
CLIENT = {"contact_id": "contact-romashka", "account_id": "acc-romashka", "company": "Ромашка-Логистика",
          "plan_code": "team", "seats": 8, "can_sign": True, "paid_until": "2027-01-31"}


def reply(content):
    return {"statusCode": 200, "body": {"model": "stub", "choices": [{"message": {"content": content}}]}}


def test_valid_reply_is_parsed():
    got = run("check_reply.js", reply(json.dumps({"intent": "renewal", **EMPTY, "seats": 14, "months": 12})))
    assert got["valid"] is True
    assert (got["intent"], got["slots"]["seats"], got["slots"]["months"]) == ("renewal", 14, 12)


@pytest.mark.parametrize("content", [
    '{"intent": "renewal", "seats": 14', "Конечно! Сейчас посчитаю.", '{"intent": "sell_everything"}',
    json.dumps({"intent": "renewal", **EMPTY, "seats": "много"}),
    json.dumps({"intent": "renewal", **EMPTY, "seats": 14.5}), "null", ""])
def test_broken_reply_never_reaches_the_rules(content):
    got = run("check_reply.js", reply(content))
    assert (got["valid"], got["error_code"]) == (False, "invalid_model_json")


def test_model_http_error_is_not_a_json_error():
    got = run("check_reply.js", {"statusCode": 429, "body": {"error": "busy"}})
    assert (got["valid"], got["error_code"]) == (False, "model_http_429")


def route(intent, state=None, opted_out=False, valid=True):
    return run("choose_route.js", {"valid": valid, "error_code": None if valid else "invalid_model_json",
                                   "intent": intent, "slots": EMPTY},
               {"Прочитать разговор": {"state": state or {}, "opted_out": opted_out}})


@pytest.mark.parametrize("intent,state,want", [
    ("renewal", {}, "renewal"), ("tariff", {}, "tariff_answer"), ("new_lead", {}, "new_lead"),
    ("meeting", {}, "meeting"), ("human", {}, "handoff"), ("opt_out", {}, "opt_out"),
    ("confirm", {"awaiting": "renewal_consent"}, "renewal"),
    ("confirm", {"awaiting": "meeting_consent"}, "meeting"),
    ("other", {"awaiting": "renewal_terms"}, "renewal"),
    ("opt_out", {"awaiting": "renewal_consent"}, "opt_out"),
    ("other", {}, "clarify"), ("confirm", {}, "clarify"), ("other", {"unclear": 1}, "handoff")])
def test_route(intent, state, want):
    assert route(intent, state)["route"] == want


def test_broken_model_and_opted_out_contact_go_to_a_person():
    assert route(None, valid=False)["reason"] == "invalid_model_json"
    assert route("renewal", opted_out=True)["reason"] == "opted_out_contact_wrote"


def terms(text, intent="renewal", state=None, **slots):
    return run("renewal_terms.js", {"statusCode": 200, "body": CLIENT},
               {"Вход": {"text": text, "intent": intent, "slots": EMPTY | slots, "state": state or {}}})


def test_full_question_is_ready_for_a_quote():
    got = terms("Нас было 8, станет 14. Сколько будет стоить продление на год?", seats=14, months=12)
    assert (got["step"], got["seats"], got["months"], got["plan_code"]) == ("quote", 14, 12, "team")


def test_missing_term_is_asked_and_the_known_part_is_kept():
    got = terms("Нас станет 14, сколько продление?", seats=14)
    assert (got["step"], got["missing"], got["state"]["seats"]) == ("ask", "months", 14)
    got = terms("на год", "other", got["state"], months=12)
    assert (got["step"], got["seats"], got["months"]) == ("quote", 14, 12)


def test_added_seats_are_asked_not_summed():
    got = terms("Добавим ещё 6 мест, продлите на год", seats=6, months=12)
    assert (got["step"], got["seats"]) == ("ask", None)


@pytest.mark.parametrize("text", ["Нас станет четырнадцать, на год", "14 чел, год"])
def test_numbers_in_words_and_digits_are_grounded(text):
    assert terms(text, seats=14, months=12)["step"] == "quote"


def test_a_number_the_client_never_said_is_asked_again():
    got = terms("Хотим продлить на год", seats=20, months=12)
    assert (got["step"], got["missing"]) == ("ask", "seats")


CONSENT = {"awaiting": "renewal_consent", "seats": 14, "months": 12, "offer_id": "offer-1"}


@pytest.mark.parametrize("text", ["Да, оформляйте", "да", "Подтверждаю", "ок, согласны", "Хорошо, продлевайте"])
def test_clear_consent(text):
    assert terms(text, "confirm", CONSENT)["step"] == "confirm"


@pytest.mark.parametrize("text", ["Мы подумаем", "Да нет, наверное", "А скидка точно действует?", "Не оформляйте",
                                  "Согласую с директором и вернусь", "да, но позже",
                                  "Около недели займёт", "Данные пришлю завтра"])
def test_no_write_without_clear_consent_even_if_the_model_says_confirm(text):
    assert terms(text, "confirm", CONSENT)["step"] == "ask_consent"


def test_consent_with_new_numbers_is_a_new_quote():
    got = terms("Да, но давайте 12 мест", "confirm", CONSENT, seats=12)
    assert (got["step"], got["seats"]) == ("quote", 12)


def test_decline_closes_the_offer():
    assert terms("Нет, не надо", "decline", CONSENT)["step"] == "decline"


@pytest.mark.parametrize("seats", [6, 7, 12, 24])
def test_a_number_of_seats_is_never_taken_as_months(seats):
    got = terms(f"Хотим продлить {seats} мест", seats=seats, months=seats)
    assert (got["step"], got["missing"], got["seats"]) == ("ask", "months", seats)


@pytest.mark.parametrize("text,months", [("14 мест на 6 мес.", 6), ("14 мест, 24 месяца", 24), ("14 мест на шесть месяцев", 6),
                                         ("14 мест на два года", 24), ("14 мест на полгода", 6), ("14 мест на квартал", 3),
                                         ("14 мест на месяц", 1), ("14 мест на 2 года", 24), ("14 мест на годик", 12)])
def test_terms_said_in_different_words(text, months):
    got = terms(text, seats=14, months=months)
    assert (got["step"], got["months"]) == ("quote", months)


# ---------- найдено независимой проверкой 25.12.2026, до заморозки ----------
@pytest.mark.parametrize("text", [
    "Давайте обсудим продление на следующей неделе", "Хорошо, посоветуюсь с директором", "Да, если дадите скидку 20 %",
    "Да, оформляйте, если скидка будет 20 процентов", "Да, дорого. Посоветуемся", "Хорошо, пришлите договор на продление",
    "Несогласны", "Да, оформляйте?", "Согласно договору да"])
@pytest.mark.parametrize("intent", ["confirm", "renewal"])
def test_yes_with_a_condition_is_not_consent(text, intent):
    assert terms(text, intent, CONSENT)["step"] == "ask_consent"


@pytest.mark.parametrize("text", [
    "Оформите, пожалуйста", "Верно, оформите", "Беру", "Угу", "Конечно, вопросов нет, оформляйте", "Да, 14 мест на год",
    "Понятно. Да, продление подтверждаю, оформляйте", "Хорошо, новую цену подтверждаю", "да, подтвержаю", "Всё верно, спасибо"])
def test_plain_consent_in_other_words(text):
    assert terms(text, "confirm", CONSENT)["step"] == "confirm"


@pytest.mark.parametrize("text,slots", [
    ("Да, оформляйте на три года", {"months": 36}), ("Да, оформляйте на 3 года", {"months": 12}),
    ("Да, оформляйте на полтора года", {"months": 12}), ("Да, оформляйте на пару лет", {}),
    ("Да, оформляйте, только уберите два места", {"seats": 12}), ("Да, 15 мест", {}), ("Да, на 14 месяцев", {}), ("Да, на полгода", {})])
def test_yes_with_other_terms_never_confirms_the_old_offer(text, slots):
    assert terms(text, "confirm", CONSENT, **slots)["step"] in ("ask", "ask_consent", "quote")


@pytest.mark.parametrize("text,seats,months", [
    ("Продлите на год, нас будет двести человек", 200, 12), ("Продлите на год для трёх сотрудников", 3, 12),
    ("Продлите на год для восьми сотрудников", 8, 12), ("Продлите на год, две лицензии", 2, 12),
    ("Продлите на год, нас 1 200", 1200, 12), ("Продлите 9 мест на пол года", 9, 6), ("25 мест на три года", 25, 36),
    ("двадцать пять мест на полтора года", 25, 18), ("Десять мест, один год", 10, 12), ("4 места на следующий год", 4, 12)])
def test_numbers_people_really_write(text, seats, months):
    got = terms(text, seats=seats, months=months)
    assert (got["step"], got["seats"], got["months"]) == ("quote", seats, months)


def test_the_number_of_months_is_never_taken_as_seats():
    got = terms("Хотим продлить на 12 месяцев", seats=12, months=12)
    assert (got["step"], got["missing"]) == ("ask", "seats")


def test_the_same_question_is_not_asked_forever():
    state = {}
    for _ in range(2):
        got = terms("ммм", "renewal", state)
        assert got["step"] == "ask"
        state = got["state"]
    assert (terms("ммм", "renewal", state)["step"], terms("ммм", "renewal", state)["reason"]) == ("handoff", "not_understood")


# ---------- найдено на dev-диалогах с моделью 26.12.2026 ----------
def test_total_seats_are_the_total():
    got = terms("Продлите 14 мест на год", seats=14, months=12)
    assert (got["step"], got["seats"]) == ("quote", 14)


@pytest.mark.parametrize("text,n", [("Добавим ещё 6 мест и продлим на год. Сколько?", 6), ("Нужно ещё 4 места и продлить на год", 4),
                                    ("Плюс 5 мест к нынешним, продление на год", 5), ("К текущим местам добавьте 10, продлеваем на год", 10)])
def test_added_seats_written_as_the_total_are_still_an_addition(text, n):
    got = terms(text, seats=n, months=12)
    assert (got["step"], got["seats"]) == ("ask", None)


def test_one_more_question_word_is_not_an_addition():
    assert terms("И ещё вопрос: сколько стоят 14 мест на год?", seats=14, months=12)["step"] == "ask"


@pytest.mark.parametrize("text", ["да афармляйте", "да, подтвержаю", "сагласен"])
def test_consent_with_typical_misspelling(text):
    assert terms(text, "confirm", CONSENT)["step"] == "confirm"


@pytest.mark.parametrize("text", ["неоформляйте", "да неафармляйте", "несогласен"])
def test_misspelled_refusal_is_not_consent(text):
    assert terms(text, "confirm", CONSENT)["step"] == "ask_consent"


def understood(text, intent="renewal", state=None, **slots):
    return run("ground.js", {}, {"Вход": {"text": text}, "Проверить ответ модели": {"valid": True, "intent": intent, "slots": EMPTY | slots},
                                 "Прочитать разговор": {"state": state or {}}})


def test_company_name_in_two_alphabets_is_kept():
    slots = EMPTY | {"company": "Орионac12"}
    got = run("lead_fields.js", {}, {"Вход": {"text": "Хотим подключить сервис, компания Орионac12", "intent": "new_lead", "slots": slots, "state": {}}})
    assert got["state"]["company"] == "Орионac12"


@pytest.mark.parametrize("text,seats", [("Штат вырос до 30 человек, хотим продлить подписку на год", 30),
                                        ("Нам нужно продление на 12 месяцев, 1000 сотрудников", 1000)])
def test_the_only_number_of_people_is_found_when_the_model_missed_it(text, seats):
    got = understood(text)["slots"]
    assert (got["seats"], got["months"]) == (seats, 12)


def test_old_number_of_people_is_not_the_new_one():
    assert understood("Было 8 человек, станет больше. Продлите на год")["slots"]["seats"] is None


def test_numbers_the_client_did_not_say_never_reach_a_price_answer():
    got = understood("Сколько стоит «Старт»?", "tariff", seats=14, months=12, plan="start")["slots"]
    assert (got["seats"], got["months"], got["plan"]) == (None, None, "start")


@pytest.mark.parametrize("text", ["Мы подумаем и вернёмся", "Дорого. Надо посоветоваться", "Согласую с директором"])
def test_doubt_is_not_a_call_for_a_person(text):
    assert understood(text, "human", CONSENT)["intent"] == "other"
    assert understood(text, "human")["intent"] == "human"  # вне оформления передать человеку безопаснее


@pytest.mark.parametrize("text", ["Позовите менеджера", "Хочу поговорить с живым человеком", "Соедините с сотрудником"])
def test_a_call_for_a_person_is_kept(text):
    assert understood(text, "human", CONSENT)["intent"] == "human"


# ---------- вторая независимая проверка 26.12.2026, до заморозки ----------
def test_yes_after_a_total_for_other_terms_shows_the_offer_again():
    """Клиент увидел итог «Старта» и сказал «оформляйте»: записывать «Команду» молча нельзя."""
    got = terms("Хорошо, оформляйте", "confirm", CONSENT | {"plan_code": "team", "compared": True})
    assert (got["step"], got["seats"], got["months"], got["plan_code"]) == ("quote", 14, 12, "team")


@pytest.mark.parametrize("text", ["Да, нас 12", "Да, мест 12", "Да, оформляйте на 2027 год",
                                  "Хорошо, спасибо, понятно", "Это сумма за год, да", "Да, оформляйте, оплатим в этом месяце"])
def test_a_yes_that_can_mean_something_else_is_asked_again(text):
    assert terms(text, "confirm", CONSENT)["step"] == "ask_consent"


@pytest.mark.parametrize("text", ["Ну что же, оформляйте", "Да, всё без изменений, оформляйте", "Ok, оформляйте", "Давай",
                                  "Да, тариф подходит, оформляйте", "Да, можно оформлять", "Да, оформляйте 14 лицензий"])
def test_more_ways_to_say_a_plain_yes(text):
    assert terms(text, "confirm", CONSENT)["step"] == "confirm"


def test_complaint_about_the_price_does_not_change_the_offer():
    assert terms("Что же так дорого", "other", CONSENT)["step"] == "ask_consent"


def test_counter_offer_is_a_new_quote_not_a_refusal():
    got = terms("Нет, давайте 12 мест", "decline", CONSENT, seats=12)
    assert (got["step"], got["seats"]) == ("quote", 12)
    assert terms("Нет, 20 мест нам не нужно, передумали", "decline", CONSENT, seats=20)["step"] == "decline"


@pytest.mark.parametrize("text", ["Продлите 14 мест с 1 февраля 2027 года", "Мы с вами уже 2 года, хотим продлить 14 мест",
                                  "Подписка заканчивается в этом месяце, продлите 14 мест", "Продлите 14 мест на 2027 год"])
def test_a_date_or_a_story_is_not_a_term(text):
    got = understood(text, seats=14)["slots"]
    assert (got["seats"], got["months"]) == (14, None)


@pytest.mark.parametrize("text,said,seats", [
    ("+6 мест и продлить на год", 6, None),
    ("Нужно на 5 мест больше, на год", 5, None), ("Увеличьте до 14 мест, на год", 14, 14),
    ("У нас ушли люди, оставьте 7 мест, на год", 7, 7)])
def test_total_or_addition_is_read_next_to_the_number(text, said, seats):
    got = terms(text, seats=said, months=12)
    assert (got["step"], got["seats"]) == ("quote" if seats else "ask", seats)


# «Ещё» может относиться к сроку, а не к людям. Первая фраза — часть реплики отложенного теста, там бот записал 21 место.
@pytest.mark.parametrize("text,said,months,seats", [
    ("Берём ещё год, сотрудников 13", 13, 12, 13),
    ("Продлите ещё год на 13 сотрудников", 13, 12, 13), ("Ещё 2 года, сотрудников 13", 13, 24, 13),
    ("Продлите ещё на год, нас теперь 13", 13, 12, 13), ("Продлите на год, сотрудников 13", 13, 12, 13),
    ("Дополнительный год, мест 13", 13, 12, 13), ("Добавьте год, сотрудников 13", 13, 12, 13),
    ("Ещё 5 сотрудников, продлите на год", 5, 12, None), ("Продлите ещё год, плюс 5 мест", 5, 12, None),
    ("Ещё на год, и ещё 5 мест", 5, 12, None), ("Добавим на год 5 мест", 5, 12, None)])
def test_one_more_year_is_not_more_seats(text, said, months, seats):
    got = terms(text, seats=said, months=months)
    assert (got["step"], got["seats"], got["months"]) == ("quote" if seats else "ask", seats, months)


UNCLEAR = ["Продлите ещё на год и 5 сотрудников", "Берём ещё год, 5 мест", "Добавим ещё на год 5 мест"]


@pytest.mark.parametrize("text", UNCLEAR)
@pytest.mark.parametrize("state", [{}, {"awaiting": "renewal_consent", "seats": 14, "months": 6}])
def test_total_or_addition_unclear_is_asked_not_guessed(text, state):
    got = terms(text, seats=5, months=12, state=state)
    assert (got["step"], got["missing"], got["state"]["awaiting"]) == ("ask", "seats", "renewal_terms")
    assert (got["state"]["seats"], got["state"]["months"]) == (None, 12)  # старое предложение подтвердить уже нельзя
    answer = run("renewal_talk.js", {}, {"Условия продления": got})["answer"]
    assert "Сколько мест должно быть всего на новый срок?" in answer
    for reply, seats in [("Всего 13", 13), ("5", 5)]:
        again = terms(reply, "other", got["state"], seats=seats)
        assert (again["step"], again["seats"], again["months"]) == ("quote", seats, 12)


# Было 8 мест. Без вопроса проходит только простой итог; прибавка, даже простая, и всё остальное — вопрос.
MORE = ["5 мест добавьте", "Добавьте, пожалуйста, к нашей подписке 5 мест", "Нужно на 5 человек больше", "Ещё год, сотрудников 5 добавьте",
        "Увеличьте число мест на 5", "Добавить нужно 5 лицензий", "Нужно 5 мест дополнительно", "Плюс 5 мест"]
TOTAL = ["Нас теперь 5", "Оставьте 5 мест", "Сократились до 5", "Продлите 5 мест", "Нам хватит 5 мест", "Нас стало 5", "Для 5 человек"]
ASK = ["Наняли 5 человек", "К нам пришли 5 сотрудников", "Подключите 5 пользователей", "Нужно завести 5 учётных записей", "Команда выросла, 5 мест", "Мы выросли, нужно 5 мест",
       "Нужно 5 мест к нынешним", "Добавились люди, продлите 5 мест", "За лето команда выросла на 5 человек", "У нас появилось 5 сотрудников", "5 мест уберите", "Ушли 5 человек"]
LESS = ["Нас стало меньше на 5 человек", "Откажемся от 5 мест", "Нам не нужны 5 мест", "Уберите 5 мест", "Минус 5", "5 мест уберите",
        "Сокращаем 5 мест", "5 мест лишние", "Теперь 5 мест простаивают", "Нам теперь не нужны 5 мест", "Уволились 5 человек"]
NOT_SEATS = ["Открыли 5 филиалов", "До 5 января нужен счёт", "Всего 5 вопросов", "По договору 5", "Нас 5 отделов", "Добавьте 5 отчётов"]


@pytest.mark.parametrize("text,want", [(t, 5) for t in TOTAL] + [(t, None) for t in MORE + ASK + LESS + NOT_SEATS])
def test_increase_total_or_question(text, want):
    got = terms(f"{text}, продлите на год", seats=5, months=12)
    assert (got["step"], got["seats"]) == ("quote" if want else "ask", want)


@pytest.mark.parametrize("text", LESS)
@pytest.mark.parametrize("state", [{}, {"awaiting": "renewal_consent", "seats": 14, "months": 6}])
def test_every_decrease_gets_the_same_question(text, state):
    got = terms(f"{text}, продлите на год", seats=5, months=12, state=state)
    answer = run("renewal_talk.js", {}, {"Условия продления": got})["answer"]
    assert answer == "Сейчас у вас 8 мест. Сколько мест должно быть всего на новый срок?"
    assert terms("Всего 3", "other", got["state"], seats=3)["seats"] == 3


# Независимая проверка правила, 26.12.2026: каждая фраза давала неверное число. Число — то, что назвала модель.
REVIEW = [("Нужно -2 места", 2), ("−2 места", 2), ("Нас 10-12 человек", 10), ("Всего на 12.01 оплатите", 12),
          ("Теперь нужно 5 дополнительных мест", 5), ("Нас стало на 10 человек больше", 10), ("Нам теперь нужно 5 мест ещё", 5),
          ("К нам пришли новые сотрудники, 5 человек", 5), ("Нужно 5 лицензий для новых сотрудников", 5), ("Закрываем отдел, 3 человека", 3),
          ("Подскажите ещё цену на 12 мест", 12), ("Можно ещё расчёт на 12 мест", 12), ("Нужно 10 мест и ещё 5", 10),
          ("Нужно 10 мест и ещё 5", 5), ("Нас полтора десятка человек", 10), ("Нас полтора десятка человек", 15)]
# Слово роста рядом с итогом, прошедшее время («добавили» — уже сделано?), «продлите ещё 3», незнакомое слово: тоже вопрос.
REVIEW += [("Добавились люди, теперь нас 14", 14), ("Добавилось 6 человек, всего будет 14 мест", 14), ("Команда выросла, нужно 14 мест", 14),
           ("Взяли 6 новых сотрудников", 6), ("Нас стало больше на 5 человек", 5), ("Выросли на 5 человек", 5), ("Уже добавили 3 места", 3),
           ("Подписка выросла на 3 места", 3), ("Сделайте ещё 12 мест", 12), ("12+3 места", 12), ("Срок 12, мест 9", 9), ("За 3 человека уже оформили", 3),
           ("У нас осталось 3 места", 3), ("Нужно продлить 3 новых места", 3),
           ("Не прерывайте нам доступ: берём ещё год, сотрудников 13", 13)]


@pytest.mark.parametrize("text,said", REVIEW)
def test_what_is_not_a_plain_count_is_asked(text, said):
    assert terms(f"{text}, продлите на год", seats=said, months=12)["step"] == "ask"


@pytest.mark.parametrize("text,said", [("Добавьте ещё 2 места", 2), ("Да, и плюс 2 места", 2), ("Нужно ещё 2 места", 2), ("Можно ещё расчёт на 20 мест?", 20)])
def test_addition_to_an_open_offer_is_asked(text, said):
    got = terms(text, seats=said, state={"awaiting": "renewal_consent", "seats": 14, "months": 12})
    assert (got["step"], got["state"]["seats"]) == ("ask", None)


OFFER = {"awaiting": "renewal_consent", "seats": 14, "months": 12}


def test_addition_after_a_question_over_an_offer_is_still_asked():
    """Вопрос стирает число из предложения, но не то, что предложение было: от числа в CRM молча не считаем."""
    asked = terms("Добавьте ещё 2 места", seats=2, state=OFFER)
    again = terms("Ещё 2 места", seats=2, state=asked["state"])
    assert (again["step"], again["seats"]) == ("ask", None)
    for reply in ["16", "Всего 16"]:
        for state in (asked["state"], again["state"]):
            got = terms(reply, "other", state, seats=16)
            assert (got["step"], got["seats"], got["months"]) == ("quote", 16, 12)
    last = terms("Ещё 2 места", seats=2, state=again["state"])
    assert (last["step"], last["reason"]) == ("handoff", "not_understood")


def test_addition_after_a_question_over_a_named_number_is_still_asked():
    """Клиент назвал 14, расчёта ещё не было: после вопроса прибавку тоже не считаем молча от числа в CRM."""
    named = terms("Нас станет 14, сколько продление?", seats=14)
    asked = terms("Добавьте ещё 2 места", seats=2, state=named["state"])
    assert (asked["step"], asked["missing"], asked["state"]["seats"]) == ("ask", "seats", None)
    state = asked["state"]
    for _ in range(2):
        got = terms("Ещё 2 места, на год", seats=2, months=12, state=state)
        assert (got["step"], got["missing"], got["seats"]) == ("ask", "seats", None)
        state = got["state"]
    assert terms("Ещё 2 места, на год", seats=2, months=12, state=state)["step"] == "handoff"
    for reply in ["16", "Всего будет 16"]:
        got = terms(reply, "other", state, seats=16)
        assert (got["step"], got["seats"], got["months"]) == ("quote", 16, 12)
        assert terms(f"{reply}, на год", "other", asked["state"], seats=16, months=12)["seats"] == 16
    got = terms("На год", "other", named["state"], months=12)
    assert (got["step"], got["seats"]) == ("quote", 14)


@pytest.mark.parametrize("text,state", [("Добавьте ещё 2 места, на год", {}),
                                        ("Добавьте ещё 2 места", {"awaiting": "renewal_terms", "seats": None, "months": 12, "tries": 1})])
def test_addition_without_an_offer_is_asked(text, state):
    got = terms(text, seats=2, months=12, state=state)
    assert (got["step"], got["seats"]) == ("ask", None)


ASKED = {"awaiting": "renewal_terms", "seats": None, "months": 12, "tries": 1}


@pytest.mark.parametrize("state", [{}, ASKED, OFFER], ids=["first", "after-a-question", "over-an-offer"])
@pytest.mark.parametrize("intent", ["renewal", "decline"])
@pytest.mark.parametrize("text", ["Ещё 2 места", "Добавьте 2 места", "2 места добавьте", "Нужно на 2 места больше", "Плюс 2 места"])
def test_an_addition_is_never_counted(text, intent, state):
    """Итог называет клиент. «Нет, добавьте 2 места» модель может прочесть как отказ, но это не отказ."""
    got = terms(f"{text}, на год", intent, seats=2, months=12, state=state)
    assert (got["step"], got.get("missing"), got["state"]["seats"]) == ("ask", "seats", None)
    assert "всего на новый срок?" in run("renewal_talk.js", {}, {"Условия продления": got})["answer"]
    total = terms("Всего будет 16", "other", got["state"], seats=16)
    assert (total["step"], total["seats"], total["months"]) == ("quote", 16, 12)


@pytest.mark.parametrize("first,said,text,more", [("Команда выросла, нужно 14 мест, продлите на год", 14, "Ещё 2 места", 2),
                                                  ("Нужно 10 мест и ещё 5, продлите на год", 10, "Ещё 5 мест", 5)])
def test_addition_after_an_unclear_number_goes_to_a_question_then_to_a_person(first, said, text, more):
    asked = terms(first, seats=said, months=12)
    again = terms(text, seats=more, state=asked["state"])
    assert (again["step"], again["missing"], again["seats"]) == ("ask", "seats", None)
    last = terms(text, seats=more, state=again["state"])
    assert (last["step"], last["reason"]) == ("handoff", "not_understood")


@pytest.mark.parametrize("text", ["Должно быть 12", "Всего должно быть 12 мест", "Должно быть 12 мест", "12 мест должно быть всего",
                                  "Нас должно быть 12", "Ну 12", "Ну, 12 мест", "Ну всего 12"])
@pytest.mark.parametrize("state", [{}, ASKED, OFFER], ids=["first", "after-a-question", "over-an-offer"])
def test_the_words_of_our_own_question_are_an_answer(text, state):
    got = terms(f"{text}, на год", seats=12, months=12, state=state)
    assert (got["step"], got["seats"], got["months"]) == ("quote", 12, 12)


@pytest.mark.parametrize("text,said", [("Должно быть на 2 места больше", 2), ("Должно быть ещё 2 места", 2), ("Новых должно быть 2", 2), ("Ну ещё 2", 2),
                                       ("Ну добавьте 2 места", 2), ("Не должно быть 12", 12), ("Может быть 12", 12), ("Должно быть на 2 меньше", 2),
                                       ("Должно быть 10 или 12", 12), ("Должны 12 тысяч", 12)])
def test_the_words_of_our_question_do_not_hide_an_unclear_number(text, said):
    assert terms(text, "other", seats=said, state=ASKED)["step"] == "ask"


def test_a_stated_total_needs_no_question():
    for text in ["Мы решили продлить 14 мест на год", "Подготовьте счёт на 14 мест, на год", "Расширились до 14, на год",
                 "прдлите на год, 14 мест плз", "нас былo 8 стaнет 14 скока будет прадление на год", "продленее на год 14 мест цена??"]:
        assert terms(text, seats=14, months=12)["seats"] == 14


@pytest.mark.parametrize("text,said", [("Уволились 3 человека, продлите подписку на год", 3), ("Нужно на 2 места меньше, на год", 2)])
def test_a_cut_is_asked_about(text, said):
    got = terms(text, seats=said, months=12)
    assert (got["step"], got["missing"]) == ("ask", "seats")


def test_same_seats_words_inside_other_words():
    assert terms("Продлите на год. Так же нужен договор", months=12)["step"] == "ask"


@pytest.mark.parametrize("text,plan", [("Наш бизнес вырос, нужно 14 мест на год", "team"), ("Наша команда выросла, нужно 14 мест на год", "team"),
                                       ("14 мест на год, тариф Бизнес", "business"), ("Перейдём на бизнес, 14 мест на год", "business"),
                                       ("Хотим «Бизнес» на 14 мест на год", "business")])
def test_plan_is_a_plan_name_not_an_ordinary_word(text, plan):
    assert terms(text, seats=14, months=12, plan="business")["plan_code"] == plan


def test_confirm_with_nothing_to_confirm_but_with_terms_is_a_renewal():
    """После передачи человеку модель читает «Продлите 14 мест на год» как согласие, а соглашаться не с чем."""
    got = run("choose_route.js", {"valid": True, "error_code": None, "intent": "confirm", "slots": EMPTY | {"seats": 14, "months": 12}},
              {"Прочитать разговор": {"state": {}, "opted_out": False}})
    assert got["route"] == "renewal"
    assert route("confirm")["route"] == "clarify"
