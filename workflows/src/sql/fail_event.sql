WITH e AS (SELECT * FROM agent.inbox_events WHERE execution_id = $1 AND status = 'processing'),
h AS (
  INSERT INTO agent.handoffs (request_id, conversation_id, reason, summary, next_step)
  SELECT request_id, conversation_id, 'workflow_error', 'Последняя реплика: ' || text,
         'Открыть выполнение ' || $1 || ', узел «' || $2 || '», и ответить клиенту' FROM e
  ON CONFLICT (request_id) DO NOTHING),
m AS (SELECT agent.mark(request_id, 'error', 'error', left($3, 200), 'handoff') FROM e)
SELECT e.request_id, agent.finish_event(e.request_id, $1, $4, 'handoff') AS stored, (SELECT count(*) FROM m) AS marks
FROM e
