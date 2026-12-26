//#include text.js
// Новый лид: берём только то, что клиент сам написал, и спрашиваем недостающее одним вопросом.
const { text, intent, slots, state } = $('Вход').first().json;
const { low, spoken } = read(text);
if (intent === 'decline' || /не (надо|нужн|буд)|передума/.test(low)) {
  return [{ json: { ready: false, route: 'new_lead', state: {}, answer: 'Хорошо, заявку не оформляю. Если понадобится, напишите.' } }];
}
const said = (value) => value !== null && low.includes(value.toLowerCase().replace(/ё/g, 'е'));
const lead = {
  company: said(slots.company) ? slots.company : state.company ?? null,
  contact: said(slots.contact) ? slots.contact : state.contact ?? null,
  seats: slots.seats > 0 && spoken(slots.seats) ? slots.seats : state.seats ?? null,
};
const missing = [
  lead.company === null && 'как называется компания',
  lead.contact === null && 'как вас зовут',
  lead.seats === null && 'сколько нужно мест',
].filter(Boolean);
if (missing.length === 0) return [{ json: { ready: true, lead, state: lead } }];
const learned = ['company', 'contact', 'seats'].some((k) => lead[k] !== (state[k] ?? null));
const tries = learned ? 1 : (state.tries ?? 0) + 1;
if (tries > 2) return [{ json: { ready: false, route: 'handoff', reason: 'not_understood', state } }];
return [{ json: { ready: false, route: 'new_lead', state: { awaiting: 'lead_fields', ...lead, tries },
  answer: `Помогу подключиться. Напишите, пожалуйста: ${missing.join(', ')}.` } }];
