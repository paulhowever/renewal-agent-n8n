-- Рабочие дни с 11 по 22 января 2027, встречи по часу с 10:00 до 17:00 по Москве.
INSERT INTO calendar.clock VALUES ('2027-01-11 09:00+03');
INSERT INTO calendar.slots
SELECT 's-' || to_char(t AT TIME ZONE 'Europe/Moscow', 'YYYY-MM-DD-HH24'), t
FROM generate_series('2027-01-11 10:00+03'::timestamptz, '2027-01-22 17:00+03', '1 hour') t
WHERE extract(isodow FROM t AT TIME ZONE 'Europe/Moscow') < 6
  AND extract(hour FROM t AT TIME ZONE 'Europe/Moscow') BETWEEN 10 AND 17;
