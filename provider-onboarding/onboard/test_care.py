import re
from datetime import timedelta
from urllib.parse import urlparse,parse_qs
from django.core import mail
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import CareControl,PatientProfile,PatientEnrollment,Provider,ClinicalCredential,Appointment
U=get_user_model()
PW='Fixture-Healthcare!712-Password'
def otp(d):return f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid',HEALTH_TURN_SECRET='fictional-turn-secret-xxxxxxxxxxxxxxxx')
class CareTests(TestCase):
    def setUp(self):
        u=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.office=Client();d=TOTPDevice.objects.create(user=u,name='fixture',confirmed=True)
        self.assertEqual(self.office.post('/office/login/',{'username':u.username,'password':PW,'otp':otp(d)}).status_code,302)
    def test_real_patient_account_and_recovery(self):
        anon=Client();self.assertContains(anon.get('/patient/'),'Create patient account'); self.assertNotContains(anon.get('/patient/'),'rehearsal')
        self.assertEqual(anon.post('/office/healthcare/',{'action':'patient_intake','value':'yes'}).status_code,403)
        self.assertEqual(self.office.post('/office/healthcare/',{'action':'patient_intake','value':'yes'}).status_code,302)
        r=anon.post('/patient/register/',{'email':'patient@example.invalid','name':'Fictional Patient','adult':'on','consent':'on'})
        self.assertContains(r,'Check your email');self.assertFalse(U.objects.filter(username='patient@example.invalid').exists())
        link=re.search(r'https?://\S+',mail.outbox[-1].body).group();token=parse_qs(urlparse(link).query)['token'][0]
        self.assertNotEqual(PatientEnrollment.objects.get().digest,token)
        self.assertEqual(anon.get('/patient/verify/',{'token':token}).status_code,200)
        self.assertEqual(anon.post('/patient/verify/',{'token':token,'new_password1':PW,'new_password2':PW}).status_code,302)
        self.assertContains(anon.get('/patient/dashboard/'),'Fictional Patient')
        self.assertContains(Client().post('/patient/verify/',{'token':token,'new_password1':PW,'new_password2':PW}),'Link unavailable')
        self.assertEqual(anon.get('/office/').status_code,403)
        anon.post('/logout/');self.assertRedirects(anon.post('/login/',{'username':'patient@example.invalid','password':PW}),'/patient/dashboard/')
        anon.post('/logout/');anon.post('/forgot/',{'email':'patient@example.invalid'});self.assertIn('/reset/',mail.outbox[-1].body)
    def test_verified_doctor_appointment_and_clinical_scope(self):
        patient=U.objects.create_user('p@example.invalid',email='p@example.invalid',password=PW)
        p=PatientProfile.objects.create(user=patient,name='Test patient',consent_version='test')
        doc=U.objects.create_user('doctor@example.invalid',email='doctor@example.invalid',password=PW)
        provider=Provider.objects.create(user=doc,label='Test clinic doctor',role='doctor',status='approved')
        doctor=Client();doctor.force_login(doc)
        future=(timezone.localdate()+timedelta(days=365)).isoformat()
        from .test_verification import fixture_evidence
        fixture_evidence(provider)
        self.assertEqual(doctor.post('/doctor/credentials/',{'name':'Dr Test','specialty':'General medicine','registration_ref':'FIXTURE','license_expires':future}).status_code,302)
        c=ClinicalCredential.objects.get(provider=provider)
        self.assertNotContains(Client().get('/patient/'),'Dr Test')
        self.assertEqual(doctor.post(f'/office/credential/{c.pk}/',{'decision':'verify','confirmed':'on'}).status_code,403)
        self.assertEqual(self.office.post(f'/office/credential/{c.pk}/',{'decision':'verify'}).status_code,403)
        self.assertEqual(self.office.post(f'/office/credential/{c.pk}/',{'decision':'verify','confirmed':'on'}).status_code,302)
        self.assertEqual(self.office.post('/office/healthcare/',{'action':'open_clinical','ready':'yes'}).status_code,403) # no clinician MFA
        self.assertRedirects(doctor.get('/doctor/dashboard/'),'/doctor/mfa/')
        self.assertEqual(doctor.post('/doctor/mfa/',{'action':'enrol','password':PW}).status_code,302)
        d=TOTPDevice.objects.get(user=doc);self.assertFalse(d.confirmed)
        self.assertEqual(doctor.post('/doctor/mfa/',{'otp':otp(d)}).status_code,302)
        self.assertContains(Client().get('/patient/'),'Dr Test')
        self.assertNotContains(Client().get('/patient/'),'FIXTURE')
        self.assertEqual(self.office.post('/office/healthcare/',{'action':'open_clinical','ready':'yes'}).status_code,302)
        pat=Client();pat.force_login(patient)
        starts=(timezone.localtime()+timedelta(hours=3)).replace(minute=0,second=0,microsecond=0)
        self.assertEqual(doctor.post('/doctor/schedule/',{'start':starts.strftime('%Y-%m-%dT%H:%M'),'count':1}).status_code,302)
        self.assertEqual(pat.post(f'/appointment/request/{c.pk}/',{'starts':starts.strftime('%Y-%m-%dT%H:%M')}).status_code,302)
        a=Appointment.objects.get(patient=p)
        outsider=Client(); outsider.force_login(U.objects.create_user('outsider@example.invalid',password=PW))
        self.assertEqual(outsider.post(f'/appointment/{a.uid}/decision/',{'action':'cancel'}).status_code,403)
        self.assertEqual(doctor.post(f'/appointment/{a.uid}/decision/',{'action':'accept'}).status_code,302)
        self.assertEqual(pat.post(f'/appointment/{a.uid}/join/',{'consent':'yes'}).status_code,403)
        Appointment.objects.filter(pk=a.pk).update(starts=timezone.now())
        for client in (pat,doctor):
            self.assertEqual(client.post(f'/appointment/{a.uid}/join/',{'consent':'yes'}).status_code,302)
            self.assertContains(client.get('/consultation/room/'),'PRIVATE CLINICAL CONSULTATION')
        self.assertEqual(outsider.get('/consultation/events/').status_code,403)
        self.assertEqual(pat.get('/consultation/events/').status_code,200)
        self.assertEqual(self.office.post('/office/healthcare/',{'action':'pause_clinical'}).status_code,302)
        self.assertEqual(pat.get('/consultation/events/').status_code,403)
