// Намерение и место в разговоре -> маршрут. Модель маршрут не выбирает.
const { valid, error_code, intent, slots } = $json;
const { state, opted_out } = $('Прочитать разговор').first().json;
const to = (route, reason = null) => [{ json: { route, reason, intent, slots, state } }];

if (opted_out) return to('handoff', 'opted_out_contact_wrote');
if (!valid) return to('handoff', error_code);

const direct = { renewal: 'renewal', tariff: 'tariff_answer', new_lead: 'new_lead', meeting: 'meeting', opt_out: 'opt_out' };
if (intent === 'human') return to('handoff', 'client_asked');
if (direct[intent]) return to(direct[intent]);

// confirm, decline, other: смысл зависит от того, чего бот сейчас ждёт.
const waiting = [['renewal', 'renewal'], ['meeting', 'meeting'], ['lead', 'new_lead']]
  .find(([prefix]) => (state.awaiting ?? '').startsWith(prefix));
if (waiting) return to(waiting[1]);
// Соглашаться не с чем, но условия названы: это новая просьба продлить.
if (intent === 'confirm' && (slots.seats || slots.months)) return to('renewal');
return state.unclear ? to('handoff', 'not_understood') : to('clarify');
