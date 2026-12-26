WITH saved AS (
  UPDATE agent.conversations SET state = $5::jsonb, route = $4, updated_at = clock_timestamp()
  WHERE conversation_id = $6 AND EXISTS (SELECT 1 FROM agent.inbox_events
        WHERE request_id = $1 AND execution_id = $2 AND status = 'processing')
  RETURNING 1),
marked AS (SELECT agent.mark($1, 'answer', $7, $8, $4))
SELECT agent.finish_event($1, $2, $3, $4) AS stored, (SELECT count(*) FROM saved) AS conversations,
       (SELECT count(*) FROM marked) AS marks
