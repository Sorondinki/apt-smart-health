import json,re,uuid,hashlib,hmac
from datetime import timedelta
from urllib.parse import urlparse,parse_qs
from unittest.mock import patch,MagicMock
from django.test import TestCase,Client,override_settings
from django.core import mail
from django.contrib.auth import get_user_model
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from django.utils import timezone
from .models import Application,Provider,ProviderReferral,ProviderReferralEvent,PatientProfile
from . import referral
from .tests import PASSWORD

SECRET='fixture-referral-key-abcdefghij-9876543210'
TOKEN='OpaqueFixturePartnerSelection123456789'
@override_settings(SIGNUPS_OPEN=True,HEALTH_REFERRAL_ENABLED=True,HEALTH_REFERRAL_SECRET=SECRET)
class ProviderReferralTests(TestCase):
    def fields(self,**changes):
        return dict(email='provider@example.invalid',role='doctor',label='Test provider',consent='on',representative_name='Fictional Representative',designation='private_doctor',institution_kind='solo',location='Fixture location',referral_source='partner',referral_proof=referral.seal(TOKEN))|changes
    def start(self,c,**changes):
        r=c.post('/register/',self.fields(**changes));self.assertContains(r,'Check your email')
        return parse_qs(urlparse(re.search(r'https?://\S+',mail.outbox[-1].body).group()).query)['token'][0]
    def claim(self,c,raw):
        r=c.post('/verify/',dict(token=raw,new_password1=PASSWORD,new_password2=PASSWORD));self.assertEqual(r.status_code,302)
        return Provider.objects.get(user__email='provider@example.invalid')
    def test_source_selection_lookup_and_privacy(self):
        c=Client(enforce_csrf_checks=True)
        page=c.get('/register/?ref=CODE123')
        self.assertContains(page,'health-referral-choice');self.assertContains(page,'data-prefill="CODE123"');self.assertContains(page,'health-referral.js')
        self.assertNotContains(c.get('/patient/register/'),'health-referral-choice')
        self.assertEqual(c.post('/provider/referral-lookup/',{'query':'Some'},content_type='application/json').status_code,403)
        csrf=c.cookies['apt_health_onboard_csrf'].value
        with patch('onboard.referral.global_call',return_value=(200,{'matches':[{'alias':'Public Partner','selectionToken':TOKEN},{'alias':'private@example.invalid','selectionToken':TOKEN},{'alias':'Bad 123456789','selectionToken':TOKEN}]})) as outbound:
            r=c.post('/provider/referral-lookup/',{'query':'Code123','mode':'exact_code'},content_type='application/json',HTTP_X_CSRFTOKEN=csrf)
            self.assertEqual(r.status_code,200);result=r.json()['matches'];self.assertEqual(len(result),1);self.assertEqual(result[0]['alias'],'Public Partner')
            self.assertEqual(referral.open_proof(result[0]['selectionProof']),TOKEN)
            outbound.assert_called_once_with(dict(action='lookup',query='Code123',mode='exact_code'))
            self.assertEqual(c.post('/provider/referral-lookup/',{'query':'private@example.invalid'},content_type='application/json',HTTP_X_CSRFTOKEN=csrf).status_code,400)
            self.assertEqual(outbound.call_count,1)
    def test_registration_only_after_verified_email_and_trial_unchanged(self):
        c=Client();raw=self.start(c)
        self.assertEqual(ProviderReferralEvent.objects.count(),0)
        self.assertIsNone(ProviderReferral.objects.get().provider_id)
        p=self.claim(c,raw);row=ProviderReferral.objects.get(provider=p)
        self.assertIsNone(p.trial_started)
        self.assertEqual(row.source,'partner')
        self.assertEqual(list(ProviderReferralEvent.objects.values_list('action',flat=True)),['register'])
        self.assertContains(Client().post('/verify/',dict(token=raw,new_password1=PASSWORD,new_password2=PASSWORD)),'Link unavailable')
        self.assertEqual(ProviderReferralEvent.objects.count(),1)
        self.assertEqual(Client().post(f'/office/review/{p.pk}/',{'decision':'approved','confirmed':'yes'}).status_code,403)
        self.assertEqual(ProviderReferralEvent.objects.count(),1)
    def test_forged_proof_and_direct(self):
        c=Client();out=c.post('/register/',self.fields(referral_proof='forged-value-forged'));self.assertContains(out,'Referral selection expired or invalid')
        self.assertEqual(Application.objects.count(),0)
        out=c.post('/register/',self.fields(referral_source='direct'));self.assertContains(out,'Clear your selected partner')
        raw=self.start(c,referral_source='social_media',referral_proof='');p=self.claim(c,raw)
        with patch('onboard.referral.global_call',return_value=(200,{'ok':True,'status':'unattributed'})) as call:
            self.assertEqual(referral.drain(),{'sent':1,'pending':0,'review':0})
        row=ProviderReferral.objects.get(provider=p);rid=str(row.registration_id)
        call.assert_called_once_with(dict(action='register',customerId=rid,registrationId=rid,source='social_media'))
    @override_settings(OFFICE_OWNER_EMAIL='office@example.invalid')
    def test_approval_order_retry_and_trial(self):
        c=Client();raw=self.start(c);p=self.claim(c,raw)
        staff=get_user_model().objects.create_user('office@example.invalid',email='office@example.invalid',password=PASSWORD,is_staff=True)
        device=TOTPDevice.objects.create(user=staff,name='office',confirmed=True)
        otp=f'{TOTP(device.bin_key,device.step,device.t0,device.digits,device.drift).token():06d}'
        office=Client();self.assertEqual(office.post('/office/login/',{'username':staff.username,'password':PASSWORD,'otp':otp}).status_code,302)
        self.assertContains(office.post(f'/office/review/{p.pk}/',{'decision':'approved','confirmed':'yes'}),'Verification incomplete')
        self.assertEqual(ProviderReferralEvent.objects.count(),1)
        from .test_verification import fixture_evidence
        fixture_evidence(p)
        self.assertEqual(office.post(f'/office/review/{p.pk}/',{'decision':'approved','confirmed':'yes'}).status_code,302)
        p.refresh_from_db();self.assertIsNotNone(p.trial_started)
        self.assertEqual(list(ProviderReferralEvent.objects.order_by('sequence').values_list('action',flat=True)),['register','approved','active'])
        self.assertEqual(office.post(f'/office/review/{p.pk}/',{'decision':'approved','confirmed':'yes'}).status_code,302)
        self.assertEqual(ProviderReferralEvent.objects.count(),3)
        with patch('onboard.referral.global_call',side_effect=OSError('test outage')) as call:
            self.assertEqual(referral.drain(),{'sent':0,'pending':1,'review':0});self.assertEqual(call.call_count,1)
        row=ProviderReferral.objects.get(provider=p);rid=str(row.registration_id)
        event=ProviderReferralEvent.objects.get(sequence=0);event.available_at=timezone.now()-timedelta(seconds=1);event.save(update_fields=['available_at'])
        with patch('onboard.referral.global_call',side_effect=[(200,{'ok':True,'status':'attributed'}),(200,{'ok':True,'status':'approved'}),(200,{'ok':True,'status':'active'})]) as call:
            self.assertEqual(referral.drain(),{'sent':3,'pending':0,'review':0})
        bodies=[x.args[0] for x in call.call_args_list]
        self.assertEqual(bodies[0],dict(action='register',customerId=rid,registrationId=rid,source='partner',selectionToken=TOKEN))
        self.assertEqual([b['status'] for b in bodies[1:]],['approved','active'])
        self.assertEqual(set(bodies[1]),{'action','registrationId','customerId','eventId','status'})
        row.refresh_from_db();self.assertEqual(row.selection_proof,'')
        self.assertEqual(referral.drain(),{'sent':0,'pending':0,'review':0})
    def test_review_blocks_following_status_and_lease(self):
        p=self.claim(Client(),self.start(Client()))
        referral.queue_approval(p);a=referral.claim();self.assertIsNotNone(a);self.assertIsNone(referral.claim())
        with patch('onboard.referral.global_call',return_value=(409,{'error':'selection_unavailable'})):
            self.assertEqual(referral.deliver_one(a),'review')
        self.assertTrue(referral.complete(a,'review'));self.assertFalse(referral.complete(a,'sent'));self.assertIsNone(referral.claim())
    def test_disabled_feature_does_not_backfill(self):
        with override_settings(HEALTH_REFERRAL_ENABLED=False):
            c=Client();self.assertNotContains(c.get('/register/'),'health-referral-choice')
            self.assertEqual(c.post('/provider/referral-lookup/',{'query':'Code123'},content_type='application/json').status_code,403)
            raw=self.start(c);self.claim(c,raw);self.assertEqual(ProviderReferral.objects.count(),0);self.assertEqual(ProviderReferralEvent.objects.count(),0)
    def test_product_signed_fixed_destination_only(self):
        with patch('onboard.referral.request.build_opener') as build:
            resp=MagicMock();resp.status=200;resp.read.return_value=b'{"matches":[]}';build.return_value.open.return_value.__enter__.return_value=resp
            self.assertEqual(referral.global_call({'action':'lookup','query':'abc'}),(200,{'matches':[]}))
            req=build.return_value.open.call_args.args[0]
            self.assertEqual(req.full_url,referral.ENDPOINT)
            headers={k.lower():v for k,v in req.header_items()}
            self.assertEqual(headers['x-apt-product'],'smart-health')
            expected=hmac.new(SECRET.encode(),b'\n'.join([b'smart-health',headers['x-apt-timestamp'].encode(),headers['x-apt-nonce'].encode(),req.data]),hashlib.sha256).hexdigest()
            self.assertTrue(hmac.compare_digest(headers['x-apt-signature'],expected))
            uuid.UUID(headers['x-apt-nonce'])
            self.assertIs(build.call_args.args[0],referral.NoRedirect)
