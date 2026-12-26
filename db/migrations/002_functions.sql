-- Расчёт цены. Функция только читает и ничего не угадывает: при конфликте возвращает статус без суммы.
CREATE FUNCTION agent.quote(p_plan text, p_seats int, p_months int)
RETURNS TABLE (status text, seat_month numeric, gross numeric, rule_code text, rule_title text,
               discount_percent numeric, discount_amount numeric, total numeric, price_version_id bigint)
LANGUAGE plpgsql STABLE AS $$
#variable_conflict use_column
DECLARE
  v_price agent.price_versions;
  v_rules agent.discount_rules[];
  v_rule  agent.discount_rules;
BEGIN
  IF p_seats IS NULL OR p_months IS NULL OR p_seats NOT BETWEEN 1 AND 500
     OR p_months NOT IN (1, 3, 6, 12, 24) THEN
    status := 'out_of_range'; RETURN NEXT; RETURN;
  END IF;
  SELECT * INTO v_price FROM agent.price_versions v WHERE v.plan_code = p_plan AND v.valid_to IS NULL;
  IF NOT FOUND THEN
    status := 'no_price'; RETURN NEXT; RETURN;
  END IF;
  SELECT array_agg(r) INTO v_rules
  FROM (SELECT d, rank() OVER (ORDER BY d.priority DESC) AS place
        FROM agent.discount_rules d
        WHERE d.active AND (d.plan_code IS NULL OR d.plan_code = p_plan)
          AND p_seats BETWEEN d.min_seats AND d.max_seats
          AND (d.months IS NULL OR d.months = p_months)) x(r, place)
  WHERE place = 1;
  IF cardinality(v_rules) > 1 THEN
    status := 'rule_conflict'; RETURN NEXT; RETURN;
  END IF;
  v_rule := v_rules[1];
  status := 'ok';
  seat_month := v_price.seat_month;
  price_version_id := v_price.price_version_id;
  gross := v_price.seat_month * p_seats * p_months;
  rule_code := v_rule.rule_code;
  rule_title := v_rule.title;
  discount_percent := coalesce(v_rule.percent, 0);
  total := round(gross * (100 - discount_percent) / 100, 2);
  discount_amount := gross - total;
  RETURN NEXT;
END $$;

CREATE FUNCTION agent.publish_price(p_plan text, p_seat_month numeric) RETURNS bigint
LANGUAGE sql AS $$
  UPDATE agent.price_versions SET valid_to = clock_timestamp() WHERE plan_code = p_plan AND valid_to IS NULL;
  INSERT INTO agent.price_versions (plan_code, seat_month) VALUES (p_plan, p_seat_month)
  RETURNING price_version_id;
$$;

-- Приём доставки. process: обрабатывать; in_progress: уже обрабатывается; replay: вернуть ответ.
CREATE FUNCTION agent.accept_event(p_event text, p_conversation text, p_contact text, p_text text, p_execution text)
RETURNS TABLE (decision text, request_id text, answer text, attempt int)
LANGUAGE plpgsql AS $$
#variable_conflict use_column
DECLARE
  v_lease constant interval := interval '60 seconds';
  v_row agent.inbox_events;
BEGIN
  INSERT INTO agent.conversations (conversation_id, contact_id) VALUES (p_conversation, p_contact)
  ON CONFLICT (conversation_id) DO NOTHING;

  INSERT INTO agent.inbox_events AS i (event_id, request_id, conversation_id, text, execution_id, lease_until)
  VALUES (p_event, 'req-' || gen_random_uuid(), p_conversation, p_text, p_execution, clock_timestamp() + v_lease)
  ON CONFLICT (event_id) DO UPDATE
    SET execution_id = excluded.execution_id, attempt = i.attempt + 1, lease_until = excluded.lease_until
    WHERE i.status = 'processing' AND i.lease_until < clock_timestamp()
  RETURNING i.* INTO v_row;
  IF FOUND THEN
    RETURN QUERY SELECT 'process', v_row.request_id, NULL::text, v_row.attempt;
    RETURN;
  END IF;

  SELECT * INTO v_row FROM agent.inbox_events i WHERE i.event_id = p_event;
  RETURN QUERY SELECT CASE v_row.status WHEN 'done' THEN 'replay' ELSE 'in_progress' END,
                      v_row.request_id, v_row.answer, v_row.attempt;
END $$;

-- Ответ пишет только текущий владелец аренды: опоздавший первый запуск ничего не затрёт.
CREATE FUNCTION agent.finish_event(p_request text, p_execution text, p_answer text, p_route text) RETURNS boolean
LANGUAGE sql AS $$
  WITH done AS (
    UPDATE agent.inbox_events
    SET status = 'done', answer = p_answer, route = p_route, answered_at = clock_timestamp()
    WHERE request_id = p_request AND execution_id = p_execution AND status = 'processing'
    RETURNING 1)
  SELECT EXISTS (SELECT 1 FROM done);
$$;
