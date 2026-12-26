INSERT INTO agent.handoffs (request_id, conversation_id, reason, summary, next_step)
VALUES ($1, $2, 'agent_decision', coalesce($3, 'Модель не описала вопрос, смотрите чат'), 'Ответить клиенту в чате')
ON CONFLICT (request_id) DO UPDATE SET summary = excluded.summary RETURNING 'передано менеджеру' AS result
