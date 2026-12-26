UPDATE agent.operations
SET status = $2, result = coalesce($3::jsonb, result), updated_at = clock_timestamp()
WHERE operation_id = $1
RETURNING status, result, agent.mark($4, 'crm_write', $2, $5, kind)::text AS marked
