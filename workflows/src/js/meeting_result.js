const { status, record } = $json;
const plan = $('Время встречи').first().json.state;
// Слот успели занять: это обычный отказ, клиенту нужен другой выбор, а не менеджер.
if (status === 'rejected') return [{ json: { taken: true, state: { timezone: plan.timezone } } }];
if (status !== 'confirmed' || record.slot_id !== plan.slot_id) {
  return [{ json: { taken: false, route: 'handoff', state: {}, reason: status === 'confirmed' ? 'crm_record_differs' : 'write_result_unknown' } }];
}
const when = $('Время встречи').first().json.when;
return [{ json: { taken: false, route: 'meeting', state: {}, answer: `Записал: ${when}. Номер встречи: ${record.booking_id}.` } }];
