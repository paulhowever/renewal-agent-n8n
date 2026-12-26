// Запрос к модели: правила из PostgreSQL, примеры, до трёх прошлых реплик и новая реплика.
const c = $json;
if (!c.system_text) throw new Error('нет действующего промпта');
const { text } = $('Вход').first().json;
const messages = [{ role: 'system', content: c.system_text }];
for (const e of c.examples ?? []) {
  messages.push({ role: 'user', content: e.text }, { role: 'assistant', content: JSON.stringify(e.reply) });
}
for (const h of c.history) {
  messages.push({ role: 'user', content: h.text }, { role: 'assistant', content: h.answer });
}
messages.push({ role: 'user', content: text });

const nullable = (type) => ({ type: [type, 'null'] });
const properties = {
  intent: { type: 'string', enum: ['renewal', 'tariff', 'new_lead', 'meeting', 'confirm', 'decline', 'human', 'opt_out', 'other'] },
  seats: nullable('integer'), months: nullable('integer'),
  plan: nullable('string'), company: nullable('string'), contact: nullable('string'),
  date: nullable('string'), time: nullable('string'), timezone: nullable('string'),
};
return [{ json: {
  messages, max_tokens: 160, temperature: 0,
  response_format: { type: 'json_schema', json_schema: { name: 'message', strict: true,
    schema: { type: 'object', properties, required: Object.keys(properties), additionalProperties: false } } },
} }];
