"""Run from app with pytest and PYTHONPATH pointing to its tests directory."""
from test_workflows import env, write

def test_transfer_acceptance_preserves_source_followup_and_booking_count(env):
    app, _, login, _ = env
    doctor = login('dentist_xu')
    source, target = login('frontdesk'), login('frontdesk_yuexiu')
    task_id = write(doctor, '/followups', {'visit_id': 2, 'title': '复诊核对', 'due_date': '2026-10-31'})['id']
    def snapshot():
        with app.state.db.read() as c:
            task = c.execute('SELECT patient_id,visit_id,clinic_id,dentist_id,state,revision,appointment_id,completed_visit_id FROM treatment_followup WHERE id=?', (task_id,)).fetchone()
            number = c.execute('SELECT patient_no FROM patient WHERE id=?', (task['patient_id'],)).fetchone()[0]
            return dict(task), number, c.execute('SELECT COUNT(*) FROM appointment').fetchone()[0], c.execute('SELECT COUNT(*) FROM visit').fetchone()[0]
    before = snapshot()
    task, number, _, _ = before
    assert task['clinic_id'] == 1 and task['state'] == 'OPEN'
    payload = dict(patient_no=number, from_clinic_id=1, to_clinic_id=2, reason='患者希望跨店续诊')
    ref = write(source, '/referrals', payload)['id']
    write(source, '/referrals', payload, 409)
    write(target, f'/referrals/{ref}/resolve', {'accept': True, 'resolution': '同意接收'})
    assert target.get(f"/api/patients/{task['patient_id']}").json()['patient_no'] == number
    assert snapshot() == before
    write(target, f'/referrals/{ref}/resolve', {'accept': True, 'resolution': '重复处理'}, 409)

