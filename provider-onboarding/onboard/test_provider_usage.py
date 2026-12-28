import uuid
from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,HealthPlan,HealthSubscription,HealthQuote,TeamMember,PatientProfile,Appointment,ClinicalCredential,MedicalInvoice
from .test_verification import fixture_evidence
U=get_user_model();PW='Fixture-Provider-Oversight-123!'
def user(n,staff=False):
    e=n+'@example.invalid';return U.objects.create_user(e,email=e,password=PW,is_staff=staff)
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class UsageTests(TestCase):
    def setUp(self):
        self.owner=user('founder',True)
        d=TOTPDevice.objects.create(user=self.owner,name='fixture',confirmed=True)
        self.office=Client()
        self.assertEqual(self.office.post('/office/login/',{'username':self.owner.username,'password':PW,'otp':f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'}).status_code,302)
        self.p=Provider.objects.create(user=user('facility'),role='hospital',label='Fixture Hospital',status='approved');fixture_evidence(self.p)
        self.other=Provider.objects.create(user=user('facility-other'),role='clinic',label='Fixture Other Clinic',status='approved');fixture_evidence(self.other)
        self.patient=PatientProfile.objects.create(user=user('private-patient'),name='PRIVATE PATIENT FIXTURE',consent_version='fictional')
        dp=Provider.objects.create(user=user('doctor'),role='doctor',label='Fixture Doctor',status='approved')
        d=ClinicalCredential.objects.create(provider=dp,name='PRIVATE CLINICIAN FIXTURE',specialty='Test',registration_ref='FICT',license_expires=timezone.localdate()+timedelta(days=30))
        a=Appointment.objects.create(uid=uuid.uuid4(),patient=self.patient,doctor=d,facility=self.p,mode='in_person',facility_consent_at=timezone.now(),starts=timezone.now(),status='accepted')
        MedicalInvoice.objects.create(provider=self.p,patient=self.patient,appointment=a,total_kobo=9876543,issued_by=self.p.user)
        TeamMember.objects.create(user=user('nurse'),provider=self.p,name='PRIVATE STAFF FIXTURE',role='nurse')
    def quote(self,p,status,amount):
        plan=HealthPlan.objects.get(segment='hospital' if p.role=='hospital' else 'clinic',level='starter')
        return HealthQuote.objects.create(uid=uuid.uuid4(),provider=p,plan=plan,plan_label=plan.name,staff_limit=20,clinician_limit=10,workload_guideline=100,months=1,amount_kobo=amount,status=status,paid_at=timezone.now() if status=='paid' else None)
    def test_real_apt_ledger_and_private_care_omission(self):
        q=self.quote(self.p,'paid',1234500)
        now=timezone.now()
        HealthSubscription.objects.create(quote=q,provider=self.p,plan=q.plan,begins=now-timedelta(days=1),ends=now+timedelta(days=29))
        self.quote(self.p,'accepted',500000)
        self.quote(self.p,'quoted',800000)
        self.quote(self.other,'paid',990000)
        with CaptureQueriesContext(connection) as capture:
            res=self.office.get(f'/office/providers-billing/{self.p.pk}/')
        self.assertContains(res,'Active paid subscription')
        self.assertContains(res,'₦12,345.00')
        self.assertContains(res,'₦5,000.00')
        self.assertContains(res,'1–4')
        self.assertNotContains(res,'PRIVATE PATIENT FIXTURE')
        self.assertNotContains(res,'PRIVATE CLINICIAN FIXTURE')
        self.assertNotContains(res,'PRIVATE STAFF FIXTURE')
        self.assertNotContains(res,'₦98,765.43')
        self.assertNotContains(res,'₦9,900.00')
        self.assertFalse(any('onboard_medicalinvoice' in q['sql'].lower() or 'onboard_medicalreceipt' in q['sql'].lower() for q in capture))
        self.assertContains(self.office.get('/office/providers-billing/?state=active'),'Fixture Hospital')
        self.assertNotContains(self.office.get('/office/providers-billing/?state=active'),'Fixture Other Clinic')
        self.assertContains(self.office.get('/office/'),'Provider billing &amp; usage')
        self.assertContains(self.office.get('/office/'),'Workspace Preview &amp; Support')
        HealthSubscription.objects.update(ends=now-timedelta(seconds=1))
        self.assertContains(self.office.get(f'/office/providers-billing/{self.p.pk}/'),'Expired subscription')
    def test_owner_mfa_and_read_only(self):
        url=f'/office/providers-billing/{self.p.pk}/'
        self.assertEqual(Client().get(url).status_code,403)
        c=Client();c.force_login(self.owner)
        self.assertEqual(c.get(url).status_code,403)
        c.force_login(self.p.user)
        self.assertEqual(c.get(url).status_code,403)
        self.assertEqual(self.office.post(url,{'price':'0'}).status_code,405)
        denied=self.office.get('/facility/finance/')
        self.assertContains(denied,'/office/workspace-preview/finance/',status_code=403)
        self.assertContains(self.office.get('/office/workspace-preview/finance/'),'READ-ONLY DEMO')
