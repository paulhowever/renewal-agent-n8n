-- Разработчику: самые медленные обращения и этап, который занял в них больше всего. Дальше — make trace REQ=…
SELECT DISTINCT ON (total_ms, request_id) request_id, total_ms, stage AS longest_stage, duration_ms AS stage_ms, error_code
FROM (SELECT *, sum(duration_ms) OVER (PARTITION BY request_id) AS total_ms FROM agent.stage_log) s
ORDER BY total_ms DESC, request_id, duration_ms DESC
LIMIT 10;
