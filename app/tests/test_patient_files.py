import base64
from test_workflows import env,write,key
from test_portal import patient

def test_attachment_publication_retraction_and_patient_privacy(env):
    app,cfg,login,root=env;front=login('frontdesk');doctor=login('dentist_xu')
    owner,_=patient(app,front,2);other,_=patient(app,front,1)
    file={'name':'复诊安排.pdf','data':base64.b64encode(b'%PDF-1.4\ncourse example\n%%EOF').decode()}
    write(doctor,'/visits/2/patient-files',file,409)
    write(doctor,'/visits/2/start');v=doctor.get('/api/visits/2').json()
    write(doctor,'/patients/2/allergies',{'reviewed':True,'allergies':[],'record_version':v['patient']['record_version']},method='PUT')
    rev=v['draft']['revision']
    write(doctor,'/visits/2/draft',{'expected_revision':rev,'items':[{'treatment_id':1,'quantity_milli':1000,'location':'全口'}],'note':'内部草稿'},method='PUT')
    write(doctor,'/visits/2/confirm',{'expected_revision':rev+1,'ended_at':'2026-10-30T15:00:00'})
    write(login('dentist_lin'),'/visits/2/patient-files',file,403)
    write(doctor,'/visits/2/patient-files',{**file,'name':'../x.pdf'},400)
    write(doctor,'/visits/2/patient-files',{'name':'x.pdf','data':base64.b64encode(b'<script>alert(1)</script>').decode()},400)
    fid=write(doctor,'/visits/2/patient-files',file)['id']
    assert owner.get(f'/api/portal/files/{fid}').status_code==404
    write(doctor,f'/patient-files/{fid}/publication',{'published':True,'revision':1},409)
    write(doctor,'/visits/2/patient-publication',{'summary':'检查已完成','instructions':'按时复诊','expected_revision':0})
    write(doctor,f'/patient-files/{fid}/publication',{'published':True,'revision':1})
    listed=owner.get('/api/portal/records/2/files').json();assert listed[0]['id']==fid and 'content' not in listed[0]
    r=owner.get(f'/api/portal/files/{fid}');assert r.status_code==200,r.text
    assert r.json()['data']==file['data']
    assert any(m['key']==f'file:{fid}' for m in owner.get('/api/portal/messages').json())
    assert other.get(f'/api/portal/files/{fid}').status_code==404
    write(doctor,f'/patient-files/{fid}/publication',{'published':False,'revision':1},409)
    write(doctor,f'/patient-files/{fid}/publication',{'published':False,'revision':2})
    assert owner.get('/api/portal/records/2/files').json()==[]
    assert owner.get(f'/api/portal/files/{fid}').status_code==404
    assert not any(m['key']==f'file:{fid}' for m in owner.get('/api/portal/messages').json())
    owner.close();other.close()
