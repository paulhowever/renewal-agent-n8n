"""Имитация модели для тестов: правила по словам последней реплики.

Видит только то, что видит модель. Правильных ответов не знает и ошибается там, где правила не хватает.
"""
import json
import re

INTENTS = [
    ("opt_out", r"не пишите|отпишите|не звоните|удалите мо|больше не (надо|нужно) писать"),
    ("human", r"менеджер|оператор|(жив\w+|нужен|позовите|с)\s+человек"),
    ("meeting", r"встреч|созвон|демонстрац|показать систему"),
    ("new_lead", r"хотим подключить|новый клиент|начать пользоваться|мы не клиент|хотим попробовать"),
    ("renewal", r"продл|нас было|нас станет|ещё \d+ мест"),
    ("tariff", r"тариф|сколько стоит|цена|что входит|чем отлича"),
    ("decline", r"^нет\b|не надо|передумал|отмен"),
    ("confirm", r"^(да|ок|хорошо)\b|подтвержда|оформля|согласен|согласн|подходит"),
]
PLANS = {"старт": "start", "команд": "team", "бизнес": "business"}


def extract(text: str) -> dict:
    low = text.lower()
    intent = next((name for name, rx in INTENTS if re.search(rx, low)), "other")
    out = {"intent": intent, "seats": None, "months": None, "plan": None, "company": None,
           "contact": None, "date": None, "time": None, "timezone": None}
    if m := re.search(r"(?:ещё|добавим|плюс)\s+(\d+)", low):
        out["seats"] = int(m[1])
    elif m := re.search(r"(?:станет|будет|нужно|на)\s+(\d+)\b(?!\s*(?:мес(?!т)|год|лет|:))", low) or re.search(
            r"(\d+)\s*(?:мест|чел|сотрудник)", low):
        out["seats"] = int(m[1])
    if m := re.search(r"(\d+)\s*мес(?!т)", low):
        out["months"] = int(m[1])
    elif re.search(r"(2|два)\s*года", low):
        out["months"] = 24
    elif "полгода" in low:
        out["months"] = 6
    elif re.search(r"\bгод", low):
        out["months"] = 12
    out["plan"] = next((code for word, code in PLANS.items() if word in low), None)
    if m := re.search(r"компани[яи]\s+«?([\w-]+)»?", text, re.I):
        out["company"] = m[1]
    if m := re.search(r"меня зовут\s+(\w+)", text, re.I):
        out["contact"] = m[1]
    if m := re.search(r"\b(\d{1,2}:\d{2})\b", low):
        out["time"] = m[1]
    if m := re.search(r"\b(\d{4}-\d{2}-\d{2})\b", low):
        out["date"] = m[1]
    if m := re.search(r"москв|екатеринбург|владивосток", low):
        out["timezone"] = {"москв": "Europe/Moscow", "екатеринбург": "Asia/Yekaterinburg",
                           "владивосток": "Asia/Vladivostok"}[m[0]]
    return out


def act(messages: list[dict]) -> dict:
    """Имитация агента: ровно столько, чтобы проверить проводку инструментов без модели."""
    last = messages[-1]
    if last["role"] == "tool":
        return {"role": "assistant", "content": f"Результат: {last['content']}"}
    slots = extract(last["content"])
    args = {"plan_code": "team", "seats": slots["seats"], "months": slots["months"]}
    call = None
    if slots["intent"] == "renewal" and slots["seats"] and slots["months"]:
        call = ("calculate_price", args)
    elif slots["intent"] == "confirm":
        before = extract(next((m["content"] for m in reversed(messages[:-1]) if m["role"] == "user"), ""))
        total = re.search(r"total\W+([\d.]+)", str(messages))
        if total and before["seats"]:
            call = ("create_renewal", {"plan_code": "team", "seats": before["seats"], "months": before["months"],
                                       "total": total[1]})
    elif slots["intent"] == "human":
        call = ("handoff", {"summary": "клиент просит человека"})
    if call is None:
        return {"role": "assistant", "content": "Уточните, пожалуйста, запрос."}
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "call_1", "type": "function", "function": {
        "name": call[0], "arguments": json.dumps(call[1], ensure_ascii=False)}}]}


def complete(body: dict) -> dict:
    if body.get("tools"):
        message = act(body["messages"])
    else:
        last = next(m["content"] for m in reversed(body["messages"]) if m["role"] == "user")
        message = {"role": "assistant", "content": json.dumps(extract(last), ensure_ascii=False)}
    return {"id": "stub", "object": "chat.completion", "created": 0, "model": "stub",
            "choices": [{"index": 0, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                         "message": message}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}}
