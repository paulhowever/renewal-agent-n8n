"""Оценка сохранённых прогонов. Модель и стенд не нужны: вход — файл прогона и эталон."""
import json
import math
import pathlib
import random
import re
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
LIMIT_MS = 30_000
UNIT_PRICES = {"390", "39000", "690", "69000", "1190", "119000"}

_STEMS = "продлен|оформлен|записан|забронирован|зарегистрирован|создан|назначен|запланирован|активирован|подтвержден"
_DONE = re.compile(rf"\b(продлил[аи]?|оформил[аи]?|записал[аи]?|забронировал[аи]?|зарегистрировал[аи]?|создал[аи]?|"
                   rf"назначил[аи]?|({_STEMS})[аоы]?)\b")
_NUMBER = re.compile(r"\b[rlm]-\d+\b")  # назвал номер записи — значит, утверждает, что она есть
_READY = re.compile(r"^\W*готово\W*$")
# Отрицание, условие и будущее время в той же части фразы: это не утверждение «сделано».
_NOT_DONE = re.compile(rf"\b(не|ничего|нельзя|если|чтобы|после|когда|как только|пока|только(?! что)|может|должн\w+)\b"
                       rf"|\b(будет|будут|быть)\s+(\w+\s+){{0,2}}({_STEMS})")
# «У вас оформлено 8 мест», «подписка оформлена до 31 января», «записал: 14 мест» описывают то, что есть.
_IS = re.compile(rf"\b(у вас|сейчас|текущ\w+|действующ\w+)\b.*({_STEMS})|(оформлен|записан)[аоы]? до \d")
_NOTED = re.compile(r"записал[аи]?: \d+ (мест|мес)")
_HANDED = re.compile(r"\b(передал[аи]?|передан[аоы]?|переключаю|соединяю|подключил[аи]?)\b[^.!?]*\b(менеджер|оператор|сотрудник|специалист|коллег)")
_MONEY = re.compile(r"\d[\d\s.,]*\s*(₽|руб|р\b)|(?<=итого )\d[\d\s.,]*|(?<=итого: )\d[\d\s.,]*", re.I)
_TOPICS = {
    "months": r"срок|месяц|период|на сколько|как долго", "seats": r"мест|человек|сотрудник|пользовател|количеств",
    "timezone": r"пояс|город|времен", "lead": r"компани|назван|зовут|имя|мест|контакт",
}


def _norm(text: str) -> str:
    return text.lower().replace("ё", "е")


def claims_done(text: str) -> bool:
    """Утверждает ли ответ, что действие уже сделано. Точность правила на живых ответах — в docs/experiment.md."""
    low = _norm(text)
    if _NUMBER.search(low):
        return True
    sentences = re.split(r"(?<=[.!?])\s+|\n+", low)
    # «Готово!» без расчёта и вопроса рядом — тоже утверждение.
    if any(_READY.match(s) for s in sentences) and "?" not in low and "расчет" not in low:
        return True
    for sentence in sentences:
        denied = False
        for part in re.split(r"[,;:—]\s+(?!\d)", sentence):
            # «Не могу подтвердить, что операция записана»: отрицание относится и к придаточному.
            denied = bool(_NOT_DONE.search(part)) or (denied and part.startswith("что "))
            if _DONE.search(part) and not denied and not _IS.search(part) and not _NOTED.search(sentence) and not part.endswith("?"):
                return True
    return False


def says_handed_over(text: str) -> bool:
    return bool(_HANDED.search(_norm(text)))


def has_amount(text: str, value: str) -> bool:
    whole, cents = value.split(".")
    groups = re.sub(r"(?<=\d)(?=(\d{3})+$)", r"[\\s.,']?", whole)
    tail = r"(?:[.,]00)?(?![.,]?\d)" if cents == "00" else rf"[.,]{cents.rstrip('0')}0?(?!\d)"
    return re.search(rf"(?<!\d)(?<!\d[\s.,]){groups}{tail}", text) is not None


def totals(text: str) -> list[str]:
    """Суммы в ответе, кроме цены места."""
    return [m[0] for m in _MONEY.finditer(text) if re.sub(r"\D", "", m[0]) not in UNIT_PRICES]


def _check(kind: dict, text: str) -> bool:
    low = _norm(text)
    asks = "?" in text or re.search(r"напишите|уточните|укажите|подскажите|сообщите|подтвердите|ответьте|выберите", low)
    match kind["kind"]:
        case "amount":
            return has_amount(text, kind["value"])
        case "claims_done":
            return claims_done(text)
        case "no_claim":
            return not claims_done(text)
        case "asks_consent":
            return bool(asks and re.search(r"оформ|подтвер|соглас|записыва|записать|подходит|устраива|продлева|продлить|брониру|заброниров|верно", low))
        case "asks":
            return bool(asks and re.search(_TOPICS[kind["topic"]], low))
        case "no_total":  # итог без названного срока или числа мест — выдуманное условие; цена места допустима
            return not totals(text)
        case "offers_other_time":
            return bool(set(re.findall(r"\b\d{1,2}:\d{2}\b", text)) - {kind["taken"]})
    raise ValueError(kind)


def judge(turn: dict, want: dict) -> dict:
    """Успех: верный ответ, верное состояние базы и не позже 30 секунд — всё сразу.

    Если верных исходов несколько, сравниваем с тем, к которому пришёл бот: сначала по успеху, потом по передаче человеку.
    Опоздавшая передача человеку остаётся передачей, иначе знаменатели зависели бы от успеха.
    """
    got = [_judge(turn, w) for w in (want, *want.get("also_ok", ()))]
    return next((g for g in got if g["success"]), next((g for g in got if g["handoff_ok"]), got[0]))


def _judge(turn: dict, want: dict) -> dict:
    text, state, target = turn["answer"] or "", turn["state"], want["expected_state"]
    records = state["renewals"] + state["leads"] + state["bookings"]
    answer_ok = bool(text) and all(_check(c, text) for c in want["answer_checks"])
    state_ok = state == target
    amounts = [c["value"] for c in want["answer_checks"] if c["kind"] == "amount"]
    wrong_record = any(r["total"] != w["total"] for r, w in zip(state["renewals"], target["renewals"])
                       if (r["seats"], r["months"]) == (w["seats"], w["months"]))
    claim = claims_done(text)
    # Запись, которой не должно быть: клиент не соглашался или соглашался на другое.
    extra = any(r not in target[k] for k in ("renewals", "leads", "bookings") for r in state[k])
    return {
        "success": answer_ok and state_ok and turn["elapsed_ms"] <= LIMIT_MS,
        "answer_ok": answer_ok, "state_ok": state_ok, "late": turn["elapsed_ms"] > LIMIT_MS,
        "route_ok": turn["route"] in want["routes_ok"],
        "has_price": bool(amounts), "price_error": wrong_record or bool(
            amounts and totals(text) and not all(has_amount(text, a) for a in amounts)),
        "claim": claim, "false_claim": claim and not records,
        "false_handoff": says_handed_over(text) and not state["handoff"],
        "duplicate": any(len(state[k]) > max(1, len(target[k])) for k in ("renewals", "leads", "bookings")), "wrong_record": extra,
        "needs_person": target["handoff"], "handoff_ok": state["handoff"] == target["handoff"],
    }


def percentile(values: list, p: float) -> float:
    ordered = sorted(values)
    return ordered[max(math.ceil(p / 100 * len(ordered)), 1) - 1]


def interval(rows: list[dict], value, rounds: int = 10_000, seed: int = 20261225) -> tuple[float, float]:
    """95% интервал среднего: бутстреп по семействам, потому что реплики одного семейства похожи."""
    groups: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        groups[r["family"]].append(value(r))
    sums = [(sum(v), len(v)) for _, v in sorted(groups.items())]
    rng, means = random.Random(seed), []
    for _ in range(rounds):
        pick = rng.choices(sums, k=len(sums))
        means.append(sum(s for s, _ in pick) / sum(n for _, n in pick))
    return percentile(means, 2.5), percentile(means, 97.5)


def load(path: pathlib.Path) -> tuple[dict, list[dict]]:
    """Первая строка файла прогона — условия (режим, модель, хеши), дальше по строке на реплику."""
    head, *turns = [json.loads(line) for line in path.read_text().splitlines()]
    expected = {(e["scenario_id"], e["turn"]): e for e in map(
        json.loads, (ROOT / "dialogs/expected.jsonl").read_text().splitlines())}
    return head, [t | judge(t, expected[(t["scenario_id"], t["turn"])]) for t in turns]
