SELECT agent.mark($1, 'model', CASE WHEN $2::boolean THEN 'ok' ELSE 'error' END, $3, NULL, $4, $5)::text AS marked
