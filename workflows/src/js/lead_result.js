const { status, record } = $json;
if (status !== 'confirmed') {
  return [{ json: { route: 'handoff', state: {}, reason: status === 'rejected' ? 'crm_rejected' : 'write_result_unknown' } }];
}
return [{ json: { route: 'new_lead', state: {},
  answer: `Записал заявку ${record.lead_id}: ${record.company}, ${record.contact}, мест: ${record.seats}. Менеджер свяжется с вами.` } }];
