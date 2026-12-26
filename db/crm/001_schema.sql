-- Данные симулятора CRM. Отдельная база: сценарии n8n видят её только через HTTP.
CREATE SCHEMA crm;
CREATE TABLE crm.accounts (
  account_id text PRIMARY KEY,
  name       text NOT NULL,
  plan_code  text NOT NULL,
  seats      int  NOT NULL CHECK (seats > 0),
  paid_until date NOT NULL
);
CREATE TABLE crm.contacts (
  contact_id text PRIMARY KEY,
  account_id text NOT NULL REFERENCES crm.accounts,
  name       text NOT NULL,
  can_sign   boolean NOT NULL
);
CREATE TABLE crm.renewals (
  renewal_no   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  operation_id text NOT NULL UNIQUE,
  request_id   text NOT NULL,
  account_id   text NOT NULL REFERENCES crm.accounts,
  plan_code    text NOT NULL,
  seats        int  NOT NULL CHECK (seats > 0),
  months       int  NOT NULL CHECK (months > 0),
  total        numeric(14,2) NOT NULL CHECK (total > 0),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE crm.leads (
  lead_no      bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  operation_id text NOT NULL UNIQUE,
  request_id   text NOT NULL,
  company      text NOT NULL,
  contact      text NOT NULL,
  seats        int  NOT NULL CHECK (seats > 0),
  created_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);
-- Журнал обращений к CRM: по request_id видно, что она получила и что ответила.
CREATE TABLE crm.calls (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id  text NOT NULL,
  method      text NOT NULL,
  path        text NOT NULL,
  outcome     text NOT NULL DEFAULT 'received',  -- received: ответа ещё не было
  duration_ms int,
  at          timestamptz NOT NULL DEFAULT clock_timestamp()
);
