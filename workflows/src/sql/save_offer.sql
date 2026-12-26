WITH old AS (
  UPDATE agent.offers SET status = 'superseded' WHERE conversation_id = $1 AND status = 'open' RETURNING 1),
flushed AS (SELECT count(*) AS n FROM old)
INSERT INTO agent.offers (offer_id, conversation_id, account_id, plan_code, seats, months, price_version_id,
                          rule_code, total, request_id)
SELECT 'offer-' || $9, $1, $2, $3, $4::int, $5::int, $6::bigint, $7, $8::numeric, $9 FROM flushed
ON CONFLICT (offer_id) DO UPDATE SET status = 'open', total = excluded.total,
  price_version_id = excluded.price_version_id
RETURNING offer_id, total
