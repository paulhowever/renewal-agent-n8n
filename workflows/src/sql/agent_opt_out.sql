INSERT INTO agent.opt_outs (contact_id, request_id) VALUES ($1, $2)
ON CONFLICT (contact_id) DO UPDATE SET request_id = excluded.request_id RETURNING 'контакт отключён' AS result
