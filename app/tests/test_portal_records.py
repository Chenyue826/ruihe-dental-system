from test_workflows import env,write
from test_portal import patient

def test_only_explicitly_published_records_reach_owner(env):
    app,cfg,login,root=env;front=login('frontdesk');doctor=login('dentist_xu')
    owner,_=patient(app,front,2);other,_=patient(app,front,1)
    assert owner.get('/api/portal/overview').json()['records']==[]
    body={'summary':'已完成口腔检查','instructions':'请按门诊约定时间复诊','expected_revision':0}
    write(front,'/visits/2/patient-publication',body,403)
    write(login('dentist_lin'),'/visits/2/patient-publication',body,403)
    write(doctor,'/visits/2/patient-publication',body,409)
    write(doctor,'/visits/2/start')
    visit=doctor.get('/api/visits/2').json()
    write(doctor,'/patients/2/allergies',{'reviewed':True,'allergies':[],'record_version':visit['patient']['record_version']},method='PUT')
    revision=visit['draft']['revision']
    write(doctor,'/visits/2/draft',{'expected_revision':revision,'items':[{'treatment_id':1,'quantity_milli':1000,'location':'全口'}],'note':'内部草稿不公开'},method='PUT')
    write(doctor,'/visits/2/confirm',{'expected_revision':revision+1,'ended_at':'2026-10-30T15:00:00'})
    write(doctor,'/visits/2/patient-publication',body)
    data=owner.get('/api/portal/overview').json();record=data['records'][0]
    assert record['summary']==body['summary'] and record['revision']==1
    assert 'clinical_note' not in record
    assert other.get('/api/portal/overview').json()['records']==[]
    write(doctor,'/visits/2/patient-publication',body,409)
    write(doctor,'/visits/2/patient-publication',{**body,'expected_revision':1,'instructions':'更新后的复诊安排'})
    assert owner.get('/api/portal/overview').json()['records'][0]['revision']==2
    with app.state.db.read() as c:
        own_invoices={r[0] for r in c.execute('SELECT i.id FROM invoice i JOIN visit v ON v.id=i.visit_id WHERE v.patient_id=2')}
    assert all(b['id'] in own_invoices for b in data['bills'])
    assert root.get('/api/portal/overview').status_code==401
    owner.close();other.close()
