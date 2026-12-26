-- Только то предложение, которое клиент видел на момент ответа, а не последнее в разговоре.
SELECT o.offer_id, o.account_id, o.plan_code, o.seats, o.months, o.total, o.status,
       (o.status = 'accepted' OR (o.status = 'open' AND shown.before AND q.status = 'ok' AND q.total = o.total AND q.price_version_id = o.price_version_id)) AS fresh,
       o.offer_id IS NOT NULL AND shown.before IS NOT TRUE AS unseen,
       agent.mark($2, 'consent_check', 'ok', NULL, 'renewal')::text AS marked
FROM (SELECT 1) one
LEFT JOIN agent.offers o ON o.offer_id = $3 AND o.conversation_id = $1
LEFT JOIN LATERAL agent.quote(o.plan_code, o.seats, o.months) q ON true
-- «Да», полученное до ответа с этим расчётом, относится к чему-то другому.
LEFT JOIN LATERAL (SELECT i.answered_at <= yes.received_at AS before FROM agent.inbox_events i, agent.inbox_events yes
                   WHERE i.request_id = o.request_id AND yes.request_id = $2) shown ON true
