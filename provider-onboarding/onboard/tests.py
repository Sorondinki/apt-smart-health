import re
from urllib.parse import urlparse,parse_qs
from django.test import TestCase,Client,override_settings
from django.core import mail
from django.contrib.auth import get_user_model
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,Application,ReviewEvent,ROLES
U=get_user_model()
PASSWORD='Provider-test-Passphrase!817'
@override_settings(SIGNUPS_OPEN=True)
class SignupTests(TestCase):
    def request(self,client,role='doctor'):
        from .identity import DESIGNATIONS,KINDS
        email=f'{role}@example.invalid'; r=client.post('/register/',{'email':email,'role':role,'label':'Test provider','consent':'on','representative_name':'Fictional representative','designation':DESIGNATIONS[role][0][0],'institution_kind':KINDS[role][0][0],'location':'Fixture location'}); self.assertContains(r,'Check your email'); text=mail.outbox[-1].body; link=re.search(r'https?://\S+',text).group(); raw=parse_qs(urlparse(link).query)['token'][0]; return email,raw
    def claim(self,c,email,raw):
        self.assertEqual(c.get('/verify/',{'token':raw}).status_code,200)
        self.assertFalse(U.objects.filter(username=email).exists())
        r=c.post('/verify/',{'token':raw,'new_password1':PASSWORD,'new_password2':PASSWORD,'is_staff':True,'role':'office'}); self.assertEqual(r.status_code,302); return Provider.objects.get(user__username=email)
    def test_all_roles_email_claim_and_scope(self):
        for role,_ in ROLES:
            c=Client(); email,token=self.request(c,role); p=self.claim(c,email,token); self.assertEqual(p.role,role); self.assertFalse(p.user.is_staff); self.assertContains(c.get('/workspace/'),'Pending office review'); self.assertEqual(c.get('/office/').status_code,403); self.assertEqual(c.post(f'/office/review/{p.pk}/',{'decision':'approved'}).status_code,403)
            self.assertContains(Client().post('/verify/',{'token':token,'new_password1':PASSWORD,'new_password2':PASSWORD}),'Link unavailable')
        self.assertEqual(Provider.objects.count(),6)
    def test_signup_rate_and_privacy(self):
        c=Client(); self.request(c); self.request(c); before=len(mail.outbox); c.post('/register/',{'email':'doctor@example.invalid','role':'doctor','label':'Test provider','consent':'on','representative_name':'Fictional representative','designation':'private_doctor','institution_kind':'solo','location':'Fixture location'}); self.assertEqual(len(mail.outbox),before)
        c.post('/register/',{'email':'real@gmail.com','role':'doctor','label':'Test provider','consent':'on','representative_name':'Fictional representative','designation':'private_doctor','institution_kind':'solo','location':'Fixture location'}); self.assertEqual(len(mail.outbox),before)
        self.assertTrue(Application.objects.filter(email='doctor@example.invalid').exists())
    def test_password_reset_and_revocation(self):
        c=Client(); email,raw=self.request(c); p=self.claim(c,email,raw); c.post('/logout/'); c.post('/forgot/',{'email':email}); query=parse_qs(urlparse(re.search(r'https?://\S+',mail.outbox[-1].body).group()).query); data={'id':query['id'][0],'token':query['token'][0],'new_password1':'New-test-passphrase-413!','new_password2':'New-test-passphrase-413!'}
        self.assertEqual(c.post('/reset/',data).status_code,302); self.assertContains(c.post('/reset/',data),'Link unavailable'); self.assertEqual(c.post('/login/',{'username':email.upper(),'password':'New-test-passphrase-413!'}).status_code,302)
        p.status='revoked'; p.save(); self.assertEqual(c.get('/workspace/').status_code,403)
    @override_settings(OFFICE_OWNER_EMAIL='office@example.invalid')
    def test_office_mfa_approval(self):
        c=Client(); email,raw=self.request(c); p=self.claim(c,email,raw)
        staff=U.objects.create_user('office@example.invalid',email='office@example.invalid',password=PASSWORD,is_staff=True); d=TOTPDevice.objects.create(user=staff,name='office',confirmed=True)
        web=Client(); web.force_login(staff); self.assertEqual(web.get('/office/').status_code,403); web.logout()
        otp=f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
        r=web.post('/office/login/',{'username':'office@example.invalid','password':PASSWORD,'otp':otp}); self.assertEqual(r.status_code,302); self.assertContains(web.get('/office/'),email)
        from .test_verification import fixture_evidence
        self.assertContains(web.post(f'/office/review/{p.pk}/',{'decision':'approved'}),'Verification incomplete'); fixture_evidence(p)
        self.assertEqual(web.post(f'/office/review/{p.pk}/',{'decision':'approved','confirmed':'yes'}).status_code,302); p.refresh_from_db(); self.assertEqual(p.status,'approved'); self.assertTrue(ReviewEvent.objects.filter(provider=p,reviewer=staff,action='approved').exists()); self.assertContains(c.get('/workspace/'),'Onboarding accepted'); web.logout(); self.assertEqual(web.post('/office/login/',{'username':'office@example.invalid','password':PASSWORD,'otp':otp}).status_code,200)
    def test_closed_and_csrf(self):
        with override_settings(SIGNUPS_OPEN=False): self.assertContains(Client().get('/register/'),'Registration is not open yet')
        self.assertEqual(Client(enforce_csrf_checks=True).post('/register/').status_code,403)
        self.assertEqual(Client().get('/healthz',REMOTE_ADDR='203.0.113.10').status_code,403)

class PublicContractTests(TestCase):
    def test_resend_payload_no_external_send(self):
        from unittest.mock import patch,MagicMock
        import json
        from .mail import send_secure_link
        with override_settings(PUBLIC=True,RESEND_KEY='re_test_not_a_real_key'):
            with patch('onboard.mail.urllib.request.build_opener') as builder:
                mocked=builder.return_value.open
                response=MagicMock(); response.status=200; response.read.return_value=b'{"id":"test-only"}'; mocked.return_value.__enter__.return_value=response
                send_secure_link('candidate@example.invalid','verify','https://hospital.bjsub.com.ng/verify/?token=fictional')
                req=mocked.call_args.args[0]; self.assertEqual(req.full_url,'https://api.resend.com/emails'); self.assertEqual(req.get_header('User-agent'),'APT-Smart-Health/1.0'); payload=json.loads(req.data); self.assertEqual(payload['to'],['candidate@example.invalid']); self.assertIn('health@notify.bjsub.com.ng',payload['from']); self.assertIn('fictional',payload['text'])
    @override_settings(PUBLIC=True,ALLOWED_HOSTS=['hospital.bjsub.com.ng'],SIGNUPS_OPEN=False,SESSION_COOKIE_SECURE=True,CSRF_COOKIE_SECURE=True,SECURE_SSL_REDIRECT=True,SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https'))
    def test_https_and_secure_csrf(self):
        client=Client(HTTP_HOST='hospital.bjsub.com.ng'); self.assertEqual(client.get('/login/').status_code,301)
        response=client.get('/login/',HTTP_X_FORWARDED_PROTO='https',HTTP_X_REAL_IP='203.0.113.10'); self.assertEqual(response.status_code,200); self.assertTrue(response.cookies['apt_health_onboard_csrf']['secure']); self.assertEqual(response['Cache-Control'],'no-store')

    @override_settings(PUBLIC=True,ALLOWED_HOSTS=['hospital.bjsub.com.ng'],SIGNUPS_OPEN=False,SESSION_COOKIE_SECURE=True,CSRF_COOKIE_SECURE=True,SECURE_SSL_REDIRECT=True,SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https'))
    def test_public_home_closed(self):
        c=Client(HTTP_HOST='hospital.bjsub.com.ng',HTTP_X_FORWARDED_PROTO='https',HTTP_X_REAL_IP='203.0.113.10')
        h=c.get('/'); self.assertContains(h,'One platform. Six provider pathways.')
        self.assertContains(h,'Provider intake is currently paused.')
        self.assertNotContains(h,'Office access'); self.assertNotContains(h,'/office/login/')
        self.assertContains(c.get('/register/'),'Registration is not open yet')
        self.assertContains(c.get('/healthz'),'APT HEALTH ONBOARDING OK')
        self.assertEqual(c.get('/office/').status_code,302)
        self.assertEqual(h['Cache-Control'],'no-store')
        self.assertEqual(h['Permissions-Policy'],'camera=(), microphone=(), geolocation=()')

    @override_settings(PUBLIC=True,ALLOWED_HOSTS=['hospital.bjsub.com.ng'],SIGNUPS_OPEN=False,SESSION_COOKIE_SECURE=True,CSRF_COOKIE_SECURE=True,SECURE_SSL_REDIRECT=True,SECURE_PROXY_SSL_HEADER=('HTTP_X_FORWARDED_PROTO','https'))
    @override_settings(OFFICE_OWNER_EMAIL='test-office@example.invalid')
    def test_office_real_form_csrf_and_mfa(self):
        user=U.objects.create_user('test-office@example.invalid',email='test-office@example.invalid',password=PASSWORD,is_staff=True)
        device=TOTPDevice.objects.create(user=user,name='test',confirmed=True)
        otp=f'{TOTP(device.bin_key,device.step,device.t0,device.digits,device.drift).token():06d}'
        client=Client(enforce_csrf_checks=True,HTTP_HOST='hospital.bjsub.com.ng',HTTP_X_FORWARDED_PROTO='https',HTTP_X_REAL_IP='203.0.113.10')
        page=client.get('/office/login/')
        self.assertEqual(page['Referrer-Policy'],'same-origin')
        token=re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"',page.content.decode()).group(1)
        data={'csrfmiddlewaretoken':token,'username':user.username,'password':PASSWORD,'otp':otp}
        self.assertEqual(client.post('/office/login/',data,HTTP_ORIGIN='https://unrelated.example.invalid').status_code,403)
        self.assertEqual(client.post('/office/login/',data).status_code,403)
        self.assertEqual(client.post('/office/login/',data,HTTP_REFERER='https://hospital.bjsub.com.ng/office/login/').status_code,302)
        self.assertEqual(client.get('/office/').status_code,200)

    @override_settings(OFFICE_OWNER_EMAIL='owner@example.invalid')
    def test_unified_signin_owner_only(self):
        owner=U.objects.create_user('owner@example.invalid',email='owner@example.invalid',password=PASSWORD,is_staff=True)
        device=TOTPDevice.objects.create(user=owner,name='owner',confirmed=True)
        other=U.objects.create_user('other@example.invalid',email='other@example.invalid',password=PASSWORD,is_staff=True)
        other_device=TOTPDevice.objects.create(user=other,name='other',confirmed=True)
        other_otp=f'{TOTP(other_device.bin_key,other_device.step,other_device.t0,other_device.digits,other_device.drift).token():06d}'
        client=Client()
        self.assertNotContains(client.get('/'),'Office access')
        self.assertEqual(client.get('/office/mfa/').status_code,302)
        self.assertEqual(client.post('/office/login/',{'username':other.username,'password':PASSWORD,'otp':other_otp}).status_code,200)
        self.assertFalse(client.session.get('_auth_user_id'))
        client.force_login(other)
        self.assertNotContains(client.get('/'),'Office access')
        self.assertEqual(client.get('/office/').status_code,403)
        client.logout()
        self.assertEqual(client.post('/login/',{'username':owner.username,'password':'invalid'}).status_code,200)
        self.assertEqual(client.get('/office/mfa/').status_code,302)
        self.assertRedirects(client.post('/login/',{'username':owner.username,'password':PASSWORD}),'/office/mfa/')
        self.assertFalse(client.session.get('_auth_user_id'))
        self.assertNotContains(client.get('/'),'Office access')
        self.assertEqual(client.post('/office/mfa/',{'otp':'bad'}).status_code,200)
        otp=f'{TOTP(device.bin_key,device.step,device.t0,device.digits,device.drift).token():06d}'
        self.assertRedirects(client.post('/office/mfa/',{'otp':otp}),'/office/')
        self.assertContains(client.get('/'),'Office access')
        self.assertContains(client.get('/office/'),'Verified provider applications')
        client.post('/logout/')
        self.assertNotContains(client.get('/'),'Office access')
        self.assertEqual(client.get('/office/').status_code,302)
