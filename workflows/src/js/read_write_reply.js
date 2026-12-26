// Ответ на запись. Повторять вслепую нельзя: всё, что не ясный успех и не ясный отказ, проверяется чтением.
const s = $json.statusCode;
if (s === 200 || s === 201) return [{ json: { next: 'done', status: 'confirmed', record: $json.body, error_code: null } }];
if (s === 409 || s === 422) return [{ json: { next: 'done', status: 'rejected', record: null, error_code: `crm_http_${s}` } }];
return [{ json: { next: 'read', status: 'unknown', record: null, error_code: s ? `crm_http_${s}` : 'crm_no_reply' } }];
