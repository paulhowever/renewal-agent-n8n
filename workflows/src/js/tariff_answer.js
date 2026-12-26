//#include money.js
// Ответ о тарифе: цены из PostgreSQL, состояние разговора не трогаем — вопрос мог прозвучать посреди продления.
const { plans, quote } = $json;
const { state, slots } = $('Вход').first().json;
const say = (answer) => [{ json: { route: 'tariff_answer', state, answer } }];

if (quote && quote.status !== 'ok') return [{ json: { route: 'handoff', reason: quote.status, state } }];
const plan = plans.find((p) => p.plan_code === slots.plan);
if (quote) {
  const discount = Number(quote.discount_percent) > 0 ? ` со скидкой ${Number(quote.discount_percent)} % (${quote.rule_title})` : '';
  const other = [['plan_code', slots.plan], ['seats', slots.seats], ['months', slots.months]].some(([k, v]) => state[k] !== v);
  if (state.awaiting === 'renewal_consent' && other) state.compared = true;
  return say(`Тариф «${plan.title}», ${slots.seats} ${seatsWord(slots.seats)}, ${slots.months} мес.: ${rub(quote.total)}${discount}.`);
}
const line = (p) => `«${p.title}» — ${rub(p.seat_month)} за место в месяц. ${p.description}.`;
return say(plan ? line(plan) : plans.map(line).join('\n'));
