SELECT c.state, EXISTS (SELECT 1 FROM agent.opt_outs o WHERE o.contact_id = c.contact_id) AS opted_out,
       (SELECT coalesce(json_agg(json_build_object('text', h.text, 'answer', h.answer) ORDER BY h.received_at), '[]')
        FROM (SELECT text, answer, received_at FROM agent.inbox_events
              WHERE conversation_id = $1 AND status = 'done' ORDER BY received_at DESC LIMIT 3) h) AS history,
       p.prompt_version, p.system_text,
       (SELECT json_agg(json_build_object('text', e.user_text, 'reply', e.reply) ORDER BY e.id)
        FROM agent.dialog_examples e) AS examples,
       agent.mark($2, 'inbox')::text AS marked
FROM agent.conversations c LEFT JOIN agent.prompts p ON p.kind = 'extract' AND p.active
WHERE c.conversation_id = $1
