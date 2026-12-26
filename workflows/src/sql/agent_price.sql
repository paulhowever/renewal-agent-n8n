-- next_step: модель хуже всего разбирала status, поэтому инструмент сам говорит, что делать дальше.
SELECT q.status, q.seat_month::text, q.gross::text, q.discount_percent::text, q.rule_title, q.total::text,
       CASE WHEN q.status = 'ok' THEN 'Назови сумму и спроси согласие. Записывай, только если клиент уже согласился с этой суммой'
            ELSE 'Цены нет. Вызови handoff' END AS next_step
FROM agent.quote($1, $2::int, $3::int) q
