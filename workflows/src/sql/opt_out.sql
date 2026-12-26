WITH closed AS (
  UPDATE agent.offers SET status = 'superseded' WHERE conversation_id = $2 AND status = 'open' RETURNING 1)
INSERT INTO agent.opt_outs (contact_id, request_id) SELECT $1, $3 FROM (SELECT count(*) FROM closed) c
ON CONFLICT (contact_id) DO UPDATE SET request_id = excluded.request_id
RETURNING contact_id, agent.mark($3, 'opt_out', 'ok', NULL, 'opt_out')::text AS marked
