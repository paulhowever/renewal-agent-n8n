// Чтение по ключу операции: запись есть, записи точно нет или CRM молчит.
const s = $json.statusCode;
if (s === 200) return [{ json: { next: 'done', status: 'confirmed', record: $json.body, error_code: 'reply_lost_record_found' } }];
if (s === 404) return [{ json: { next: 'absent', status: 'unknown', record: null, error_code: 'crm_write_not_found' } }];
return [{ json: { next: 'silent', status: 'unknown', record: null, error_code: s ? `crm_http_${s}` : 'crm_no_reply' } }];
