-- Промпты с версиями, журнал вызовов модели и отметки этапов.
CREATE TABLE agent.prompts (
  prompt_version text PRIMARY KEY,
  kind           text NOT NULL CHECK (kind IN ('extract', 'agent')),
  system_text    text NOT NULL,
  active         boolean NOT NULL DEFAULT false
);
CREATE UNIQUE INDEX one_active_prompt ON agent.prompts (kind) WHERE active;

-- Примеры реплик для промпта и для менеджера.
CREATE TABLE agent.dialog_examples (
  id        int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  route     text NOT NULL,
  user_text text NOT NULL,
  reply     json NOT NULL  -- не jsonb: тот переставляет ключи, а модель повторяет порядок примера
);

-- Пишет шлюз модели: ровно то, что ушло в модель, и ровно то, что вернулось.
CREATE TABLE agent.model_calls (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  request_id      text NOT NULL,
  conversation_id text NOT NULL,
  mode            text NOT NULL,
  model           text NOT NULL,
  request         json NOT NULL,  -- не jsonb: выгрузка должна повторять запрос с тем же порядком ключей
  status          int  NOT NULL,
  reply           text,
  tokens_in       int,
  tokens_out      int,
  duration_ms     int  NOT NULL,
  at              timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX model_calls_by_request ON agent.model_calls (request_id, id);

-- Отметка «этап закончен». Длительность — время от прошлой отметки, поэтому сумма этапов равна времени ответа.
CREATE FUNCTION agent.mark(p_request text, p_stage text, p_outcome text DEFAULT 'ok', p_error text DEFAULT NULL,
                           p_route text DEFAULT NULL, p_model text DEFAULT NULL, p_prompt text DEFAULT NULL)
RETURNS void LANGUAGE sql AS $$
  INSERT INTO agent.stage_log (request_id, conversation_id, route, prompt_version, model, stage, duration_ms,
                               outcome, error_code)
  SELECT p_request, i.conversation_id, p_route, p_prompt, p_model, p_stage,
         round(extract(epoch FROM clock_timestamp()
               - coalesce((SELECT max(at) FROM agent.stage_log s WHERE s.request_id = p_request), i.received_at)) * 1000),
         p_outcome, p_error
  FROM agent.inbox_events i WHERE i.request_id = p_request;
$$;

-- Память узла AI Agent. Создаём заранее: сам узел делает это при первом разговоре, и два первых сразу мешают друг другу.
CREATE TABLE IF NOT EXISTS agent_chat_history (
  id         serial PRIMARY KEY,
  session_id varchar(255) NOT NULL,
  message    jsonb NOT NULL
);
