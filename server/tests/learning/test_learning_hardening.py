"""SEC-A-27 note 7: a learner cannot cancel mandatory training, and completes an online course without an assessment
only with evidence (an uploaded file kept on the enrolment). Managers and HR still cancel and complete."""
from __future__ import annotations

from hajiri.db.models import AuditLog, LrnEnrollment, StoredFile
from hajiri.files import service as files

from .test_api_learning import PDF, w  # noqa: F401  (the fixture)


def _online(w, **kw):
    body = {'code': kw.pop('code', 'POLICY'), 'title': 'Code of conduct', 'delivery': 'online', 'cost': '0', **kw}
    return w.b_hr.post('/courses', body).json()['id']


def _mine(browser, course_id):
    return next(e for e in browser.get('/enrollments').json()['enrollments'] if e['course_id'] == course_id)


def test_learners_cannot_cancel_mandatory_training(w):
    hr, sita, ram = w.b_hr, w.b_sita, w.b_ram
    mandatory = _online(w, code='SAFE2', mandatory=True)
    assert hr.post(f'/courses/{mandatory}/assign-mandatory').status_code == 200
    eid = _mine(sita, mandatory)['id']
    r = sita.post(f'/enrollments/{eid}/cancel')
    assert r.status_code == 403
    assert r.json() == {'error': 'this training is mandatory; ask your manager or HR if you cannot take it'}
    assert LrnEnrollment.objects.get(pk=eid).status == 'enrolled'
    # A manager (or HR) still can, and it is audited.
    assert ram.post(f'/enrollments/{eid}/cancel').json() == {'ok': True}
    assert AuditLog.objects.filter(table_name='lrn_enrollment', row_id=eid, action='cancel').get().after == {'by': 'manager'}
    # An ordinary assigned course stays the learner's to cancel.
    optional = _online(w, code='OPT')
    assert ram.post('/enrollments/assign', {'courseId': optional, 'employeeIds': [w.SITA]}).status_code == 201
    assert sita.post(f"/enrollments/{_mine(sita, optional)['id']}/cancel").json() == {'ok': True}


def test_self_completion_needs_evidence_managers_do_not(w):
    hr, sita, ram, hari = w.b_hr, w.b_sita, w.b_ram, w.b_hari
    course = _online(w, validityMonths=12)
    assert hr.post('/enrollments/assign', {'courseId': course, 'employeeIds': [w.SITA, w.HARI]}).status_code == 201
    eid = _mine(sita, course)['id']
    r = sita.post(f'/enrollments/{eid}/complete')
    assert r.status_code == 400 and r.json()['error'].startswith('Attach proof that you finished the course')
    # Someone else's upload, or one for another purpose, is not evidence.
    other = files.upload(w.hari, {'purpose': 'training_certificate', 'filename': 'x.pdf', 'dataUrl': PDF})
    assert sita.post(f'/enrollments/{eid}/complete', {'fileId': other['id']}).status_code == 403
    receipt = files.upload(w.sita, {'purpose': 'expense_receipt', 'filename': 'x.pdf', 'dataUrl': PDF})
    assert sita.post(f'/enrollments/{eid}/complete', {'fileId': receipt['id']}).status_code == 400
    assert LrnEnrollment.objects.get(pk=eid).status == 'enrolled'

    proof = files.upload(w.sita, {'purpose': 'training_certificate', 'filename': 'done.pdf', 'dataUrl': PDF})
    assert sita.post(f'/enrollments/{eid}/complete', {'fileId': proof['id']}).json() == {'ok': True}
    e = LrnEnrollment.objects.get(pk=eid)
    assert e.status == 'completed' and str(e.certificate_file_id) == proof['id']
    assert StoredFile.objects.get(pk=proof['id']).attached_to == f'lrn_enrollment:{eid}'
    a = AuditLog.objects.filter(table_name='lrn_enrollment', row_id=eid, action='complete').get()
    assert a.after == {'by': 'self', 'evidenceFileId': proof['id']}
    assert ram.get(f'/enrollments/{eid}/certificate-file').status_code == 200      # the manager sees the evidence
    again = sita.post(f'/enrollments/{eid}/complete', {'fileId': proof['id']})
    assert again.status_code == 409

    # The manager confirms completion for the other learner without a file.
    hid = _mine(hari, course)['id']
    assert ram.post(f'/enrollments/{hid}/complete').json() == {'ok': True}
    assert LrnEnrollment.objects.get(pk=hid).status == 'completed'
