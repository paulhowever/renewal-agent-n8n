SELECT q.*, p.title AS plan_title, agent.mark($4, 'price', q.status, NULL, 'renewal')::text AS marked
FROM agent.quote($1, $2::int, $3::int) q LEFT JOIN agent.plans p ON p.plan_code = $1
