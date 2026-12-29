from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase,Client,override_settings
from django.core import mail
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,Application,HealthPlan,HealthQuote,HealthSubscription,OperationsAudit
from .identity import profile_complete
from .test_verification import fixture_evidence
from .commercial import staff_available,clinician_available
U=get_user_model();PW='Fixture-Commercial-Account-123!'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid',SIGNUPS_OPEN=True)
class CommercialTests(TestCase):
    def setUp(self):
        self.owner=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.office=Client();d=TOTPDevice.objects.create(user=self.owner,name='fixture',confirmed=True)
        self.assertEqual(self.office.post('/office/login/',{'username':self.owner.username,'password':PW,'otp':f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'}).status_code,302)
        self.user=U.objects.create_user('facility@example.invalid',email='facility@example.invalid',password=PW)
        self.p=Provider.objects.create(user=self.user,role='hospital',label='Synthetic hospital',status='approved');fixture_evidence(self.p)
        self.client.force_login(self.user)
    def test_category_title_validation(self):
        data={'role':'clinic','label':'Test clinic','email':'clinic@example.invalid','representative_name':'Test In Charge','designation':'cmd','institution_kind':'outpatient','location':'Test region','consent':'on'}
        self.assertContains(Client().post('/register/',data),'Choose a designation appropriate')
        self.assertFalse(Application.objects.filter(email=data['email']).exists())
        data['designation']='ic';self.assertContains(Client().post('/register/',data),'Check your email')
        import re
        from urllib.parse import parse_qs,urlparse
        token=parse_qs(urlparse(re.search(r'https?://\S+',mail.outbox[-1].body).group()).query)['token'][0]
        c=Client();self.assertEqual(c.post('/verify/',{'token':token,'new_password1':PW,'new_password2':PW}).status_code,302)
        p=Provider.objects.get(user__email=data['email']);self.assertEqual(p.designation,'ic');self.assertTrue(profile_complete(p))
        self.assertContains(c.get('/workspace/'),'Clinic In-Charge')
        data.update(email='mid@example.invalid',role='hospital',institution_kind='medical_centre',designation='cmd')
        data['designation']='hospital_md'
        self.assertContains(Client().post('/register/',data),'Check your email')
        self.assertEqual(Application.objects.get(email='mid@example.invalid').designation,'hospital_md')
        data.update(email='other-hospital@example.invalid',designation='cmd')
        self.assertContains(Client().post('/register/',data),'Check your email')
        self.assertContains(Client().get('/plans/?role=medical_center'),'Medical Centre Essential')
        self.assertEqual(c.get('/office/health-commercial/').status_code,403)
    def test_quote_accept_and_payment_only_owner(self):
        plan=HealthPlan.objects.get(segment='hospital',level='starter');other=HealthPlan.objects.get(segment='clinic',level='starter')
        self.assertEqual(HealthPlan.objects.count(),21)
        self.assertContains(Client().get('/plans/?role=hospital'),'Quote on request')
        self.assertEqual(self.client.post(f'/office/health-plans/{plan.pk}/',{'price':'5000','published':'on','staff_limit':'1','clinician_limit':'1','workload_guideline':'100'}).status_code,403)
        self.assertEqual(self.office.post(f'/office/health-plans/{plan.pk}/',{'price':'5000','published':'on','staff_limit':'1','clinician_limit':'1','workload_guideline':'100'}).status_code,302)
        self.assertContains(Client().get('/plans/?role=hospital'),'₦5,000.00')
        self.assertFalse(staff_available(self.p))
        self.assertFalse(clinician_available(self.p))
        self.assertContains(self.client.post('/provider/billing/',{'plan':str(other.pk),'months':'1'}),'Select a valid choice')
        self.assertEqual(self.client.post('/provider/billing/',{'plan':str(plan.pk),'months':'3'}).status_code,302)
        q=HealthQuote.objects.get();self.assertEqual(q.amount_kobo,1500000);self.assertEqual(q.status,'quoted')
        self.assertEqual(self.client.post(f'/provider/billing/{q.uid}/action/',{'action':'accept','confirmed':'yes'}).status_code,302)
        self.assertEqual(self.client.post(f'/office/health-quotes/{q.uid}/',{'action':'verify_payment','amount':'15000','reference':'TEST','confirmed':'on'}).status_code,403)
        url=f'/office/health-quotes/{q.uid}/'
        self.assertContains(self.office.get(url),'href="/office/health-commercial/" aria-current="page"')
        self.assertContains(self.office.post(url,{'action':'verify_payment','amount':'14000','reference':'TEST','confirmed':'on'}),'Amount must match')
        self.assertFalse(HealthSubscription.objects.exists())
        self.assertEqual(self.office.post(url,{'action':'verify_payment','amount':'15000','reference':'TEST','confirmed':'on'}).status_code,302)
        q.refresh_from_db();self.assertEqual(q.status,'paid');sub=HealthSubscription.objects.get();self.assertEqual((sub.ends-sub.begins).days,90)
        self.assertContains(self.client.get('/provider/billing/'),'APT independently verified payment')
        self.assertTrue(OperationsAudit.objects.filter(event='subscription_payment_verified').exists())
        self.assertTrue(staff_available(self.p));self.assertTrue(clinician_available(self.p))
        # Expiry restricts expanding operational roster, never legacy clinical access.
        HealthSubscription.objects.update(ends=timezone.now()-timedelta(days=1))
        self.assertFalse(staff_available(self.p));self.assertFalse(clinician_available(self.p))
        self.assertContains(self.client.get('/workspace/'),'Onboarding accepted')

    def test_mid_size_plan_and_legacy_profile(self):
        from .identity import plan_segment
        from .models import TeamMember
        self.p.institution_kind='medical_centre';self.p.designation='hospital_md';self.p.profile_verified=False;self.p.save(update_fields=['institution_kind','designation','profile_verified'])
        self.assertEqual(plan_segment(self.p),'medical_center')
        self.assertContains(self.client.get('/provider/billing/'),'Medical Centre Essential')
        self.assertNotContains(self.client.get('/provider/billing/'),'Hospital Core')
        self.assertEqual(self.client.post('/provider/profile/',{'representative_name':'Fictional MD','designation':'hospital_md','institution_kind':'medical_centre','location':'Test region'}).status_code,302)
        self.p.refresh_from_db();self.assertEqual(self.p.status,'approved')
        self.assertFalse(self.p.profile_verified)
        self.assertEqual(self.office.post(f'/office/review/{self.p.pk}/',{'decision':'approved','confirmed':'yes'}).status_code,302)
        self.p.refresh_from_db();self.assertTrue(self.p.profile_verified)
        hospital_plan=HealthPlan.objects.get(segment='hospital',level='starter')
        self.assertContains(self.client.post('/provider/billing/',{'plan':str(hospital_plan.pk),'months':'1'}),'Select a valid choice')

    def test_owner_shared_office_navigation(self):
        paths=['/office/','/office/?section=providers','/office/provider-invite/','/office/healthcare/','/office/professional-licences/','/operations/team/','/operations/communications/','/operations/conferences/','/office/health-commercial/']
        plan=HealthPlan.objects.first()
        for path in paths+[f'/office/health-plans/{plan.pk}/']:
            with self.subTest(path=path):
                page=self.office.get(path)
                self.assertContains(page,'class="md-office-nav"')
                self.assertContains(page,'aria-current="page"')
                for link in paths:
                    if '?' not in link:self.assertContains(page,link)
        registry=self.office.get('/office/?section=providers')
        self.assertContains(registry,'Verified provider applications')
        self.assertNotContains(registry,'30-day platform activity')
        self.assertContains(self.office.get('/office/'),'30-day platform activity')
        self.assertNotContains(self.client.get('/workspace/'),'class="md-office-nav"')
        self.assertNotContains(Client().get('/'),'class="md-office-nav"')
        for url in ['/office/health-commercial/','/office/professional-licences/']:
            self.assertEqual(self.client.get(url).status_code,403)

    def test_trial_starts_only_on_first_verified_approval(self):
        from .commercial import trial_active,trial_end,commercial_limits
        from .models import ReviewEvent
        from .provider_usage import snapshot
        u=U.objects.create_user('new-trial@example.invalid',email='new-trial@example.invalid',password=PW)
        p=Provider.objects.create(user=u,role='hospital',label='New trial hospital')
        client=Client();client.force_login(u)
        self.assertContains(Client().get('/register/'),'14-day software trial')
        self.assertNotContains(Client().get('/register/'),'name="plan"')
        self.assertIsNone(p.trial_started)
        url=f'/office/review/{p.pk}/'
        self.assertContains(self.office.post(url,{'decision':'approved','confirmed':'yes'}),'Verification incomplete')
        fixture_evidence(p)
        self.assertEqual(client.post(url,{'decision':'approved','confirmed':'yes'}).status_code,403)
        self.assertEqual(self.office.post(url,{'decision':'approved','confirmed':'yes'}).status_code,302)
        p.refresh_from_db();start=p.trial_started
        self.assertIsNotNone(start)
        self.assertEqual((trial_end(p)-start).days,14)
        self.assertTrue(trial_active(p))
        self.assertEqual(commercial_limits(p,'staff'),HealthPlan.objects.get(segment='hospital',level='starter').staff_limit)
        self.assertFalse(HealthQuote.objects.filter(provider=p).exists())
        self.assertFalse(HealthSubscription.objects.filter(provider=p).exists())
        self.assertContains(client.get('/provider/billing/'),'Active 14-day free software trial')
        self.assertContains(client.get('/workspace/'),'14-day software trial active')
        self.assertEqual(snapshot(p,timezone.now())['state'],'Active 14-day free software trial')
        self.assertEqual(self.office.post(url,{'decision':'approved','confirmed':'yes'}).status_code,302)
        p.refresh_from_db();self.assertEqual(p.trial_started,start)
        Provider.objects.filter(pk=p.pk).update(trial_started=timezone.now()-timedelta(days=15))
        p.refresh_from_db();self.assertFalse(trial_active(p))
        self.assertEqual(commercial_limits(p,'staff'),0)
        self.assertContains(client.get('/workspace/'),'Existing care access remains protected.')
        self.assertEqual(snapshot(p,timezone.now())['state'],'Trial ended / no current paid subscription')
        self.assertIsNone(self.p.trial_started)
