"""Демонстрация: продление, потерянный ответ CRM, повторный вебхук, ровно одна запись."""
import sys
import uuid

from stand.client import Stand
from stand.trace import show


def main() -> None:
    stand, tag = Stand(), uuid.uuid4().hex[:8]
    mode = stand.mode()
    print(f"Режим модели: {mode['mode']} ({mode['model']})\n")
    account, contact, conversation = f"acc-demo-{tag}", f"contact-demo-{tag}", f"demo-{tag}"
    with stand.db("crm") as crm:
        crm.execute("INSERT INTO crm.accounts VALUES (%s, 'Ромашка-Логистика', 'team', 8, '2027-01-31')", (account,))
        crm.execute("INSERT INTO crm.contacts VALUES (%s, %s, 'Анна', true)", (contact, account))

    def talk(text: str, event: str | None = None) -> dict:
        got = stand.send(conversation, contact, text, event).raise_for_status().json()
        print(f"Клиент: {text}\nБот:    {got['answer']}\n")
        return got

    talk("Нас было 8, станет 14. Сколько будет стоить продление на год?")
    print("(CRM запишет продление, но ответ потеряется)")
    stand.fault("crm", account, "lost_reply")
    event = uuid.uuid4().hex
    first = talk("Да, оформляйте", event)
    print("(тот же вебхук приходит ещё раз)")
    second = talk("Да, оформляйте", event)

    with stand.db("crm") as crm:
        rows = crm.execute("SELECT * FROM crm.renewals WHERE account_id = %s", (account,)).fetchall()
    print("Записи в CRM:")
    for r in rows:
        print(f"  R-{r['renewal_no']}: {r['seats']} мест, {r['months']} мес., {r['total']} ₽")
    print()
    show(stand, first["request_id"])
    with stand.db("agent") as db:  # цена могла измениться через publish_price; саму арифметику проверяет tests/test_price.py
        total = db.execute("SELECT total FROM agent.quote('team', 14, 12)").fetchone()["total"]
    ok = len(rows) == 1 and rows[0]["total"] == total and second["answer"] == first["answer"]
    print("\nИтог:", "одно продление, сумма верна, повтор получил тот же ответ" if ok else "НЕ СОШЛОСЬ")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
