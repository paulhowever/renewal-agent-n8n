INSERT INTO agent.handoffs (request_id, conversation_id, reason, summary, next_step) VALUES ($1, $2, $3, $4, $5)
ON CONFLICT (request_id) DO NOTHING
RETURNING agent.mark($1, 'handoff', 'ok', $3, 'handoff')::text AS marked
