WITH m AS (SELECT agent.mark($1, 'agent', 'ok', NULL, $4, NULL, $5)),
     n AS (SELECT count(*) AS marks FROM m)
SELECT agent.finish_event($1, $2, $3, $4) AS stored, marks FROM n
