"""Source-backed, advisory claim review. Never accepts cases or sends messages."""
import hashlib
import json
from pathlib import Path

VERSION = '2026-11-24.1'
BASE = 'https://www.metlife.com.mx/tramites-y-servicios/tramites-de-seguros-de-gastos-medicos/'
SOURCES = {'reembolso_gmm': BASE+'reembolso/', 'cirugia_programada_gmm': BASE+'cirugia-programada/',
           'pago_directo_gmm': BASE+'ingreso-hospitalitario/'}
CM_URL = BASE+'programa-case-management/'
SOURCE_RECORDS = {s['url']: s for s in json.loads((Path(__file__).resolve().parents[1] / 'assets/metlife_claim_review/sources.json').read_text())['sources']}
# A rule's conditions use three-valued logic: None means operation must resolve it.
# Labels match existing upload categories; matching a label is not validation.
def eq(key, value): return ('eq', key, value)
def both(*args): return ('all', *args)
def either(*args): return ('any', *args)

def condition(data, expr):
    if expr is None: return True
    if expr[0] == 'eq':
        value = data.get(expr[1])
        return None if value is None or value == '' else value == expr[2]
    values = [condition(data, x) for x in expr[1:]]
    if expr[0] == 'all':
        return False if False in values else None if None in values else True
    return True if True in values else None if None in values else False


def rules(workflow):
    if workflow not in SOURCES: return []
    reimbursement = workflow == 'reembolso_gmm'
    surgery = workflow == 'cirugia_programada_gmm'
    direct = workflow == 'pago_directo_gmm'
    initial = eq('claim_stage','initial')
    # Phase awareness keeps admission documentation separate from hospital stay.
    stay = either(eq('hospital_phase','stay'), eq('hospital_phase','discharge')) if direct else None
    rows = []
    def add(id, label, when=None, section='Documentación', instruction='Revisar contenido, firmas y personas; la presencia del archivo no acredita cumplimiento.'):
        rows.append({'id':id,'label':label,'condition':when,'source_section':section,'instruction':instruction})
    add('claim','Solicitud de reclamación GMM firmada',stay, instruction='Titular en reembolso/cirugía; afectado o familiar responsable durante estancia. Confirmar firmas aplicables.')
    add('medical','Informe médico firmado por cada médico tratante',stay,instruction='Revisar todos los médicos. En complementos de reembolso/cirugía, actualización semestral; decisiones clínicas corresponden al médico y MetLife.')
    if reimbursement or surgery:
        add('address','Comprobante de domicilio',instruction='Revisar fecha y domicilio; antigüedad máxima de tres meses según la página.')
    add('holder_id','Identificación oficial del titular',None if direct else initial)
    add('patient_id','Identificación oficial del paciente',eq('patient_minor',False) if direct else both(initial,eq('patient_minor',False)))
    add('holder_curp','CURP del titular',both(initial,stay) if direct else initial)
    add('patient_curp','CURP del paciente',both(initial,eq('patient_has_curp',True),stay) if direct else both(initial,eq('patient_has_curp',True)))
    add('birth','Acta de nacimiento del paciente',both(initial,eq('patient_minor',True),eq('patient_has_curp',False)))
    add('parents','Identificación de los padres o representantes',both(initial,eq('patient_minor',True),eq('patient_has_curp',False)))
    add('studies','Resultados e interpretación de estudios',stay if direct else eq('includes_studies',True))
    if not direct: add('histology','Reporte histopatológico',eq('includes_histopathology',True))
    add('fees','Presupuesto y aceptación de honorarios en informe médico',both(eq('doctors_in_network',False),eq('doctors_accept_tariff',True)))
    if reimbursement:
        add('invoices_pdf','Facturas PDF',instruction='Comparar titular, RFC no genérico, importes y conceptos con XML.')
        add('invoices_xml','Facturas XML')
        add('prescription','Receta médica desglosada',eq('includes_medicines',True))
        add('breakdown','Desglose de gastos por concepto y costo unitario',eq('invoices_itemized',False))
        bank = either(initial,both(eq('claim_stage','complement'),eq('bank_changed',True)))
        add('bank','Estado de cuenta bancario',bank,instruction='Primera hoja, nombre, CLABE y fecha; hasta tres meses. No sustituir por pantallazo.')
        add('bank_contract','Contrato de la cuenta bancaria',both(bank,eq('bank_holder_complete',False)))
    if surgery or direct:
        add('consent','Consentimiento informado firmado',eq('has_surgery_pass',False) if direct else None)
    if not direct: add('digital_identity','Fotografías del titular sosteniendo identificación por ambos lados',eq('digital_signature',True))
    if direct:
        add('credential','Credencial de MetLife',section='Ingreso hospitalario')
        add('clinical_file','Expediente clínico completo',stay,section='Estancia hospitalaria')
        add('mp','Actas del Ministerio Público',eq('mp_required',True),section='Estancia hospitalaria')
        add('discharge','Nota de alta firmada',eq('hospital_phase','discharge'),section='Egreso hospitalario')
        add('hospital_bill','Estado de cuenta hospitalario y desglose',eq('hospital_phase','discharge'),section='Egreso hospitalario')
    return rows


def fingerprint(data, documents):
    payload = {'version':VERSION,'source_records':SOURCE_RECORDS,'data':data,'documents':sorted((d['id'],d.get('sha256',''),d.get('kind',''),json.dumps(d.get('extraction_reviews',[]),sort_keys=True)) for d in documents)}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def discrepancies(documents):
    """Compare only explicit operator assignments, never inferred identities."""
    groups = {}
    for doc in documents:
        latest = {r['candidate_id']:r for r in doc.get('extraction_reviews', [])}
        for r in latest.values():
            if r['decision'] == 'rejected' or r.get('document_sha256') != doc.get('sha256'):
                continue
            key = (r['role'], r['person'].strip().casefold(), r['original']['field'])
            groups.setdefault(key, []).append({'document_id':doc['id'], 'page':r['original']['page'],
                                               'value':r['value'], 'person':r['person']})
    return [{'role':key[0], 'person':values[0]['person'], 'field':key[2], 'evidence':values,
             'status':'requires_operator_review'} for key, values in groups.items()
            if len({v['value'].strip().casefold() for v in values}) > 1]


def assess(data, documents, history=()):
    workflow = data.get('workflow')
    if workflow not in SOURCES: return None
    stamp = fingerprint(data,documents)
    decisions = {e['rule_id']:e for e in history if e.get('action')=='claim_check_reviewed' and e.get('assessment_fingerprint')==stamp}
    rows = []
    for rule in rules(workflow):
        applies = condition(data,rule['condition'])
        matching = [d['id'] for d in documents if d.get('kind') == rule['label']]
        state = 'not_applicable' if applies is False else 'needs_context' if applies is None else 'attached_unverified' if matching else 'not_located'
        rows.append({**rule,'applies':applies,'status':state,'document_ids':matching,'review':decisions.get(rule['id']),
                     'source_url':SOURCES[workflow],'verified_on':'2026-11-24','source_sha256':SOURCE_RECORDS[SOURCES[workflow]]['html_sha256']})
    return {'version':VERSION,'fingerprint':stamp,'mode':'assisted_only','rules':rows,'discrepancies':discrepancies(documents),
            'notice':'Recepción de documentos llenados por cliente y médicos. No localizar un archivo no acredita un faltante: operación debe verificar el expediente. Esta revisión no acepta ni envía el trámite.',
            'case_management':{'id':'case_management','source_url':CM_URL,'verified_on':'2026-11-24',
               'review':decisions.get('case_management'),
               'notice':'Considerar Case Management solo con diagnóstico documentado del paciente y revisado por operación; no usar antecedentes familiares, negaciones o sospechas. MetLife valida incorporación y el asegurado acepta. No es requisito del trámite.',
               'agent_message':'Recuerda consultar Case Management: podría ofrecer acompañamiento y coordinación de servicios autorizados. Revisa los criterios oficiales y solicita evaluación a MetLife. La participación requiere aceptación del asegurado.'},
            'automatic_acceptance':False,'automatic_notifications':False}
