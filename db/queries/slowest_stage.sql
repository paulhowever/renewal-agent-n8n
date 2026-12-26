-- Разработчику: на каком этапе теряется время. Последний столбец — доля этапа в общем времени ответов.
SELECT stage, count(*) AS turns,
       percentile_disc(0.5)  WITHIN GROUP (ORDER BY duration_ms) AS p50_ms,
       percentile_disc(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms,
       count(*) FILTER (WHERE error_code IS NOT NULL) AS with_error,
       round(100.0 * sum(duration_ms) / sum(sum(duration_ms)) OVER (), 1) AS share_pct
FROM agent.stage_log
GROUP BY stage
ORDER BY sum(duration_ms) DESC;
