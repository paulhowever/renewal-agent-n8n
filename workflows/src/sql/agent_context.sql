SELECT p.prompt_version, p.system_text, agent.mark($1, 'inbox')::text AS marked,
       EXISTS (SELECT 1 FROM agent.opt_outs o WHERE o.contact_id = $2) AS opted_out
FROM (SELECT 1) one LEFT JOIN agent.prompts p ON p.kind = 'agent' AND p.active
