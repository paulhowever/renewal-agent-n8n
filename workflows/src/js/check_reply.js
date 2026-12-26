// Ответ модели — недоверенный текст. Дальше проходят только известные намерения и поля нужных типов.
const INTENTS = ['renewal', 'tariff', 'new_lead', 'meeting', 'confirm', 'decline', 'human', 'opt_out', 'other'];
const INTS = ['seats', 'months'];
const TEXTS = ['plan', 'company', 'contact', 'date', 'time', 'timezone'];
const { statusCode, body } = $json;
const fail = (error_code) => [{ json: { valid: false, error_code, intent: null, slots: null, model: body?.model ?? null } }];

if (statusCode !== 200) return fail(statusCode ? `model_http_${statusCode}` : 'model_unreachable');

let data;
try {
  data = JSON.parse(body.choices[0].message.content);
} catch (e) {
  return fail('invalid_model_json');
}
if (data === null || typeof data !== 'object' || !INTENTS.includes(data.intent)) return fail('invalid_model_json');

const slots = {};
for (const key of INTS) {
  const value = data[key] ?? null;
  if (value !== null && !Number.isInteger(value)) return fail('invalid_model_json');
  slots[key] = value;
}
for (const key of TEXTS) {
  const value = data[key] ?? null;
  if (value !== null && typeof value !== 'string') return fail('invalid_model_json');
  slots[key] = value === null || value.trim() === '' ? null : value.trim();
}
return [{ json: { valid: true, error_code: null, intent: data.intent, slots, model: body.model } }];
