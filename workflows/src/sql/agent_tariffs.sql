SELECT p.plan_code, p.title, p.description, v.seat_month::text AS price_per_seat_month
FROM agent.plans p JOIN agent.price_versions v ON v.plan_code = p.plan_code AND v.valid_to IS NULL ORDER BY v.seat_month
