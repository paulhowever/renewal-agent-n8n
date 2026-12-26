-- Менеджеру: почему бот звал человека.
SELECT reason, count(*) AS times, min(next_step) AS next_step
FROM agent.handoffs
GROUP BY reason
ORDER BY times DESC, reason;
