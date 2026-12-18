"""Overlay document-backed records without changing uploaded spreadsheets."""
from database import SuraDocumentRecord, SuraRenewalStatus

def with_documents(db, policies):
    result={k:dict(v) for k,v in policies.items()}
    for record in db.query(SuraDocumentRecord).all():
        doc=dict(record.summary)
        delivery=(getattr(record, 'evidence', None) or {}).get('delivery', {})
        if delivery.get('status') == 'sent':
            doc['sent_at']=delivery.get('sent_at')
            doc['sent_to']=delivery.get('recipients', [])
            doc['sent_cc']=delivery.get('cc_recipients', [])
            doc['delivery_status']='Enviada automáticamente al prospectador' if delivery.get('target') == 'prospector' else 'Enviada automáticamente al cliente'
            if not any('cancelad' in s.lower() for s in doc.get('statuses', [])):
                doc['statuses']=[doc['delivery_status']]
        elif doc.get('statuses') == ['Documentación de renovación recibida']:
            from services.sura_delivery_eligibility import delivery_eligibility
            doc['statuses']=['Pendiente de envío']
            if delivery.get('status') in {'sending', 'delivery_uncertain'}:
                doc['pending_reason']='Confirmar el resultado del envío anterior antes de reintentar'
            else:
                try:
                    delivery_eligibility(db, record)
                    doc['pending_reason']='Programada para el próximo envío diario'
                except ValueError as exc:
                    doc['pending_reason']=str(exc)
        manual = (getattr(record, 'evidence', None) or {}).get('manual_delivery', {})
        if manual.get('status') == 'sent' and (manual.get('start_date'), manual.get('end_date')) == (doc['start_date'], doc['end_date']):
            doc['sent_at'] = manual['sent_at']
            doc['sent_to'] = manual.get('recipients', [])
        confirmation=(getattr(record, 'evidence', None) or {}).get('renewal_confirmation', {})
        if confirmation.get('kind') == 'new_business':
            doc['statuses']=['Emisión nueva — gestión manual']
            doc['operation_type']='new_business'
            doc['pending_reason']='No corresponde envío automático de renovación'
            if delivery.get('status') == 'sent':
                doc['warnings']=[*doc.get('warnings', []), 'Enviada anteriormente como renovación por error; emisión nueva confirmada.']
        # Cancellation is tied to this exact full policy, never to a client's other policies.
        result[record.id]={**result.get(record.id,{}),**doc}
    return apply_statuses(db, result)


def apply_statuses(db, result):
    for override in db.query(SuraRenewalStatus).all():
        policy = result.get(override.policy_id)
        if policy and (policy['start_date'], policy['end_date']) == (override.start_date, override.end_date):
            policy['statuses'] = [override.status]
            policy.pop('pending_reason', None)
    return result


def review_document(db, entry, content, filename):
    """Recognize an already reviewed PDF instead of reporting a missing legacy match."""
    import hashlib
    from parsers.sura_emision import digest
    from database import SuraPolicyClient
    record=db.get(SuraDocumentRecord,digest(tuple(entry['key'].split('-'))))
    if not record or record.evidence.get('sha256')!=hashlib.sha256(content).hexdigest():
        return None
    summary=record.summary
    link=db.get(SuraPolicyClient,record.id)
    client=link.client if link else None
    return [{'poliza_sura':entry['key'],'contratante_sura':entry['contractor'],
        'inicio_sura':str(entry['start']),'fin_sura':str(entry['end']),
        'resultado':summary['statuses'][0], 'poliza_crm':entry['key'],
        'cliente_crm':client.full_name if client else '', 'rfc_crm':client.rfc if client else '',
        'rfc_coincide_pdf':'Sí' if client and client.rfc and client.rfc==record.evidence.get('rfc') else 'No confirmado',
        'detalle':'Documento previamente registrado con evidencia PDF. No se exige antecedente EMI ACUM. '+ ' '.join(summary.get('warnings',[])),
        'archivo':filename}]
