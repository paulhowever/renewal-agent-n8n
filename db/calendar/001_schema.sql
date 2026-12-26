-- Данные симулятора календаря. Часы календаря стоят на 11.01.2027, 09:00 по Москве: диалоги повторимы.
CREATE SCHEMA calendar;
CREATE TABLE calendar.clock (now timestamptz NOT NULL);
CREATE TABLE calendar.slots (
  slot_id   text PRIMARY KEY,
  starts_at timestamptz NOT NULL UNIQUE
);
CREATE TABLE calendar.bookings (
  booking_no   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  operation_id text NOT NULL UNIQUE,
  request_id   text NOT NULL,
  slot_id      text NOT NULL UNIQUE REFERENCES calendar.slots,
  contact_id   text NOT NULL,
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE calendar.calls (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id  text NOT NULL,
  method      text NOT NULL,
  path        text NOT NULL,
  outcome     text NOT NULL DEFAULT 'received',
  duration_ms int,
  at          timestamptz NOT NULL DEFAULT clock_timestamp()
);
