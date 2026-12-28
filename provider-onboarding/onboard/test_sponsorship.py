from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.utils import timezone
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,SponsoredPlacement,HealthQuote,HealthPlan,OperationsAudit,ClinicalCredential
from .test_verification import fixture_evidence
from .sponsorship import eligible,public_listings
U=get_user_model()
PW='Fixture-Sponsorship-Account-123!'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class SponsorshipTests(TestCase):
    def setUp(self):
        owner=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.owner=owner
        self.office=Client()
        d=TOTPDevice.objects.create(user=owner,name='fixture',confirmed=True)
        self.assertEqual(self.office.post('/office/login/',{'username':owner.username,'password':PW,'otp':f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'}).status_code,302)
        self.p,self.provider=self.make_provider('facility','hospital','Fixture hospital')
        self.other,self.other_client=self.make_provider('other','clinic','Fixture clinic')
    def make_provider(self,name,role,label):
        user=U.objects.create_user(name+'@example.invalid',email=name+'@example.invalid',password=PW)
        p=Provider.objects.create(user=user,role=role,label=label,status='approved')
        fixture_evidence(p)
        if hasattr(p,'public_listing'):
            Provider.objects.filter(pk=p.pk).update(public_listing=True)
            p.refresh_from_db()
        c=Client();c.force_login(user)
        device=TOTPDevice.objects.create(user=user,name='provider-fixture',confirmed=True)
        session=c.session;session[DEVICE_ID_SESSION_KEY]=device.persistent_id;session.save()
        return p,c
    def request_quote(self,p,client):
        self.assertEqual(client.post('/provider/sponsorship/',{'days':'30','consent':'on'}).status_code,302)
        item=SponsoredPlacement.objects.get(provider=p)
        return item
    def accept(self,item,client):
        url=f'/office/sponsorship/{item.uid}/'
        self.assertEqual(self.office.post(url,{'action':'quote','amount':'2500','advertising_confirmed':'on'}).status_code,302)
        self.assertEqual(client.post(f'/provider/sponsorship/{item.uid}/action/',{'action':'accept','confirmed':'yes'}).status_code,302)
        return url
    def pay(self,url,reference='fixture-reference'):
        return self.office.post(url,{'action':'verify_payment','amount':'2500','reference':reference,'confirmed':'on'})
    def test_validated_sponsored_lifecycle_and_privacy(self):
        self.assertContains(Client().get('/sponsored/'),'No active sponsored placements')
        self.assertEqual(Client().get('/office/sponsorship/').status_code,403)
        non_mfa=Client();non_mfa.force_login(self.owner)
        self.assertEqual(non_mfa.get('/office/sponsorship/').status_code,403)
        self.assertEqual(self.provider.get('/office/sponsorship/').status_code,403)
        unverified=Client();unverified.force_login(self.p.user)
        self.assertRedirects(unverified.post('/provider/sponsorship/',{'days':'30','consent':'on'}),'/operations/mfa/',fetch_redirect_response=False)
        self.assertFalse(SponsoredPlacement.objects.exists())
        item=self.request_quote(self.p,self.provider)
        self.assertEqual(self.other_client.post(f'/provider/sponsorship/{item.uid}/action/',{'action':'cancel'}).status_code,404)
        self.assertEqual(self.provider.post(f'/office/sponsorship/{item.uid}/',{'action':'quote','amount':'2500','advertising_confirmed':'on'}).status_code,403)
        url=self.accept(item,self.provider)
        self.assertFalse(public_listings())
        self.assertContains(self.office.post(url,{'action':'verify_payment','amount':'2499','reference':'abc','confirmed':'on'}),'Amount must match')
        self.assertEqual(self.pay(url).status_code,302)
        item.refresh_from_db()
        self.assertEqual(item.status,'paid')
        self.assertEqual((item.ends-item.begins).days,30)
        self.assertEqual(item.paid_by_id,self.owner.pk)
        self.assertEqual(item.amount_kobo,250000)
        self.assertEqual(len(public_listings()),1)
        public=Client().get('/sponsored/')
        self.assertContains(public,'Sponsored · Paid placement')
        self.assertContains(public,self.p.label)
        homepage=Client().get('/')
        self.assertContains(homepage,'Sponsored · Paid placement')
        self.assertContains(homepage,f'/providers/id/{self.p.pk}/')
        self.assertContains(Client().get(f'/providers/id/{self.p.pk}/',follow=True),self.p.label)
        self.assertContains(Client().get(f'/providers/id/{self.p.pk}/',follow=True),'Create patient account' if __import__('onboard.care',fromlist=['patient_intake']).patient_intake() else 'All providers')
        self.assertNotContains(public,self.p.user.email)
        self.assertNotContains(public,'fixture-reference')
        self.assertNotContains(public,self.p.representative_name)
        self.assertTrue(OperationsAudit.objects.filter(event='sponsorship_payment_verified',provider=self.p).exists())
        self.assertContains(self.office.get('/office/sponsorship/'),'₦2,500.00')
        # Revoke verification: public visibility ends immediately; actual receipt stays recorded.
        Provider.objects.filter(pk=self.p.pk).update(status='revoked')
        self.assertFalse(public_listings())
        item.refresh_from_db();self.assertEqual(item.status,'paid')
        Provider.objects.filter(pk=self.p.pk).update(status='approved')
        self.assertTrue(public_listings())
        if hasattr(self.p,'public_listing'):
            Provider.objects.filter(pk=self.p.pk).update(public_listing=False)
            self.assertFalse(public_listings())
            Provider.objects.filter(pk=self.p.pk).update(public_listing=True)
        item.ends=timezone.now()-timedelta(hours=1);item.begins=item.ends-timedelta(days=30);item.save(update_fields=['ends','begins'])
        self.assertFalse(public_listings())
    def test_duplicate_reference_and_cancel_stop(self):
        item=self.request_quote(self.p,self.provider)
        url=self.accept(item,self.provider)
        self.assertEqual(self.pay(url,'fixture-R1').status_code,302)
        other=self.request_quote(self.other,self.other_client)
        other_url=self.accept(other,self.other_client)
        self.assertContains(self.pay(other_url,'FIXTURE-r1'),'already recorded')
        plan=HealthPlan.objects.filter(segment='clinic').first()
        import uuid
        HealthQuote.objects.create(uid=uuid.uuid4(),provider=self.other,plan=plan,plan_label=plan.name,staff_limit=0,clinician_limit=0,workload_guideline=0,amount_kobo=250000,status='paid',payment_reference='fixture-r2')
        self.assertContains(self.pay(other_url,'fixture-R2'),'already recorded')
        self.assertEqual(self.pay(other_url,'fixture-r3').status_code,302)
        self.assertEqual(self.provider.post(f'/provider/sponsorship/{item.uid}/action/',{'action':'stop'}).status_code,302)
        self.assertEqual(self.office.post(other_url,{'action':'stop'}).status_code,302)
        self.assertFalse(public_listings())
        self.assertContains(self.office.get('/office/sponsorship/'),'₦5,000.00')
    def test_ineligible_and_unverified_doctor(self):
        p,client=self.make_provider('doctor','doctor','Fixture doctor')
        self.assertFalse(eligible(p))
        self.assertEqual(client.post('/provider/sponsorship/',{'days':'7','consent':'on'}).status_code,403)
        ClinicalCredential.objects.create(provider=p,name='Fixture doctor',specialty='General',registration_ref='FIXTURE',license_expires=timezone.localdate()+timedelta(days=30),status='verified')
        TOTPDevice.objects.create(user=p.user,name='fixture',confirmed=True)
        p.refresh_from_db();self.assertFalse(eligible(p))
        with self.settings(HEALTH_SPONSOR_DOCTORS_ALLOWED=True):
            self.assertTrue(eligible(p))
            self.assertContains(client.post('/provider/sponsorship/',{'days':'5','consent':'on'}),'Select a valid choice')
            self.assertFalse(SponsoredPlacement.objects.filter(provider=p).exists())
            self.request_quote(p,client)
