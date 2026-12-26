//#include money.js
// «Продлили» пишем только по записи из CRM, которая совпала с предложением клиента.
const offer = $('Предложение ещё действует?').first().json;
const { status, record } = $json;
const same = status === 'confirmed' && record.account_id === offer.account_id && record.plan_code === offer.plan_code
  && record.seats === offer.seats && record.months === offer.months && record.total === offer.total;
if (!same) {
  const reason = status === 'confirmed' ? 'crm_record_differs' : status === 'rejected' ? 'crm_rejected' : 'write_result_unknown';
  return [{ json: { route: 'handoff', reason, state: {} } }];
}
return [{ json: { route: 'renewal', state: {}, answer: `Продлили: ${record.seats} ${seatsWord(record.seats)} на ${record.months} мес., `
  + `${rub(record.total)}. Номер в CRM: ${record.renewal_id}.` } }];
