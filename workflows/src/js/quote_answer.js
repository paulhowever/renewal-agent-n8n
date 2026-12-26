//#include money.js
const q = $('Цена и скидка').first().json;
const t = $('Условия продления').first().json;
const offer = $json;
const sum = `${rub(q.seat_month)} × ${t.seats} × ${t.months} = ${rub(q.gross)}`;
const discount = Number(q.discount_percent) > 0
  ? ` Скидка ${Number(q.discount_percent)} % (${q.rule_title}): −${rub(q.discount_amount)}.` : '';
const seen = $('Предложение ещё действует?').isExecuted ? $('Предложение ещё действует?').first().json : null;
const changed = !seen ? '' : seen.status === 'open' && !seen.unseen ? 'Цена изменилась, прежний расчёт не действует. '
  : 'Показываю расчёт ещё раз, прежний уже не действует. ';
const step = t.seats === t.client.seats ? '' : ` (сейчас ${t.client.seats}, станет ${t.seats})`;
const answer = `${changed}Тариф «${q.plan_title}», ${t.seats} ${seatsWord(t.seats)}${step}, ${t.months} мес.: ${sum}.${discount}`
  + ` Итого ${rub(offer.total)}. Оформляем продление?`;
return [{ json: { answer, route: 'renewal', state: { awaiting: 'renewal_consent', seats: t.seats, months: t.months,
  plan_code: t.plan_code, offer_id: offer.offer_id } } }];
