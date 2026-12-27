import re
from unittest.mock import patch
from django.contrib.auth import get_user_model
from django.core import mail
from django.test import Client, TestCase, override_settings
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from .office_recovery import STATE, URL, new_key
from .models import OperationsAudit

U=get_user_model()
PW='Fixture-Office-Recovery-321!'
@override_settings(ALLOWED_HOSTS=['testserver'],OFFICE_OWNER_EMAIL='founder@example.invalid')
class RecoveryTest(TestCase):
    def setUp(self):
        self.owner=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.old=TOTPDevice.objects.create(user=self.owner,name='Original',confirmed=True)
        self.client=Client()
    def signin(self,c=None):
        c=c or self.client
        self.assertRedirects(c.post('/login/',{'username':self.owner.username,'password':PW}),'/office/mfa/',fetch_redirect_response=False)
        self.assertContains(c.get('/office/mfa/'),'Lost Authenticator?')
    def begin(self,c=None):
        c=c or self.client
        self.signin(c)
        self.assertRedirects(c.post(URL,{'action':'send'}),URL,fetch_redirect_response=False)
        self.assertEqual(mail.outbox[-1].to,[self.owner.email])
        return re.search(r'recovery code: ([0-9]{8})',mail.outbox[-1].body).group(1)
    def verify(self,c,email_code):
        p=c.session[STATE]
        return c.post(URL,{'action':'verify','nonce':p['nonce'],'code':email_code})
    def confirm(self,c,otp):
        p=c.session[STATE]
        return c.post(URL,{'action':'confirm','nonce':p['nonce'],'otp':otp})
    def newcode(self,c):
        d=TOTPDevice(key=new_key(c.session[STATE]))
        return f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
    def test_full_flow_requires_both_proofs_then_atomically_replaces(self):
        email_code=self.begin()
        self.assertNotContains(self.client.get(URL),'setup-key')
        self.assertEqual(self.client.get('/super-admin/').status_code,302)
        self.assertContains(self.verify(self.client,'11111111' if email_code!='11111111' else '22222222'),'Recovery code not accepted')
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
        self.assertRedirects(self.verify(self.client,email_code),URL,fetch_redirect_response=False)
        self.assertContains(self.client.get(URL),'Copy setup key')
        self.assertNotIn('digest',self.client.session[STATE])
        self.assertEqual(self.client.get('/super-admin/').status_code,302)
        good=self.newcode(self.client)
        self.assertContains(self.confirm(self.client,'000000' if good!='000000' else '111111'),'New code not accepted')
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
        self.assertRedirects(self.confirm(self.client,good),'/office/',fetch_redirect_response=False)
        self.assertFalse(TOTPDevice.objects.filter(pk=self.old.pk).exists())
        self.assertEqual(TOTPDevice.objects.filter(user=self.owner,confirmed=True).count(),1)
        self.assertTrue(OperationsAudit.objects.filter(actor=self.owner,event='office_authenticator_recovered').exists())
        self.assertEqual(self.client.get('/office/').status_code,200)
        self.assertNotIn(STATE,self.client.session)
    def test_anonymous_and_other_sessions_denied(self):
        self.assertEqual(self.client.get(URL).status_code,302)
        self.assertEqual(self.client.post(URL,{'action':'send'}).status_code,302)
        self.assertEqual(len(mail.outbox),0)
        code=self.begin()
        other=Client();self.signin(other)
        self.assertNotContains(other.get(URL),'setup-key')
        self.assertEqual(other.post(URL,{'action':'verify','nonce':self.client.session[STATE]['nonce'],'code':code}).status_code,200)
        self.assertNotContains(other.get(URL),'setup-key')
        self.assertEqual(TOTPDevice.objects.filter(user=self.owner).count(),1)
    def test_no_email_on_get_and_cancel_retains_old(self):
        self.signin()
        self.assertEqual(self.client.get(URL).status_code,200)
        self.assertEqual(len(mail.outbox),0)
        self.client.post(URL,{'action':'send'})
        self.assertEqual(len(mail.outbox),1)
        self.client.post(URL,{'action':'send'})
        self.assertEqual(len(mail.outbox),1)
        self.client.post(URL,{'action':'cancel'})
        self.assertNotIn(STATE,self.client.session)
        self.assertEqual(TOTPDevice.objects.filter(user=self.owner,confirmed=True).count(),1)
    def test_expiry_and_change_to_confirmed_factor(self):
        code=self.begin()
        self.verify(self.client,code)
        p=self.client.session[STATE]
        sess=self.client.session;p['expires']=0;sess[STATE]=p;sess.save()
        self.assertNotContains(self.client.get(URL),'setup-key')
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
    def test_stale_factor_cannot_be_replaced(self):
        code=self.begin();self.verify(self.client,code)
        good=self.newcode(self.client);p=self.client.session[STATE]
        n=TOTPDevice.objects.create(user=self.owner,name='New elsewhere',confirmed=True)
        r=self.client.post(URL,{'action':'confirm','nonce':p['nonce'],'otp':good})
        self.assertEqual(r.status_code,200)
        self.assertTrue(TOTPDevice.objects.filter(pk=n.pk,confirmed=True).exists())
        self.assertNotContains(self.client.get(URL),'setup-key')
    def test_send_failure_does_not_provision(self):
        self.signin()
        with patch('onboard.mail.send_office_recovery_code',side_effect=RuntimeError('test')):
            self.assertContains(self.client.post(URL,{'action':'send'}),'did not accept')
        self.assertNotIn(STATE,self.client.session)
        self.assertTrue(TOTPDevice.objects.filter(pk=self.old.pk,confirmed=True).exists())
    def test_password_change_invalidates_pending(self):
        code=self.begin()
        self.owner.set_password('Fixture-New-Office-987!');self.owner.save()
        self.assertEqual(self.verify(self.client,code).status_code,302)
        self.assertEqual(TOTPDevice.objects.filter(user=self.owner,confirmed=True).count(),1)

    @override_settings(PUBLIC=True,ALLOWED_HOSTS=['hospital.bjsub.com.ng'],SIGNUPS_OPEN=False,RESEND_KEY='re_fixture',SESSION_COOKIE_SECURE=True,CSRF_COOKIE_SECURE=True,SECURE_SSL_REDIRECT=True,SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https'))
    def test_https_browser_form_keeps_csrf_and_recovers(self):
        host='https://hospital.bjsub.com.ng'
        c=Client(enforce_csrf_checks=True,HTTP_HOST='hospital.bjsub.com.ng',HTTP_X_FORWARDED_PROTO='https',HTTP_X_REAL_IP='203.0.113.10')
        def form_token(path):
            page=c.get(path)
            self.assertEqual(page.status_code,200)
            self.assertEqual(page['Referrer-Policy'],'same-origin')
            return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"',page.content.decode()).group(1)
        def post(path,payload):
            return c.post(path,dict(payload,csrfmiddlewaretoken=form_token(path)),HTTP_ORIGIN=host,HTTP_REFERER=host+path)
        self.assertEqual(post('/login/',{'username':self.owner.username,'password':PW}).status_code,302)
        token=form_token(URL)
        with patch('onboard.mail.send_office_recovery_code') as send:
            self.assertEqual(c.post(URL,{'action':'send','csrfmiddlewaretoken':token},HTTP_ORIGIN='null').status_code,403)
            self.assertEqual(c.post(URL,{'action':'send','csrfmiddlewaretoken':token},HTTP_ORIGIN='https://other.example.invalid').status_code,403)
            self.assertEqual(c.post(URL,{'action':'send'},HTTP_ORIGIN=host).status_code,403)
            send.assert_not_called()
            self.assertEqual(post(URL,{'action':'send'}).status_code,302)
            send.assert_called_once()
            email_code=send.call_args.args[1]
        self.assertEqual(post(URL,{'action':'verify','nonce':c.session[STATE]['nonce'],'code':email_code}).status_code,302)
        self.assertEqual(post(URL,{'action':'confirm','nonce':c.session[STATE]['nonce'],'otp':self.newcode(c)}).status_code,302)
        self.assertFalse(TOTPDevice.objects.filter(pk=self.old.pk).exists())
        self.assertEqual(c.get('/office/').status_code,200)
        self.assertEqual(c.get('/office/security/')['Referrer-Policy'],'same-origin')
