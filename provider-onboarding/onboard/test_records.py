import uuid
from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,PatientProfile,ClinicalCredential,Appointment,CareControl,EncounterNote,ClinicalOrder,ClinicalResponse,ClinicalRecordConsent,ClinicalAccessEvent,ServiceCredential,TeamMember
from .test_verification import fixture_evidence
U=get_user_model()
PW='Synthetic-Records-Passphrase-123!'
PDF=b'%PDF-1.4\nfictional evidence\n%%EOF\n'
def otp(d):return f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid',HEALTH_TURN_SECRET='fictional-turn-secret-xxxxxxxxxxxxxxxx')
class RecordsTests(TestCase):
    def user(self,name,staff=False):
        e=name+'@example.invalid'
        return U.objects.create_user(e,email=e,password=PW,is_staff=staff)
    def attach_mfa(self,c,u,path):
        d=TOTPDevice.objects.create(user=u,name='fixture',confirmed=True)
        c.force_login(u)
        r=c.post(path,{'otp':otp(d)})
        self.assertEqual(r.status_code,302)
    def setUp(self):
        self.owner=self.user('founder',True);self.office=Client();d=TOTPDevice.objects.create(user=self.owner,name='fixture',confirmed=True)
        self.assertEqual(self.office.post('/office/login/',{'username':self.owner.username,'password':PW,'otp':otp(d)}).status_code,302)
        self.patient=self.user('patient');p=PatientProfile.objects.create(user=self.patient,name='Synthetic patient',consent_version='test')
        self.pt=Client();self.attach_mfa(self.pt,self.patient,'/clinical/patient/mfa/')
        self.du=self.user('doctor')
        provider=Provider.objects.create(user=self.du,role='doctor',label='Synthetic practice',status='approved');fixture_evidence(provider)
        self.doc=ClinicalCredential.objects.create(provider=provider,name='Synthetic doctor',specialty='General',registration_ref='FIXTURE',license_expires=timezone.localdate()+timedelta(days=200),status='verified')
        self.dc=Client();self.attach_mfa(self.dc,self.du,'/doctor/mfa/')
        self.a=Appointment.objects.create(uid=uuid.uuid4(),patient=p,doctor=self.doc,starts=timezone.now(),status='accepted')
        CareControl.objects.update_or_create(pk=1,defaults={'clinical_video':True,'clinical_records':False})
        self.other=Client();self.other.force_login(self.user('other'))
        self.ep=f'/clinical/encounter/{self.a.uid}/'
    def open_records(self):
        self.assertEqual(self.office.post('/office/healthcare/',{'action':'clinical_records','value':'yes','confirmed':'yes'}).status_code,302)
    def specialist(self,role='lab'):
        u=self.user(role);p=Provider.objects.create(user=u,role=role,label='Synthetic department',status='approved');fixture_evidence(p)
        c=Client();self.attach_mfa(c,u,'/operations/mfa/')
        result=c.post('/provider/evidence/professional-licence/',{'name':'Synthetic professional','registration_ref':'FIXTURE-LICENCE','licence_expires':(timezone.localdate()+timedelta(days=200)).isoformat(),'password':PW,'confirmed':'on','certificate':SimpleUploadedFile('licence.pdf',PDF,content_type='application/pdf')})
        self.assertEqual(result.status_code,302)
        q=ServiceCredential.objects.get(user=u);self.assertNotIn(PDF,bytes(q.certificate))
        self.assertEqual(c.get(f'/office/professional-licence/{q.pk}/download/').status_code,403)
        self.assertEqual(self.office.get(f'/office/professional-licence/{q.pk}/download/').content,PDF)
        self.assertEqual(self.office.post(f'/office/professional-licence/{q.pk}/review/',{'action':'verify'}).status_code,403)
        self.assertEqual(self.office.post(f'/office/professional-licence/{q.pk}/review/',{'action':'verify','confirmed':'yes'}).status_code,302)
        q.refresh_from_db();return c,q
    def test_private_note_and_permission(self):
        self.assertEqual(self.office.get(self.ep).status_code,403)
        self.assertEqual(self.other.get(self.ep).status_code,403)
        self.assertEqual(self.pt.post(self.ep,{'action':'grant','confirmed':'yes'}).status_code,403)
        self.open_records()
        payload={'action':'note','complaint':'Fictional concern','findings':'Synthetic findings','assessment':'Synthetic assessment','plan':'Synthetic plan','confirmed':'on'}
        self.assertEqual(self.dc.post(self.ep,payload).status_code,403)
        self.assertEqual(self.pt.post(self.ep,{'action':'grant','confirmed':'yes'}).status_code,302)
        self.assertEqual(self.dc.post(self.ep,payload).status_code,302)
        note=EncounterNote.objects.get();self.assertNotIn(b'Fictional concern',bytes(note.encrypted))
        self.assertContains(self.pt.get(self.ep),'Fictional concern')
        self.assertContains(self.dc.get(self.ep),'Synthetic findings')
        payload['corrects']=str(note.pk);payload['plan']='Synthetic correction'
        self.assertEqual(self.dc.post(self.ep,payload).status_code,302)
        self.assertEqual(EncounterNote.objects.get(corrects=note).appointment_id,self.a.pk)
        self.assertContains(self.pt.get(self.ep),'Correction to entry')
        self.assertEqual(self.office.get(self.ep).status_code,403)
        no_mfa=Client();no_mfa.force_login(self.patient);self.assertEqual(no_mfa.get(self.ep).status_code,302)
        self.assertEqual(self.pt.post(self.ep,{'action':'withdraw'}).status_code,302)
        self.assertEqual(self.dc.post(self.ep,payload).status_code,403)
        self.assertContains(self.pt.get(self.ep),'Fictional concern')
        self.assertEqual(EncounterNote.objects.count(),2)
        self.assertTrue(ClinicalAccessEvent.objects.filter(action='note_signed',actor=self.du).exists())
    def test_lab_order_requires_consent_and_licence(self):
        self.open_records();self.pt.post(self.ep,{'action':'grant','confirmed':'yes'})
        lab,c=self.specialist('lab');pharmacy,p=self.specialist('pharmacy')
        self.assertEqual(self.dc.post(self.ep,{'action':'order','specialist':str(c.pk),'requested':'Synthetic lab request','details':'Fictional context','confirmed':'on'}).status_code,302)
        o=ClinicalOrder.objects.get();self.assertNotIn(b'Synthetic lab request',bytes(o.encrypted));url=f'/clinical/order/{o.uid}/'
        self.assertEqual(lab.get(url).status_code,403)
        self.assertEqual(pharmacy.get(url).status_code,403)
        self.assertEqual(self.office.get(url).status_code,403)
        self.assertEqual(self.pt.post(url,{'action':'share','confirmed':'yes'}).status_code,302)
        self.assertContains(lab.get('/clinical/service/inbox/'),'Synthetic patient')
        self.assertNotContains(pharmacy.get('/clinical/service/inbox/'),'Synthetic patient')
        self.assertEqual(lab.post(url,{'action':'accept'}).status_code,302)
        self.assertEqual(lab.post(url,{'action':'complete','response':'Synthetic result; reviewed by fixture','confirmed':'on'}).status_code,302)
        self.assertContains(self.dc.get(url),'Synthetic result')
        self.assertContains(self.pt.get(url),'Synthetic result')
        resp=ClinicalResponse.objects.get();self.assertNotIn(b'Synthetic result',bytes(resp.encrypted))
        self.assertEqual(lab.post(url,{'action':'correct','response':'Synthetic correction','confirmed':'on'}).status_code,302)
        self.assertEqual(ClinicalResponse.objects.count(),2)
        self.assertEqual(self.office.post(f'/office/professional-licence/{c.pk}/review/',{'action':'revoke'}).status_code,302)
        self.assertEqual(lab.get(url).status_code,403)
        self.assertContains(self.pt.get(url),'Synthetic correction')
    def test_stage_gate_and_credential_routing(self):
        self.assertEqual(self.office.post('/office/healthcare/',{'action':'clinical_records','value':'yes'}).status_code,200)
        self.assertFalse(CareControl.objects.get().clinical_records)
        self.assertEqual(self.other.get('/provider/evidence/professional-licence/').status_code,403)
        self.assertEqual(self.other.get('/office/professional-licences/').status_code,403)
        self.assertEqual(self.dc.get('/clinical/history/').status_code,200)
        self.assertEqual(Client().get('/clinical/history/').status_code,302)
    def test_facility_affiliation_and_in_person_schedule(self):
        u=self.user('hospital');p=Provider.objects.create(user=u,role='hospital',label='Synthetic hospital',status='approved');fixture_evidence(p)
        fc=Client();self.attach_mfa(fc,u,'/operations/mfa/')
        from .models import FacilityClinicianLink
        self.assertEqual(fc.post('/facility/clinicians/',{'email':self.du.email,'visit_address':'Fictional facility address','confirmed':'on'}).status_code,302)
        l=FacilityClinicianLink.objects.get();self.assertEqual(l.status,'invited')
        self.assertEqual(self.pt.post(f'/doctor/affiliations/{l.pk}/decision/',{'action':'accept','confirmed':'yes'}).status_code,403)
        self.assertEqual(self.dc.post(f'/doctor/affiliations/{l.pk}/decision/',{'action':'accept','confirmed':'yes'}).status_code,302)
        CareControl.objects.update(clinical_video=False)
        self.assertContains(Client().get('/patient/'),'Fictional facility address')
        starts=(timezone.localtime()+timedelta(hours=3)).replace(minute=0,second=0,microsecond=0)
        self.assertEqual(self.dc.post('/doctor/schedule/',{'start':starts.strftime('%Y-%m-%dT%H:%M'),'count':1}).status_code,302)
        data={'starts':starts.strftime('%Y-%m-%dT%H:%M'),'mode':'in_person','facility':str(l.pk)}
        self.assertContains(self.pt.post(f'/appointment/request/{self.doc.pk}/',data),'consent to share')
        data['facility_consent']='on'
        self.assertEqual(self.pt.post(f'/appointment/request/{self.doc.pk}/',data).status_code,302)
        a=Appointment.objects.get(mode='in_person');self.assertEqual(a.facility_id,p.pk);self.assertIsNotNone(a.facility_consent_at)
        self.assertEqual(self.dc.post(f'/appointment/{a.uid}/decision/',{'action':'accept'}).status_code,302)
        self.assertContains(fc.get('/facility/appointments/'),'Synthetic patient')
        self.assertEqual(fc.get(f'/clinical/encounter/{a.uid}/').status_code,403)
        self.assertEqual(self.office.get('/facility/appointments/').status_code,403)
        self.assertEqual(self.pt.post(f'/appointment/{a.uid}/join/',{'consent':'yes'}).status_code,403)
        self.assertEqual(fc.post(f'/facility/clinicians/{l.pk}/revoke/').status_code,302)
        self.assertEqual(self.pt.get(f'/appointment/request/{self.doc.pk}/').status_code,403)
