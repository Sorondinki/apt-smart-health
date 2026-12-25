from datetime import timedelta
from django.core.files.uploadedfile import SimpleUploadedFile
from django.contrib.auth import get_user_model
from django.test import TestCase,Client,override_settings
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,ProviderEvidence,ReviewEvent
from .verification import required, encrypt, decrypt, purge_evidence, valid
PDF=b'%PDF-1.4\nfictional certificate test only\n%%EOF\n'
PW='Fictional-Health-Test-Password!123'
def fixture_evidence(p):
    from .identity import DESIGNATIONS,KINDS
    if not p.representative_name:
        p.representative_name='Fictional representative';p.designation=DESIGNATIONS[p.role][0][0];p.institution_kind=KINDS[p.role][0][0];p.location='Fixture location';p.profile_verified=(p.status=='approved');p.save(update_fields=['representative_name','designation','institution_kind','location','profile_verified'])
    for k in required(p):
        ProviderEvidence.objects.create(provider=p,kind=k,issuer='Fictional authority',reference='FIXTURE',expires=timezone.localdate()+timedelta(days=365),encrypted=encrypt(p,k,PDF))
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class VerificationTests(TestCase):
    def setUp(self):
        U=get_user_model()
        self.doc=U.objects.create_user('hospital@example.invalid',email='hospital@example.invalid',password=PW)
        self.provider=Provider.objects.create(user=self.doc,role='hospital',label='Test hospital',representative_name='Test CMD',designation='cmd',institution_kind='general',location='Fixture region')
        self.client.force_login(self.doc)
        self.owner=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        d=TOTPDevice.objects.create(user=self.owner,name='fixture',confirmed=True)
        self.office=Client()
        self.assertEqual(self.office.post('/office/login/',{'username':self.owner.username,'password':PW,'otp':f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'}).status_code,302)
    def upload(self,k,data=PDF):
        return self.client.post('/provider/evidence/'+k+'/',{'issuer':'Test authority','reference':'FIXTURE','expires':(timezone.localdate()+timedelta(days=365)).isoformat(),'password':PW,'consent':'on','document':SimpleUploadedFile('certificate.pdf',data,content_type='application/pdf')})
    def test_kyb_upload_approval_and_access(self):
        self.assertContains(self.client.get('/provider/verification/'),'KYC / KYB')
        self.assertContains(self.office.post(f'/office/review/{self.provider.pk}/',{'decision':'approved','confirmed':'yes'}),'Verification incomplete')
        for k in required(self.provider):self.assertEqual(self.upload(k).status_code,302)
        e=ProviderEvidence.objects.first();self.assertNotIn(PDF,bytes(e.encrypted));self.assertEqual(decrypt(e),PDF)
        self.assertEqual(self.client.get(f'/office/evidence/{e.pk}/').status_code,403)
        self.assertEqual(Client().get(f'/office/evidence/{e.pk}/').status_code,403)
        r=self.office.get(f'/office/evidence/{e.pk}/');self.assertEqual(r.content,PDF);self.assertIn('attachment',r['Content-Disposition']);self.assertEqual(r['Cache-Control'],'no-store')
        self.assertEqual(self.office.post(f'/office/review/{self.provider.pk}/',{'decision':'approved','confirmed':'yes'}).status_code,302)
        self.provider.refresh_from_db();self.assertTrue(valid(self.provider))
        self.assertEqual(self.upload('facility').status_code,302);self.provider.refresh_from_db();self.assertEqual(self.provider.status,'pending')
        self.assertTrue(ReviewEvent.objects.filter(provider=self.provider,action='evidence_access').exists())
    def test_invalid_and_retention(self):
        self.assertContains(self.upload('facility',b'NOT PDF'),'Submit a PDF certificate')
        self.assertFalse(ProviderEvidence.objects.exists())
        fixture_evidence(self.provider);ProviderEvidence.objects.update(submitted=timezone.now()-timedelta(days=91))
        purge_evidence();self.assertFalse(ProviderEvidence.objects.exclude(encrypted=b'').exists())
        self.assertEqual(self.office.get(f'/office/evidence/{ProviderEvidence.objects.first().pk}/').status_code,410)
