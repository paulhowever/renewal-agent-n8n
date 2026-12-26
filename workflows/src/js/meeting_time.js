//#include text.js
// Дату, время и часовой пояс разбирает код. Пояс не угадываем: без него «15:00» ничего не значит.
const { text, slots, ...turn } = $('Вход').first().json;
// Второй заход: выбранное время заняли, пока клиент отвечал.
const lost = $('Итог брони').isExecuted;
const intent = lost ? 'meeting' : turn.intent;
const state = lost ? $('Итог брони').first().json.state : turn.state;
const say = (answer, next) => [{ json: { step: 'talk', route: 'meeting', answer, state: next } }];
if ($json.statusCode !== 200) return [{ json: { step: 'handoff', route: 'handoff', reason: 'calendar_unavailable', state } }];

const { low, words, has, spoken, clearYes } = read(text);
const raw = text.toLowerCase();
const { now, slots: free } = $json.body;
if (intent === 'decline') return say('Хорошо, встречу не назначаю.', {});

// Начало слова, а не кусок: «омск» содержит «мск».
const ZONES = { 'Europe/Moscow': ['москв', 'москов', 'мск', 'петербург', 'санкт', 'питер', 'спб', 'казан', 'сочи', 'краснодар', 'ростов', 'воронеж'],
  'Europe/Kaliningrad': ['калининград'], 'Europe/Samara': ['самар', 'ижевск'], 'Europe/Saratov': ['саратов'], 'Asia/Yekaterinburg': ['екатеринбург',
    'екб', 'челябинск', 'уфа', 'уфе', 'уфы', 'уфимск', 'перм', 'тюмен', 'оренбург'], 'Asia/Omsk': ['омск'], 'Asia/Novosibirsk': ['новосибирск', 'нск'],
  'Asia/Tomsk': ['томск'], 'Asia/Barnaul': ['барнаул'], 'Asia/Krasnoyarsk': ['красноярск'], 'Asia/Irkutsk': ['иркутск', 'улан'],
  'Asia/Yakutsk': ['якутск', 'благовещенск'], 'Asia/Vladivostok': ['владивосток', 'хабаровск'], 'Asia/Magadan': ['магадан'],
  'Asia/Kamchatka': ['петропавловск', 'камчат'] };
const shift = /мск\s*([+-])\s*(\d{1,2})/.exec(raw);
const offset = shift && 3 + Number(shift[1] + shift[2]);  // «мск+2» — это UTC+5; в базе поясов знак обратный
const zone = (shift && (offset === 0 ? 'Etc/GMT' : `Etc/GMT${offset > 0 ? '-' : '+'}${Math.abs(offset)}`))
  || (/нижн\S* новгород/.test(low) && 'Europe/Moscow')
  || (/(^|[^а-я])чит[аеыу]([^а-я]|$)/.test(low) && 'Asia/Yakutsk')
  || Object.entries(ZONES).find(([, stems]) => has(...stems))?.[0] || state.timezone || null;

const parts = (iso, tz) => Object.fromEntries(new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit',
  day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date(iso)).map((p) => [p.type, p.value]));
const day = (iso, tz) => { const p = parts(iso, tz); return `${p.year}-${p.month}-${p.day}`; };
const clock = (iso, tz) => { const p = parts(iso, tz); return `${p.hour}:${p.minute}`; };
const DAYS = ['воскресенье', 'понедельник', 'вторник', 'среда', 'четверг', 'пятница', 'суббота'];
const STEMS = ['воскресен', 'понедельник', 'вторник', 'сред', 'четверг', 'пятниц', 'суббот'];
const MONTHS = ['январ', 'феврал', 'март', 'апрел', 'ма', 'июн', 'июл', 'август', 'сентябр', 'октябр', 'ноябр', 'декабр'];
const OF = ['января', 'февраля', 'марта', 'апреля', 'мая', 'июня', 'июля', 'августа', 'сентября', 'октября', 'ноября', 'декабря'];
const plus = (date, n) => new Date(Date.parse(`${date}T00:00:00Z`) + n * 864e5).toISOString().slice(0, 10);
const show = (iso, tz) => {
  const d = day(iso, tz);
  const other = tz === 'Europe/Moscow' ? 'по Москве' : `вашего времени, ${clock(iso, 'Europe/Moscow')} по Москве`;
  return `${DAYS[new Date(`${d}T00:00:00Z`).getUTCDay()]}, ${Number(d.slice(8))} ${OF[Number(d.slice(5, 7)) - 1]}, ${clock(iso, tz)} ${other}`;
};

// День из слов клиента.
const today = day(now, zone ?? 'Europe/Moscow');
let date = state.date ?? null;
const weekday = STEMS.findIndex((s) => has(s));
const named = low.match(/(\d{1,2})\s+([а-я]+)/g)?.map((m) => m.split(/\s+/)).map(([d, w]) => [d, MONTHS.findIndex((s) => w.startsWith(s))])
  .find(([, m]) => m >= 0) ?? null;
// «18.01» — дата, а «в 16.00» и «в 10.30» — время.
const dotted = [...low.matchAll(/(^|[^\d.])(\d{1,2})\.(\d{2})(?!\d)/g)]
  .find((m) => !/(^|\s)(в|к|с|до)\s$/.test(low.slice(0, m.index + m[1].length)) && m[3] >= 1 && m[3] <= 12 && m[2] >= 1 && m[2] <= 31);
const can = (w) => has(w) && !new RegExp(`(^|\\s)${w} (не|никак)`).test(low);  // «завтра не могу»
if (can('послезавтра')) date = plus(today, 2);
else if (can('завтра')) date = plus(today, 1);
else if (can('сегодня')) date = today;
else if (named || dotted) {
  const [d, m] = named ? [Number(named[0]), named[1] + 1] : [Number(dotted[2]), Number(dotted[3])];
  date = `${today.slice(0, 4)}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
} else if (weekday >= 0) {
  const from = new Date(`${today}T00:00:00Z`).getUTCDay();
  date = plus(today, ((weekday - from + 7) % 7) || 7);
}

// Время от модели, если его час есть в тексте («в 3 дня» — это 15:00).
let time = state.time ?? null;
const hm = /^(\d{1,2}):(\d{2})$/.exec(slots.time ?? '');
if (hm && (spoken(Number(hm[1])) || words.includes(hm[1]) || (Number(hm[1]) > 12 && spoken(Number(hm[1]) - 12)))) {
  time = `${hm[1].padStart(2, '0')}:${hm[2]}`;
}

const base = { timezone: zone, date, time };
if (zone === null) return say('В каком вы городе или часовом поясе? Подберу время по вашим часам.', { awaiting: 'meeting_timezone', ...base });

const propose = (slot) => say(`Свободно: ${show(slot.starts_at, zone)}. Записываю?`,
  { awaiting: 'meeting_consent', ...base, slot_id: slot.slot_id, starts_at: slot.starts_at });
const offer = (lead) => {
  const target = date ? Date.parse(`${date}T${time ?? '12:00'}:00Z`) : Date.parse(now);
  const near = [...free].sort((a, b) => Math.abs(Date.parse(a.starts_at) - target) - Math.abs(Date.parse(b.starts_at) - target))
    .slice(0, 3).sort((a, b) => Date.parse(a.starts_at) - Date.parse(b.starts_at));
  if (near.length === 0) return [{ json: { step: 'handoff', route: 'handoff', reason: 'no_free_slots', state } }];
  const list = near.map((s, i) => `${i + 1}) ${show(s.starts_at, zone)}`).join('; ');
  return say(`${lead}${list}. Какое выбираете?`, { awaiting: 'meeting_slot', timezone: zone, date: null, time: null, options: near.map((s) => s.slot_id) });
};

// День уже сверен (newWish), поэтому из реплики его убираем: иначе «в 12» совпало бы с 12-м числом.
const seen = { numbers: (state.time ?? '').split(':').filter(Boolean).map(Number), months: null };
const noDay = low.replace(/\d{1,2}\s+(январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)[а-я]*|(послезавтра|завтра|сегодня)/g, ' ')
  .replace(/(воскресен|понедельник|вторник|сред|четверг|пятниц|суббот)[а-я]*/g, ' ');
const newWish = date !== (state.date ?? null) || time !== (state.time ?? null);
if (state.awaiting === 'meeting_consent' && !newWish) {
  if (['confirm', 'meeting'].includes(intent) && read(noDay).clearYes(seen)) return [{ json: { step: 'book', route: 'meeting', state, when: show(state.starts_at, state.timezone) } }];
  return say('Пока не записал. Если время подходит, напишите «Подтверждаю», или назовите другое.', state);
}
if (state.awaiting === 'meeting_slot' && !(date && time)) {
  const pick = [['перв', 1], ['втор', 2], ['трет', 3]].find(([s, n]) => has(s) || (words.length <= 3 && words.includes(String(n))));
  const byTime = time && state.options.map((id) => free.find((s) => s.slot_id === id)).filter((s) => s && clock(s.starts_at, zone) === time);
  const slot = pick ? free.find((s) => s.slot_id === state.options[pick[1] - 1]) : byTime?.length === 1 ? byTime[0] : null;
  if (slot) return propose(slot);
  if (pick) return offer('Это время уже заняли. ');
}
if (date && time) {
  const slot = free.find((s) => day(s.starts_at, zone) === date && clock(s.starts_at, zone) === time);
  return slot ? propose(slot) : offer('Это время занято или вне расписания. Ближайшее свободное: ');
}
return offer(lost ? 'Это время только что заняли. Свободно: ' : 'Ближайшее свободное время: ');
