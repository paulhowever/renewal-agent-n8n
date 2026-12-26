SELECT (SELECT json_agg(json_build_object('plan_code', p.plan_code, 'title', p.title, 'description', p.description,
                                          'seat_month', v.seat_month::text) ORDER BY v.seat_month)
        FROM agent.plans p JOIN agent.price_versions v ON v.plan_code = p.plan_code AND v.valid_to IS NULL) AS plans,
       (SELECT json_build_object('status', q.status, 'total', q.total::text, 'rule_title', q.rule_title,
                                 'discount_percent', q.discount_percent::text)
        FROM agent.quote($1, $2::int, $3::int) q
        WHERE $1::text IS NOT NULL AND $2::int IS NOT NULL AND $3::int IS NOT NULL) AS quote,
       agent.mark($4, 'price', 'ok', NULL, 'tariff_answer')::text AS marked
