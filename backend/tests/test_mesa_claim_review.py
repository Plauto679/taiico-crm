from services import mesa_claim_review as review


def row(data, key):
    return next(r for r in review.assess(data, [])['rules'] if r['id']==key)


def test_unknown_is_not_false_and_attachment_is_not_approval():
    data={'workflow':'reembolso_gmm'}
    assert row(data,'bank')['status']=='needs_context'
    assert row({**data,'claim_stage':'complement','bank_changed':False},'bank')['status']=='not_applicable'
    assert row({**data,'claim_stage':'initial'},'bank')['status']=='not_located'
    assessment=review.assess(data,[{'id':'d','kind':'Facturas PDF','sha256':'hash'}])
    assert next(r for r in assessment['rules'] if r['id']=='invoices_pdf')['status']=='attached_unverified'
    assert not assessment['automatic_acceptance'] and not assessment['automatic_notifications']


def test_consent_exception_and_hospital_phase():
    direct={'workflow':'pago_directo_gmm','hospital_phase':'admission'}
    assert row(direct,'consent')['status']=='needs_context'
    assert row({**direct,'has_surgery_pass':True},'consent')['status']=='not_applicable'
    assert row({**direct,'has_surgery_pass':False},'consent')['status']=='not_located'
    assert row(direct,'clinical_file')['status']=='not_applicable'
    assert row({**direct,'hospital_phase':'stay'},'clinical_file')['status']=='not_located'
    assert row({'workflow':'cirugia_programada_gmm','has_surgery_pass':True},'consent')['status']=='not_located'


def test_minor_and_complement_conditions_are_explicit():
    base={'workflow':'cirugia_programada_gmm','claim_stage':'initial','patient_minor':True,'patient_has_curp':False}
    assert row(base,'patient_id')['status']=='not_applicable'
    assert row(base,'birth')['status']=='not_located'
    assert row({**base,'claim_stage':'complement'},'holder_curp')['status']=='not_applicable'


def test_decisions_expire_on_document_or_context_changes_and_not_on_history():
    data={'workflow':'reembolso_gmm'};docs=[{'id':'d','sha256':'one','kind':'Facturas PDF'}]
    stamp=review.fingerprint(data,docs)
    event={'action':'claim_check_reviewed','assessment_fingerprint':stamp,'rule_id':'invoices_pdf','result':'reviewed'}
    assert next(r for r in review.assess(data,docs,[event])['rules'] if r['id']=='invoices_pdf')['review']==event
    changed=[{**docs[0],'sha256':'two'}]
    assert all(r['review'] is None for r in review.assess(data,changed,[event])['rules'])
    assert all(r['review'] is None for r in review.assess({**data,'claim_stage':'initial'},docs,[event])['rules'])


def test_case_management_is_not_inferred_from_notes_or_family_history():
    a=review.assess({'workflow':'reembolso_gmm','notes':'Madre con cáncer; paciente niega cáncer'},[])
    assert a['case_management']['review'] is None
    assert 'case_management' not in [r['id'] for r in a['rules']]
    assert review.assess({'workflow':'emision_gmm'},[]) is None


def test_conflicts_use_reviewed_person_roles_and_latest_decisions():
    def document(id,value,decision='confirmed'):
        return {'id':id,'sha256':id,'extraction_reviews':[{'candidate_id':'c','document_sha256':id,
          'decision':decision,'role':'insured','person':'Persona Prueba','value':value,'original':{'field':'curp','page':1}}]}
    docs=[document('a','VALUE-A'),document('b','VALUE-B')]
    assert len(review.discrepancies(docs))==1
    assert not review.discrepancies([docs[0],document('b','VALUE-B','rejected')])
    docs[1]['extraction_reviews'][0]['role']='contractor'
    assert not review.discrepancies(docs)
