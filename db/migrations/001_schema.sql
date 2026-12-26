-- Данные стенда: тарифы, правила, разговоры, входящие события, операции, журнал этапов.
CREATE SCHEMA agent;

CREATE TABLE agent.plans (
  plan_code   text PRIMARY KEY,
  title       text NOT NULL,
  description text NOT NULL
);

-- Цена не редактируется: новая цена — новая строка, старая получает valid_to.
CREATE TABLE agent.price_versions (
  price_version_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  plan_code        text NOT NULL REFERENCES agent.plans,
  seat_month       numeric(12,2) NOT NULL CHECK (seat_month > 0),
  valid_from       timestamptz NOT NULL DEFAULT clock_timestamp(),
  valid_to         timestamptz,
  CHECK (valid_to IS NULL OR valid_to >= valid_from)
);
CREATE UNIQUE INDEX one_current_price ON agent.price_versions (plan_code) WHERE valid_to IS NULL;

CREATE TABLE agent.discount_rules (
  rule_code  text PRIMARY KEY,
  title      text NOT NULL,
  plan_code  text REFERENCES agent.plans,          -- NULL: любой тариф
  min_seats  int NOT NULL DEFAULT 1,
  max_seats  int NOT NULL DEFAULT 500,
  months     int,                                  -- NULL: любой срок
  percent    numeric(5,2) NOT NULL CHECK (percent > 0 AND percent < 100),
  priority   int NOT NULL,
  active     boolean NOT NULL DEFAULT true,
  CHECK (min_seats <= max_seats)
);

CREATE TABLE agent.conversations (
  conversation_id text PRIMARY KEY,
  contact_id      text NOT NULL,
  route           text,
  state           jsonb NOT NULL DEFAULT '{}',
  updated_at      timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE agent.opt_outs (
  contact_id text PRIMARY KEY,
  request_id text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- Одна строка на event_id. Аренда нужна, чтобы оборванную обработку мог закончить поздний повтор.
CREATE TABLE agent.inbox_events (
  event_id        text PRIMARY KEY,
  request_id      text NOT NULL UNIQUE,
  conversation_id text NOT NULL REFERENCES agent.conversations,
  text            text NOT NULL,
  status          text NOT NULL DEFAULT 'processing' CHECK (status IN ('processing', 'done')),
  execution_id    text NOT NULL,
  attempt         int  NOT NULL DEFAULT 1,
  lease_until     timestamptz NOT NULL,
  received_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  answered_at     timestamptz,
  answer          text,
  route           text
);
CREATE INDEX inbox_by_conversation ON agent.inbox_events (conversation_id, received_at);

CREATE TABLE agent.offers (
  offer_id         text PRIMARY KEY,
  conversation_id  text NOT NULL REFERENCES agent.conversations,
  account_id       text NOT NULL,
  plan_code        text NOT NULL REFERENCES agent.plans,
  seats            int NOT NULL,
  months           int NOT NULL,
  price_version_id bigint NOT NULL REFERENCES agent.price_versions,
  rule_code        text REFERENCES agent.discount_rules,
  total            numeric(14,2) NOT NULL,
  status           text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'accepted', 'superseded')),
  request_id       text NOT NULL,
  created_at       timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX one_open_offer ON agent.offers (conversation_id) WHERE status = 'open';

-- Одно бизнес-действие. unknown: запрос ушёл, итог не установлен.
CREATE TABLE agent.operations (
  operation_id text PRIMARY KEY,
  kind         text NOT NULL CHECK (kind IN ('renewal', 'lead', 'meeting')),
  request_id   text NOT NULL,
  payload      jsonb NOT NULL,
  status       text NOT NULL DEFAULT 'pending'
               CHECK (status IN ('pending', 'confirmed', 'unknown', 'rejected')),
  result       jsonb,
  updated_at   timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE agent.handoffs (
  request_id      text PRIMARY KEY,
  conversation_id text NOT NULL,
  reason          text NOT NULL,
  summary         text NOT NULL,
  next_step       text NOT NULL,
  created_at      timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE agent.stage_log (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id      text NOT NULL,
  conversation_id text,
  route           text,
  prompt_version  text,
  model           text,
  stage           text NOT NULL,
  duration_ms     int NOT NULL,
  outcome         text NOT NULL,
  error_code      text,
  at              timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX stage_by_request ON agent.stage_log (request_id, id);
