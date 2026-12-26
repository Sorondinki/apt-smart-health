from django.contrib.auth import get_user_model
from django.test import TestCase, Client, override_settings
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import OperationsAudit
from .office_security import PENDING, URL

PW='Fixture-Office-Security-123!'
U=get_user_model()
def code(d):
    return f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'

@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class OfficeSecurityTests(TestCase):
    def setUp(self):
        self.owner=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.old=TOTPDevice.objects.create(user=self.owner,name='Existing',confirmed=True)
        self.office=Client()
        self.assertEqual(self.office.post('/office/login/',{'username':self.owner.username,'password':PW,'otp':code(self.old)}).status_code,302)
        self.other=Client()
        self.other.force_login(self.owner)
    def start(self,**extra):
        # Fixture simulates a new TOTP time step without using wall-clock sleeps.
        TOTPDevice.objects.filter(pk=self.old.pk).update(last_t=-1)
        payload={'action':'start','password':PW,'otp':code(self.old)}
        payload.update(extra)
        return self.office.post(URL,payload)
    def test_only_verified_owner_can_access(self):
        self.assertEqual(Client().get(URL).status_code,403)
        self.assertEqual(self.other.get(URL).status_code,403)
        staff=U.objects.create_user('staff@example.invalid',email='staff@example.invalid',password=PW,is_staff=True)
        c=Client();c.force_login(staff)
        self.assertEqual(c.post(URL,{'action':'start'}).status_code,403)
        self.assertContains(self.office.get(URL),'Security &amp; 2FA')
        self.assertContains(self.office.get('/office/'),URL)
        self.assertEqual(self.office.get(URL)['Cache-Control'],'no-store')
        self.assertNotIn(PENDING,self.office.session)
    def test_reauthentication_and_cancel(self):
        self.assertContains(self.start(password='incorrect'),'Unable to verify')
        self.assertNotIn(PENDING,self.office.session)
        self.assertEqual(self.start().status_code,302)
        self.assertContains(self.office.get(URL),'Setup key (private)')
        self.assertEqual(TOTPDevice.objects.filter(user=self.owner).count(),1)
        self.assertEqual(self.office.post(URL,{'action':'cancel'}).status_code,302)
        self.assertNotIn(PENDING,self.office.session)
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
    def test_wrong_new_code_and_rotation(self):
        self.assertEqual(self.start().status_code,302)
        p=self.office.session[PENDING]
        new=TOTPDevice(user=self.owner,key=p['key'])
        good=code(new)
        bad='000000' if good!='000000' else '111111'
        self.assertContains(self.office.post(URL,{'action':'confirm','nonce':p['nonce'],'otp':bad}),'New code not accepted')
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
        self.assertEqual(TOTPDevice.objects.filter(user=self.owner).count(),1)
        self.assertEqual(self.office.post(URL,{'action':'confirm','nonce':p['nonce'],'otp':good}).status_code,302)
        self.assertFalse(TOTPDevice.objects.filter(pk=self.old.pk).exists())
        self.assertTrue(TOTPDevice.objects.filter(user=self.owner,key=p['key'],confirmed=True).exists())
        self.assertNotIn(PENDING,self.office.session)
        self.assertContains(self.office.get(URL),'Authenticator updated successfully.')
        self.assertTrue(OperationsAudit.objects.filter(actor=self.owner,event='office_authenticator_rotated').exists())
        self.assertEqual(self.other.get(URL).status_code,403)
    def test_expired_and_stale_nonce(self):
        self.assertEqual(self.start().status_code,302)
        p=self.office.session[PENDING]
        self.assertContains(self.office.post(URL,{'action':'confirm','nonce':'wrong','otp':'123456'}),'Setup expired or changed')
        session=self.office.session
        p['expires']=0
        session[PENDING]=p;session.save()
        self.assertContains(self.office.post(URL,{'action':'confirm','nonce':p['nonce'],'otp':'123456'}),'Setup expired or changed')
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
