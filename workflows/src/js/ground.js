//#include text.js
// Сверяем разбор модели со словами клиента: числа, которых он не писал, дальше не идут.
const checked = $('Проверить ответ модели').last().json;
const conversation = $('Прочитать разговор').first().json;
if (!checked.valid) return [{ json: { ...checked, conversation } }];

const { has, ground } = read($('Вход').first().json.text);
const PERSON = ['менеджер', 'человек', 'людьми', 'людей', 'сотрудник', 'оператор', 'специалист', 'жив', 'поддержк', 'соедин', 'позов', 'переключ'];
// «Подумаем» модель иногда читает как просьбу позвать человека. Если ждём согласия, верим словам.
const doubt = checked.intent === 'human' && conversation.state.awaiting && !has(...PERSON);
return [{ json: { ...checked, intent: doubt ? 'other' : checked.intent,
  slots: { ...checked.slots, ...ground(checked.slots) }, conversation } }];
