// У агента нет явного маршрута. Для отчёта он выводится из последнего вызванного инструмента.
const ROUTE = { calculate_price: 'renewal', create_renewal: 'renewal', find_renewal: 'renewal', get_tariffs: 'tariff_answer',
  create_lead: 'new_lead', free_slots: 'meeting', book_slot: 'meeting', find_booking: 'meeting', handoff: 'handoff', opt_out: 'opt_out' };
const tools = ($json.intermediateSteps ?? []).map((s) => s.action.tool);
return [{ json: { answer: $json.output, route: ROUTE[tools.at(-1)] ?? 'none', tools } }];
