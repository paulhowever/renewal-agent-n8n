INSERT INTO agent.operations AS o (operation_id, kind, request_id, payload) VALUES ($1, $2, $3, $4::jsonb)
ON CONFLICT (operation_id) DO UPDATE SET request_id = excluded.request_id, updated_at = clock_timestamp()
RETURNING o.status, o.result, (o.xmax = 0) AS is_new
