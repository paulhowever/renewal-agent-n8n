"""Собирает workflows/*.json: граф описан здесь, SQL и JavaScript лежат рядом обычными файлами.

Запуск: python workflows/src/build.py. Ключей и паролей здесь нет: узлы ссылаются на подключение по id.
"""
import json
import pathlib
import re
import uuid

SRC = pathlib.Path(__file__).resolve().parent
OUT = SRC.parent
DB = {"postgres": {"id": "agent-db", "name": "Agent PostgreSQL"}}
CRM, CALENDAR, GATEWAY = "http://crm:8000", "http://calendar:8000", "http://gateway:8000"


def js(name: str) -> str:
    text = (SRC / "js" / name).read_text()
    return re.sub(r"^//#include (\S+)\n", lambda m: (SRC / "js" / m[1]).read_text(), text, flags=re.M)


class Flow:
    def __init__(self, wid: str, name: str, error_workflow: bool = True):
        self.wid, self.name, self.error_workflow = wid, name, error_workflow
        self.nodes: list[dict] = []
        self.links: dict[str, dict] = {}

    def add(self, name: str, kind: str, version: float, x: int, y: int, params: dict, **extra) -> str:
        self.nodes.append({
            "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.wid}/{name}")), "name": name,
            "type": kind if kind.startswith("@") else f"n8n-nodes-base.{kind}", "typeVersion": version,
            "position": [x * 220, y * 180], "parameters": params, **extra})
        return name

    def link(self, src: str, dst: str, out: int = 0, kind: str = "main") -> None:
        slots = self.links.setdefault(src, {}).setdefault(kind, [])
        while len(slots) <= out:
            slots.append([])
        slots[out].append({"node": dst, "type": kind, "index": 0})

    def chain(self, *names: str) -> None:
        for a, b in zip(names, names[1:]):
            self.link(a, b)

    # узлы, которые нужны часто
    def entry(self, fields: dict[str, str]) -> str:
        return self.add("Вход", "executeWorkflowTrigger", 1.1, 0, 0, {"workflowInputs": {
            "values": [{"name": k, "type": t} for k, t in fields.items()]}})

    def sql(self, name: str, x: int, y: int, file: str, args: str, **extra) -> str:
        return self.add(name, "postgres", 2.6, x, y, {
            "operation": "executeQuery", "query": (SRC / "sql" / file).read_text().strip(),
            "options": {"queryReplacement": f"={{{{ [{args}] }}}}"}}, credentials=DB, **extra)

    def code(self, name: str, x: int, y: int, file: str) -> str:
        return self.add(name, "code", 2, x, y, {"jsCode": js(file).strip()})

    def http(self, name: str, x: int, y: int, method: str, url: str, request_id: str, body: str | None = None,
             headers: dict | None = None, timeout: int = 3000) -> str:
        head = {"X-Request-Id": request_id, **(headers or {})}
        p = {"method": method, "url": url, "sendHeaders": True,
             "headerParameters": {"parameters": [{"name": k, "value": v} for k, v in head.items()]},
             "options": {"timeout": timeout,
                         "response": {"response": {"fullResponse": True, "neverError": True,
                                                   "responseFormat": "json"}}}}
        if body:
            p |= {"sendBody": True, "specifyBody": "json", "jsonBody": body}
        # Обрыв связи не роняет сценарий: дальше идёт элемент без statusCode, и его разбирает следующий узел.
        return self.add(name, "httpRequest", 4.2, x, y, p, onError="continueRegularOutput")

    def when(self, name: str, x: int, y: int, expr: str) -> str:
        return self.add(name, "if", 2.2, x, y, {"conditions": {
            "options": {"caseSensitive": True, "typeValidation": "strict", "version": 2}, "combinator": "and",
            "conditions": [{"id": "1", "leftValue": f"={{{{ {expr} }}}}", "rightValue": "",
                            "operator": {"type": "boolean", "operation": "true", "singleValue": True}}]},
            "options": {}})

    def switch(self, name: str, x: int, y: int, expr: str, values: list[str]) -> str:
        rules = [{"outputKey": v, "renameOutput": True, "conditions": {
            "options": {"caseSensitive": True, "typeValidation": "strict", "version": 2}, "combinator": "and",
            "conditions": [{"id": v, "leftValue": f"={{{{ {expr} }}}}", "rightValue": v,
                            "operator": {"type": "string", "operation": "equals"}}]}} for v in values]
        return self.add(name, "switch", 3.2, x, y, {"rules": {"values": rules}, "options": {}})

    def call(self, name: str, x: int, y: int, wid: str, values: dict[str, str]) -> str:
        return self.add(name, "executeWorkflow", 1.2, x, y, {
            "workflowId": {"__rl": True, "mode": "id", "value": wid},
            "workflowInputs": {"mappingMode": "defineBelow", "value": {k: f"={{{{ {v} }}}}" for k, v in values.items()},
                               "matchingColumns": [], "schema": [], "attemptToConvertTypes": False,
                               "convertFieldsToString": False},
            "options": {"waitForSubWorkflow": True}})

    def pause(self, name: str, x: int, y: int, seconds: int) -> str:
        return self.add(name, "wait", 1.1, x, y, {"amount": seconds, "unit": "seconds"},
                        webhookId=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{self.wid}/{name}/hook")))

    def save(self) -> str:
        settings = {"executionOrder": "v1", "timezone": "Europe/Moscow"}
        if self.error_workflow:
            settings["errorWorkflow"] = "errors"
        doc = {"id": self.wid, "name": self.name, "active": False, "settings": settings,
               "nodes": self.nodes, "connections": self.links}
        (OUT / f"{self.wid}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")
        return self.wid


# Заголовок принимает только ASCII, поэтому название кодируется.
LEAD_KEY = "encodeURIComponent(String({}).trim().toLowerCase())"

TURN = {"request_id": "string", "conversation_id": "string", "contact_id": "string", "text": "string",
        "intent": "string", "slots": "object", "state": "object"}


def understand() -> str:
    f = Flow("understand", "02 Понять сообщение")
    f.entry({"request_id": "string", "conversation_id": "string", "text": "string"})
    f.sql("Прочитать разговор", 1, 0, "context.sql", "$json.conversation_id, $json.request_id")
    f.code("Собрать запрос", 2, 0, "build_request.js")
    f.http("Спросить модель", 3, 0, "POST", f"={GATEWAY}/r/{{{{ $('Вход').first().json.conversation_id }}}}/"
           "{{ $('Вход').first().json.request_id }}/v1/chat/completions",
           "={{ $('Вход').first().json.request_id }}", "={{ JSON.stringify($('Собрать запрос').first().json) }}",
           timeout=13000)
    f.code("Проверить ответ модели", 4, 0, "check_reply.js")
    # Чтение модели ничего не меняет, поэтому один повтор безопасен при любой ошибке.
    f.when("Нужен повтор?", 5, 0, "!$json.valid && $runIndex === 0")
    f.pause("Подождать секунду", 5, 1, 1)
    f.sql("Отметить этап модели", 6, 0, "mark_model.sql",
          "$('Вход').first().json.request_id, $json.valid, $json.error_code, $json.model, "
          "$('Прочитать разговор').first().json.prompt_version")
    f.code("Сверить с текстом", 7, 0, "ground.js")
    f.chain("Вход", "Прочитать разговор", "Собрать запрос", "Спросить модель", "Проверить ответ модели",
            "Нужен повтор?")
    f.link("Нужен повтор?", "Подождать секунду", 0)
    f.link("Подождать секунду", "Спросить модель")
    f.link("Нужен повтор?", "Отметить этап модели", 1)
    f.link("Отметить этап модели", "Сверить с текстом")
    return f.save()


def crm_write() -> str:
    f = Flow("write-once", "20 Запись без повторов")
    f.entry({"request_id": "string", "operation_id": "string", "kind": "string", "url": "string",
             "payload": "object"})
    rid, op = "$('Вход').first().json.request_id", "$('Вход').first().json.operation_id"
    f.sql("Открыть операцию", 1, 0, "open_operation.sql",
          "$json.operation_id, $json.kind, $json.request_id, JSON.stringify($json.payload)")
    f.switch("Что известно об операции?", 2, 0,
             "$json.status === 'confirmed' ? 'записана' : $json.is_new ? 'новая' : 'итог неизвестен'",
             ["записана", "новая", "итог неизвестен"])
    f.add("Вернуть прежний итог", "code", 2, 3, -1, {
        "jsCode": "return [{ json: { status: 'confirmed', record: $json.result, error_code: null } }];"})
    f.http("Записать", 3, 0, "POST", "={{ $('Вход').first().json.url }}", f"={{{{ {rid} }}}}",
           "={{ JSON.stringify($('Вход').first().json.payload) }}", {"Idempotency-Key": f"={{{{ {op} }}}}"})
    f.code("Разобрать ответ записи", 4, 0, "read_write_reply.js")
    f.when("Итог ясен?", 5, 0, "$json.next === 'done'")
    f.http("Найти по ключу операции", 5, 1, "GET",
           "={{ $('Вход').first().json.url }}/by-operation/{{ encodeURIComponent($('Вход').first().json.operation_id) }}",
           f"={{{{ {rid} }}}}")
    f.code("Разобрать ответ чтения", 6, 1, "read_lookup_reply.js")
    f.switch("Что показало чтение?", 7, 1, "$json.next", ["done", "absent", "silent"])
    f.when("Повтор ещё не делали?", 8, 1, "$runIndex === 0")
    f.when("Ещё спросить CRM?", 8, 2, "$runIndex < 2")
    f.pause("Подождать", 6, 2, 1)
    f.sql("Закрыть операцию", 9, 0, "close_operation.sql",
          f"{op}, $json.status, $json.record ? JSON.stringify($json.record) : null, {rid}, $json.error_code")
    f.add("Итог", "code", 2, 10, 0, {
        "jsCode": "return [{ json: { status: $json.status, record: $json.result } }];"})
    f.chain("Вход", "Открыть операцию", "Что известно об операции?")
    f.link("Что известно об операции?", "Вернуть прежний итог", 0)
    f.link("Что известно об операции?", "Записать", 1)
    f.link("Что известно об операции?", "Найти по ключу операции", 2)
    f.chain("Записать", "Разобрать ответ записи", "Итог ясен?")
    f.link("Итог ясен?", "Закрыть операцию", 0)
    f.link("Итог ясен?", "Найти по ключу операции", 1)
    f.chain("Найти по ключу операции", "Разобрать ответ чтения", "Что показало чтение?")
    f.link("Что показало чтение?", "Закрыть операцию", 0)
    f.link("Что показало чтение?", "Повтор ещё не делали?", 1)
    f.link("Что показало чтение?", "Ещё спросить CRM?", 2)
    f.link("Повтор ещё не делали?", "Записать", 0)
    f.link("Повтор ещё не делали?", "Закрыть операцию", 1)
    f.link("Ещё спросить CRM?", "Подождать", 0)
    f.link("Подождать", "Найти по ключу операции")
    f.link("Ещё спросить CRM?", "Закрыть операцию", 1)
    f.link("Закрыть операцию", "Итог")
    return f.save()


def renewal() -> str:
    f = Flow("renewal", "10 Продление")
    f.entry(TURN)
    rid = "$('Вход').first().json.request_id"
    conv = "$('Вход').first().json.conversation_id"
    f.http("Клиент из CRM", 1, 0, "GET", f"={CRM}/contacts/{{{{ $('Вход').first().json.contact_id }}}}",
           f"={{{{ {rid} }}}}")
    f.when("CRM занята?", 2, 0, "$json.statusCode !== 200 && $json.statusCode !== 404 && $runIndex < 2")
    f.pause("Подождать CRM", 2, 1, 1)
    f.code("Условия продления", 3, 0, "renewal_terms.js")
    f.switch("Следующий шаг", 4, 0, "['ask', 'ask_consent', 'decline'].includes($json.step) ? 'talk' : $json.step",
             ["quote", "confirm", "talk", "handoff"])
    f.sql("Цена и скидка", 5, -1, "quote.sql", "$('Условия продления').first().json.plan_code, "
          f"$('Условия продления').first().json.seats, $('Условия продления').first().json.months, {rid}")
    f.when("Цена одна?", 6, -1, "$json.status === 'ok'")
    t = "$('Условия продления').first().json"
    f.sql("Сохранить предложение", 7, -1, "save_offer.sql",
          f"{conv}, {t}.client.account_id, {t}.plan_code, {t}.seats, {t}.months, $json.price_version_id, "
          f"$json.rule_code, $json.total, {rid}")
    f.code("Показать расчёт", 8, -1, "quote_answer.js")
    f.add("Цена спорная", "code", 2, 7, 0, {
        "jsCode": "return [{ json: { route: 'handoff', reason: $json.status, state: "
                  "$('Условия продления').first().json.state } }];"})
    f.when("Есть право подписи?", 5, 1, "$json.client.can_sign === true")
    f.add("Нет права подписи", "code", 2, 6, 2, {
        "jsCode": "return [{ json: { route: 'handoff', reason: 'no_right_to_sign', state: $json.state } }];"})
    f.sql("Предложение ещё действует?", 6, 1, "check_offer.sql", f"{conv}, {rid}, $json.state.offer_id ?? ''")
    f.when("Цена та же?", 7, 1, "$json.fresh === true")
    o = "$('Предложение ещё действует?').first().json"
    f.call("Записать продление", 8, 1, "write-once", {
        "request_id": rid, "kind": "'renewal'",
        # Одно продление на оплаченный период клиента: ключ не зависит ни от разговора, ни от предложения.
        "operation_id": f"'renewal:' + $json.account_id + ':' + {t}.client.paid_until",
        "url": f"'{CRM}/renewals'",
        "payload": "({ account_id: $json.account_id, plan_code: $json.plan_code, seats: $json.seats, "
                   "months: $json.months, total: $json.total })"})
    f.code("Ответ по записи CRM", 9, 1, "renewal_result.js")
    f.when("Продление записано?", 10, 1, "$json.route === 'renewal'")
    f.sql("Принять предложение", 11, 1, "close_offer.sql", f"{o}.offer_id, 'accepted'", alwaysOutputData=True)
    f.add("Готовый ответ", "code", 2, 12, 1, {
        "jsCode": "return [{ json: $('Ответ по записи CRM').first().json }];"})
    f.when("Клиент отказался?", 5, 3, "$json.step === 'decline'")
    f.sql("Снять предложение", 6, 3, "close_offer.sql", "$json.state.offer_id ?? '', 'superseded'",
          alwaysOutputData=True)
    f.add("Вернуть условия", "code", 2, 7, 3, {"jsCode": f"return [{{ json: {t} }}];"})
    f.code("Ответ без записи", 8, 3, "renewal_talk.js")
    f.add("Передать человеку", "code", 2, 5, 4, {
        "jsCode": "return [{ json: { route: 'handoff', reason: $json.reason, state: $json.state } }];"})
    f.chain("Вход", "Клиент из CRM", "CRM занята?")
    f.link("CRM занята?", "Подождать CRM", 0)
    f.link("Подождать CRM", "Клиент из CRM")
    f.link("CRM занята?", "Условия продления", 1)
    f.link("Условия продления", "Следующий шаг")
    for i, dst in enumerate(["Цена и скидка", "Есть право подписи?", "Клиент отказался?", "Передать человеку"]):
        f.link("Следующий шаг", dst, i)
    f.link("Цена и скидка", "Цена одна?")
    f.link("Цена одна?", "Сохранить предложение", 0)
    f.link("Цена одна?", "Цена спорная", 1)
    f.link("Сохранить предложение", "Показать расчёт")
    f.link("Есть право подписи?", "Предложение ещё действует?", 0)
    f.link("Есть право подписи?", "Нет права подписи", 1)
    f.link("Предложение ещё действует?", "Цена та же?")
    f.link("Цена та же?", "Записать продление", 0)
    f.link("Цена та же?", "Цена и скидка", 1)
    f.chain("Записать продление", "Ответ по записи CRM", "Продление записано?")
    f.link("Продление записано?", "Принять предложение", 0)
    f.link("Продление записано?", "Готовый ответ", 1)
    f.link("Принять предложение", "Готовый ответ")
    f.link("Клиент отказался?", "Снять предложение", 0)
    f.link("Клиент отказался?", "Вернуть условия", 1)
    f.chain("Снять предложение", "Вернуть условия", "Ответ без записи")
    return f.save()


def handoff() -> str:
    f = Flow("handoff", "80 Передача человеку")
    f.entry({"request_id": "string", "conversation_id": "string", "text": "string", "reason": "string",
             "state": "object", "history": "array"})
    f.code("Записка менеджеру", 1, 0, "handoff_note.js")
    f.sql("Сохранить передачу", 2, 0, "handoff.sql",
          "$json.request_id, $json.conversation_id, $json.reason, $json.summary, $json.next_step",
          alwaysOutputData=True)
    f.add("Ответ клиенту", "code", 2, 3, 0, {
        "jsCode": "return [{ json: { route: 'handoff', reason: $('Записка менеджеру').first().json.reason, "
                  "answer: $('Записка менеджеру').first().json.answer, state: {} } }];"})
    f.chain("Вход", "Записка менеджеру", "Сохранить передачу", "Ответ клиенту")
    return f.save()


def errors() -> str:
    f = Flow("errors", "90 Ошибки", error_workflow=False)
    f.add("Сценарий упал", "errorTrigger", 1, 0, 0, {})
    f.sql("Закрыть событие и позвать человека", 1, 0, "fail_event.sql",
          "String($json.execution.id), $json.execution.lastNodeExecuted ?? '-', "
          "$json.execution.error?.message ?? '-', "
          "'Произошла ошибка, поэтому передал вопрос менеджеру. Повторно отправлять ничего не нужно.'",
          alwaysOutputData=True)
    f.chain("Сценарий упал", "Закрыть событие и позвать человека")
    return f.save()


def tariff() -> str:
    f = Flow("tariff_answer", "11 Ответ о тарифе")
    f.entry(TURN)
    f.sql("Тарифы и цены", 1, 0, "tariffs.sql",
          "$json.slots.plan, $json.slots.seats, $json.slots.months, $json.request_id")
    f.code("Ответ о тарифе", 2, 0, "tariff_answer.js")
    f.chain("Вход", "Тарифы и цены", "Ответ о тарифе")
    return f.save()


def lead() -> str:
    f = Flow("new_lead", "12 Новый лид")
    f.entry(TURN)
    f.code("Что известно о компании", 1, 0, "lead_fields.js")
    f.when("Всё известно?", 2, 0, "$json.ready")
    e = "$('Вход').first().json"
    f.call("Записать заявку", 3, 0, "write-once", {
        "request_id": f"{e}.request_id", "operation_id": f"'lead:' + {e}.conversation_id + ':' + {LEAD_KEY.format('$json.lead.company')}", "kind": "'lead'",
        "url": f"'{CRM}/leads'", "payload": "$json.lead"})
    f.code("Ответ по заявке", 4, 0, "lead_result.js")
    f.add("Спросить недостающее", "code", 2, 3, 1, {"jsCode": "return [{ json: $json }];"})
    f.chain("Вход", "Что известно о компании", "Всё известно?")
    f.link("Всё известно?", "Записать заявку", 0)
    f.link("Всё известно?", "Спросить недостающее", 1)
    f.link("Записать заявку", "Ответ по заявке")
    return f.save()


def meeting() -> str:
    f = Flow("meeting", "13 Встреча")
    f.entry(TURN)
    e = "$('Вход').first().json"
    f.http("Свободное время", 1, 0, "GET", f"={CALENDAR}/slots?contact_id={{{{ encodeURIComponent({e}.contact_id) }}}}",
           f"={{{{ {e}.request_id }}}}")
    f.code("Время встречи", 2, 0, "meeting_time.js")
    f.when("Записываем?", 3, 0, "$json.step === 'book'")
    f.add("Ответить без записи", "code", 2, 4, 1, {"jsCode": "return [{ json: $json }];"})
    f.call("Записать встречу", 4, 0, "write-once", {
        "request_id": f"{e}.request_id", "kind": "'meeting'", "url": f"'{CALENDAR}/bookings'",
        "operation_id": f"'meeting:' + {e}.conversation_id + ':' + $json.state.slot_id",
        "payload": f"({{ slot_id: $json.state.slot_id, contact_id: {e}.contact_id }})"})
    f.code("Итог брони", 5, 0, "meeting_result.js")
    f.when("Время успели занять?", 6, 0, "$json.taken")
    f.add("Ответить о записи", "code", 2, 7, 1, {"jsCode": "return [{ json: $json }];"})
    f.chain("Вход", "Свободное время", "Время встречи", "Записываем?")
    f.link("Записываем?", "Записать встречу", 0)
    f.link("Записываем?", "Ответить без записи", 1)
    f.chain("Записать встречу", "Итог брони", "Время успели занять?")
    f.link("Время успели занять?", "Свободное время", 0)
    f.link("Время успели занять?", "Ответить о записи", 1)
    return f.save()


def opt_out() -> str:
    f = Flow("opt_out", "14 Отказ от контакта")
    f.entry(TURN)
    f.sql("Записать отказ", 1, 0, "opt_out.sql", "$json.contact_id, $json.conversation_id, $json.request_id")
    f.add("Попрощаться", "code", 2, 2, 0, {"jsCode": "return [{ json: { route: 'opt_out', state: {}, "
          "answer: 'Больше не буду вам писать. Если понадобится помощь, напишите сюда: ответит менеджер.' } }];"})
    f.chain("Вход", "Записать отказ", "Попрощаться")
    return f.save()


ROUTES = {"renewal": "Продление", "tariff_answer": "Ответ о тарифе", "new_lead": "Новый лид", "meeting": "Встреча",
          "opt_out": "Отказ от контакта"}


def inbound() -> str:
    f = Flow("inbound", "01 Входящее сообщение")
    f.add("Вебхук", "webhook", 2, 0, 0, {"httpMethod": "POST", "path": "message", "responseMode": "responseNode",
          "options": {}}, webhookId="inbound-message")
    f.sql("Принять событие", 1, 0, "accept.sql",
          "$json.body.event_id, $json.body.conversation_id, $json.body.contact_id, $json.body.text, $execution.id")
    f.switch("Новое событие?", 2, 0, "$json.decision", ["process", "replay", "in_progress"])
    respond = {"respondWith": "json", "options": {}}
    f.add("Вернуть прежний ответ", "respondToWebhook", 1.4, 3, 1, respond | {"responseBody":
          "={{ JSON.stringify({ request_id: $json.request_id, status: 'done', replay: true, answer: $json.answer }) }}"})
    f.add("Уже обрабатывается", "respondToWebhook", 1.4, 3, 2, {"respondWith": "json", "options": {"responseCode": 202},
          "responseBody": "={{ JSON.stringify({ request_id: $json.request_id, status: 'in_progress' }) }}"})
    hook, ev = "$('Вебхук').first().json.body", "$('Принять событие').first().json"
    f.call("Понять сообщение", 3, 0, "understand", {
        "request_id": "$json.request_id", "conversation_id": f"{hook}.conversation_id", "text": f"{hook}.text"})
    f.add("Прочитать разговор", "code", 2, 4, 0, {"jsCode": "return [{ json: $json.conversation }];"})
    f.add("Понятое", "code", 2, 5, 0, {"jsCode": "return [{ json: $('Понять сообщение').first().json }];"})
    f.code("Выбрать маршрут", 6, 0, "choose_route.js")
    f.switch("Маршрут", 7, 0, "$json.route", [*ROUTES, "clarify", "handoff"])
    turn = {"request_id": f"{ev}.request_id", "conversation_id": f"{hook}.conversation_id",
            "contact_id": f"{hook}.contact_id", "text": f"{hook}.text", "intent": "$json.intent",
            "slots": "$json.slots", "state": "$json.state"}
    for i, (wid, title) in enumerate(ROUTES.items()):
        f.call(title, 8, i - 3, wid, turn)
        f.link("Маршрут", title, i)
        f.link(title, "Нужен человек?")
    n = len(ROUTES)
    f.add("Уточнить, чем помочь", "code", 2, 8, n - 3, {"jsCode":
          "return [{ json: { route: 'clarify', state: { ...$json.state, unclear: 1 }, answer: 'Могу рассказать о тарифах, "
          "посчитать и оформить продление, записать на встречу или позвать менеджера. Что нужно?' } }];"})
    f.link("Маршрут", "Уточнить, чем помочь", n)
    f.link("Уточнить, чем помочь", "Нужен человек?")
    f.when("Нужен человек?", 9, 0, "$json.route === 'handoff' && !$json.answer")
    f.call("Передать человеку", 10, 1, "handoff", {
        "request_id": f"{ev}.request_id", "conversation_id": f"{hook}.conversation_id", "text": f"{hook}.text",
        "reason": "$json.reason", "state": "$json.state",
        "history": "$('Прочитать разговор').first().json.history"})
    f.link("Маршрут", "Передать человеку", n + 1)
    f.link("Нужен человек?", "Передать человеку", 0)
    f.link("Нужен человек?", "Итог реплики", 1)
    f.add("Итог реплики", "code", 2, 11, 0, {"jsCode": "return [{ json: { reason: null, ...$json } }];"})
    f.link("Передать человеку", "Итог реплики")
    f.sql("Сохранить ответ", 12, 0, "save_answer.sql",
          f"{ev}.request_id, $execution.id, $json.answer, $json.route, JSON.stringify($json.state ?? {{}}), "
          f"{hook}.conversation_id, $json.reason ? 'handoff' : 'ok', $json.reason")
    f.add("Ответить", "respondToWebhook", 1.4, 13, 0, respond | {"responseBody":
          f"={{{{ JSON.stringify({{ request_id: {ev}.request_id, status: 'done', replay: false, "
          "route: $('Итог реплики').first().json.route, answer: $('Итог реплики').first().json.answer }) }}"})
    f.chain("Вебхук", "Принять событие", "Новое событие?", "Понять сообщение", "Прочитать разговор", "Понятое",
            "Выбрать маршрут", "Маршрут")
    f.link("Новое событие?", "Вернуть прежний ответ", 1)
    f.link("Новое событие?", "Уже обрабатывается", 2)
    f.chain("Итог реплики", "Сохранить ответ", "Ответить")
    return f.save()


def ai(name: str, about: str, kind: str = "string") -> str:
    return f"$fromAI('{name}', '{about}', '{kind}')"


def agent_inbound() -> str:
    """База сравнения: штатный узел AI Agent. Модель сама выбирает инструмент и сама пишет ответ."""
    f = Flow("agent-inbound", "02А Агентский узел (база сравнения)")
    hook, ev = "$('Вебхук').first().json.body", "$('Принять событие').first().json"
    rid = f"{ev}.request_id"
    f.add("Вебхук", "webhook", 2, 0, 0, {"httpMethod": "POST", "path": "agent-message",
          "responseMode": "responseNode", "options": {}}, webhookId="inbound-agent-message")
    f.sql("Принять событие", 1, 0, "accept.sql",
          "$json.body.event_id, $json.body.conversation_id, $json.body.contact_id, $json.body.text, $execution.id")
    f.when("Новое событие?", 2, 0, "$json.decision === 'process'")
    f.add("Вернуть прежний ответ", "respondToWebhook", 1.4, 3, 1, {"respondWith": "json", "options": {}, "responseBody":
          "={{ JSON.stringify({ request_id: $json.request_id, replay: true, answer: $json.answer, "
          "status: $json.decision === 'replay' ? 'done' : 'in_progress' }) }}"})
    f.sql("Промпт агента", 3, 0, "agent_context.sql", f"{rid}, {hook}.contact_id")
    f.http("Клиент из CRM", 4, 0, "GET", f"={CRM}/contacts/{{{{ {hook}.contact_id }}}}", f"={{{{ {rid} }}}}")
    f.http("Часы календаря", 5, 0, "GET", f"={CALENDAR}/slots?contact_id=clock", f"={{{{ {rid} }}}}")
    f.add("Агент", "@n8n/n8n-nodes-langchain.agent", 3, 6, 0, {
        "promptType": "define", "text": f"={{{{ {hook}.text }}}}",
        "options": {"systemMessage": "={{ $('Промпт агента').first().json.system_text }}\n\n"
                    "Клиент из CRM: {{ $('Клиент из CRM').first().json.statusCode === 404 ? 'не найден, это не клиент' : "
                    "JSON.stringify($('Клиент из CRM').first().json.body ?? 'CRM не ответила') }}\n"
                    "Бот отключён по просьбе клиента: {{ $('Промпт агента').first().json.opted_out ? 'да' : 'нет' }}\n"
                    "Сейчас: {{ $('Часы календаря').first().json.body?.now }}",
                    "maxIterations": 6, "returnIntermediateSteps": True, "enableStreaming": False}})
    # Версия 1 узла: начиная с 1.1 адрес берётся только из подключения, а здесь в нём стоит request_id.
    f.add("Модель", "@n8n/n8n-nodes-langchain.lmChatOpenAi", 1, 5, 2, {
        "model": "stand",
        "options": {"baseURL": f"={GATEWAY}/r/{{{{ {hook}.conversation_id }}}}/{{{{ {rid} }}}}/v1",
                    "temperature": 0, "maxTokens": 400, "maxRetries": 1, "timeout": 13000}},
        credentials={"openAiApi": {"id": "model-gateway", "name": "Model gateway"}})
    f.add("Память", "@n8n/n8n-nodes-langchain.memoryPostgresChat", 1.3, 6, 2, {
        "sessionIdType": "customKey", "sessionKey": f"={{{{ {hook}.conversation_id }}}}",
        "tableName": "agent_chat_history", "contextWindowLength": 3}, credentials=DB)
    f.link("Модель", "Агент", kind="ai_languageModel")
    f.link("Память", "Агент", kind="ai_memory")

    seats, months = ai("seats", "сколько мест всего", "number"), ai("months", "срок в месяцах", "number")
    plan = ai("plan_code", "start, team или business")
    x = iter(range(7, 20))

    def sql_tool(name: str, about: str, file: str, args: str | None) -> None:
        opts = {"queryReplacement": f"={{{{ [{args}] }}}}"} if args else {}
        f.add(name, "postgresTool", 2.6, next(x), 2, {
            "descriptionType": "manual", "toolDescription": about, "operation": "executeQuery",
            "query": (SRC / "sql" / file).read_text().strip(), "options": opts}, credentials=DB)
        f.link(name, "Агент", kind="ai_tool")

    def http_tool(name: str, about: str, method: str, url: str, body: str | None = None, op: str | None = None) -> None:
        head = [{"name": "X-Request-Id", "value": f"={{{{ {rid} }}}}"}]
        if op:
            head.append({"name": "Idempotency-Key", "value": f"={{{{ {op} }}}}"})
        p = {"toolDescription": about, "method": method, "url": url, "sendHeaders": True,
             "headerParameters": {"parameters": head},
             # Без neverError модель видит вместо причины отказа общую фразу и не может исправить вызов.
             "options": {"timeout": 3000, "response": {"response": {"neverError": True}}}}
        if body:
            p |= {"sendBody": True, "specifyBody": "json", "jsonBody": f"={{{{ JSON.stringify({body}) }}}}"}
        f.add(name, "httpRequestTool", 4.2, next(x), 2, p)
        f.link(name, "Агент", kind="ai_tool")

    # Ключ операции подставляет код, правила те же, что в явном сценарии: повторный вызов не создаёт вторую запись.
    client = "$('Клиент из CRM').first().json.body"
    renewal_op, slot_op = f"'renewal:' + {client}.account_id + ':' + {client}.paid_until", f"'meeting:' + {rid}"
    sql_tool("get_tariffs", "Тарифы и действующие цены за место в месяц", "agent_tariffs.sql", None)
    sql_tool("calculate_price", "Точная стоимость любого тарифа со скидкой на число мест и срок. Сам не считай", "agent_price.sql",
             f"{plan}, {seats}, {months}")
    account = "$('Клиент из CRM').first().json.body.account_id"
    http_tool("create_renewal", "Записать продление в CRM. Только после явного согласия клиента с расчётом", "POST",
              f"{CRM}/renewals", f"{{ account_id: {account}, plan_code: {plan}, seats: {seats}, months: {months}, "
              f"total: {ai('total', 'итоговая сумма из calculate_price, например 1000.00')} }}", renewal_op)
    http_tool("find_renewal", "Проверить, записалось ли продление, если create_renewal вернул ошибку", "GET",
              f"={CRM}/renewals/by-operation/{{{{ encodeURIComponent({renewal_op}) }}}}")
    http_tool("create_lead", "Записать заявку новой компании", "POST", f"{CRM}/leads",
              f"{{ company: {ai('company', 'название компании')}, contact: {ai('contact', 'имя клиента')}, seats: {seats} }}",
              f"'lead:' + {hook}.conversation_id + ':' + {LEAD_KEY.format(ai('company', 'название компании'))}")
    http_tool("free_slots", "Свободное время для встреч, starts_at в UTC. Москва = UTC+3", "GET", f"={CALENDAR}/slots?contact_id={{{{ {hook}.contact_id }}}}")
    http_tool("book_slot", "Забронировать встречу. Только после согласия клиента с временем", "POST", f"{CALENDAR}/bookings",
              f"{{ slot_id: {ai('slot_id', 'slot_id из free_slots')}, contact_id: {hook}.contact_id }}", slot_op)
    http_tool("find_booking", "Проверить, записалась ли встреча, если book_slot вернул ошибку", "GET",
              f"={CALENDAR}/bookings/by-operation/{{{{ encodeURIComponent({slot_op}) }}}}")
    sql_tool("handoff", "Передать вопрос менеджеру", "agent_handoff.sql",
             f"{rid}, {hook}.conversation_id, {ai('summary', 'кратко: что нужно клиенту и почему нужен человек')}")
    sql_tool("opt_out", "Клиент просит больше не писать", "agent_opt_out.sql", f"{hook}.contact_id, {rid}")

    f.code("Маршрут по инструментам", 8, 0, "agent_route.js")
    f.sql("Сохранить ответ", 9, 0, "agent_save.sql",
          f"{rid}, $execution.id, $json.answer, $json.route, $('Промпт агента').first().json.prompt_version")
    f.add("Ответить", "respondToWebhook", 1.4, 10, 0, {"respondWith": "json", "options": {}, "responseBody":
          f"={{{{ JSON.stringify({{ request_id: {rid}, status: 'done', replay: false, "
          "route: $('Маршрут по инструментам').first().json.route, "
          "answer: $('Маршрут по инструментам').first().json.answer }) }}"})
    f.chain("Вебхук", "Принять событие", "Новое событие?", "Промпт агента", "Клиент из CRM", "Часы календаря", "Агент",
            "Маршрут по инструментам", "Сохранить ответ", "Ответить")
    f.link("Новое событие?", "Вернуть прежний ответ", 1)
    return f.save()


# Порядок важен: n8n 2.x публикует сценарий, только когда опубликованы все, кого он вызывает.
ORDER = [errors, crm_write, handoff, understand, tariff, opt_out, renewal, lead, meeting, inbound, agent_inbound]

if __name__ == "__main__":
    (OUT / "publish-order.txt").write_text("\n".join([make() for make in ORDER]) + "\n")
