//#include text.js
//#include seats.js
// Собирает условия продления и решает следующий шаг: спросить, посчитать, записать или закрыть.
const { text, intent, slots, state } = $('Вход').first().json;
const client = $json.body;
const said = read(text);
const { low, ground, clearYes } = said;
const out = (step, extra = {}) => [{ json: { step, client, state, ...extra } }];

if ($json.statusCode === 404) return out('handoff', { reason: 'unknown_client' });
if ($json.statusCode !== 200) return out('handoff', { reason: 'crm_unavailable' });

// Название тарифа, а не обычное слово: «наш бизнес вырос» тариф не меняет.
const NAMES = { start: 'старт', team: 'команд', business: 'бизнес' };
const planSaid = (stem) => new RegExp(`(тариф[а-я]*|план[а-я]*|(^|\\s)(на|в|с)|«|"|—) *[«"]?${stem}|^${stem}[а-я]*([,.—]|$)`).test(low)
  || new RegExp(`[^.!?\\s]\\s+${stem[0].toUpperCase()}${stem.slice(1)}`).test(text);

// Модель называет число, а итог это или прибавка, решают слова рядом. Убыль не считаем: «минус 2» от чего? Спросим.
const { seats: named, months } = ground(slots);
// Вопрос о местах стирает seats, поэтому число, известное до вопроса (из расчёта или от клиента), помним отдельно.
const before = state.seats ?? state.seats_before ?? null;
const kind = named === null ? null : seatsKind(named, client.seats, Boolean(before), said);
const unclear = kind === 'ask';  // не угадываем и не вычитаем, даже если раньше число мест было известно
const waiting = state.awaiting === 'renewal_consent';
let seats = null;
if (kind === 'total') seats = named;
else if (kind === 'more') seats = client.seats + named;
// Пока ждём согласия, «без изменений» относится к предложению, а не к текущей подписке.
else if (!waiting && /столько же|без изменений|как есть|как сейчас|(^|[^а-я])то же/.test(low)) seats = client.seats;
const plan = NAMES[slots.plan] && planSaid(NAMES[slots.plan]) ? slots.plan : null;

const next = {
  seats: unclear ? null : seats ?? state.seats ?? null,
  months: months ?? state.months ?? null,
  plan_code: plan ?? state.plan_code ?? client.plan_code,
};
const changed = (seats !== null && seats !== state.seats) || (months !== null && months !== state.months)
  || (plan !== null && plan !== (state.plan_code ?? client.plan_code));

// Третий раз подряд один и тот же вопрос не задаём: зовём человека.
const again = (step, extra, to) => {
  const tries = changed ? 1 : (state.tries ?? 0) + 1;
  return tries > 2 ? out('handoff', { reason: 'not_understood' }) : out(step, { ...extra, state: { ...to, tries } });
};

// «Нет, давайте 12 мест» — встречное предложение, а «20 мест не нужно» — отказ.
const refused = intent === 'decline' && (!changed || /не (надо|нужн)|передума|отказ/.test(low));
if (waiting && !changed && !unclear) {
  if (refused) return out('decline', next);
  // Согласие требует двух ключей: так поняла модель и так прямо сказал клиент.
  const known = { numbers: [state.seats], months: state.months };
  if (['confirm', 'renewal'].includes(intent) && clearYes(known)) {
    // После предложения клиент видел итог на других условиях: показываем ещё раз, на что он соглашается.
    return state.compared ? out('quote', next) : out('confirm', next);
  }
  return again('ask_consent', next, state);
}
if (refused) return out('decline', next);

const missing = next.seats === null ? 'seats' : next.months === null ? 'months' : null;
const kept = next.seats === null && before ? { seats_before: before } : {};
if (missing) return again('ask', { ...next, missing, unclear }, { awaiting: 'renewal_terms', ...next, ...kept });
return out('quote', next);
