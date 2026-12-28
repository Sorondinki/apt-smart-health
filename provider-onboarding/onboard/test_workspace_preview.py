from html.parser import HTMLParser
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import Client,TestCase,override_settings
from django.test.utils import CaptureQueriesContext
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from .workspace_preview import PAGES

class PageMarkup(HTMLParser):
    def __init__(self):
        super().__init__();self.anchors=[];self.controls=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='a':self.anchors.append(a.get('href',''))
        if tag in ('form','button','input','textarea','select','script','iframe'):self.controls.append(tag)

U=get_user_model()
PW='Fictional-Workspace-Password!123'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class WorkspacePreviewTests(TestCase):
    def setUp(self):
        user=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.otp=Client();dev=TOTPDevice.objects.create(user=user,name='fixture',confirmed=True)
        otp=f'{TOTP(dev.bin_key,dev.step,dev.t0,dev.digits,dev.drift).token():06d}'
        self.assertEqual(self.otp.post('/office/login/',{'username':user.username,'password':PW,'otp':otp}).status_code,302)
        self.no_otp=Client();self.no_otp.force_login(user)
        other=U.objects.create_user('staff@example.invalid',email='staff@example.invalid',password=PW,is_staff=True)
        other_dev=TOTPDevice.objects.create(user=other,name='fixture',confirmed=True)
        self.other=Client();self.other.force_login(other)
        # Simulate an unrelated MFA-verified session, not an owner credential.
        session=self.other.session;session['otp_device_id']=other_dev.persistent_id;session.save()
    def test_preview_allowed_only_to_founder_with_mfa(self):
        path='/office/workspace-preview/'
        self.assertEqual(Client().get(path).status_code,302)
        self.assertEqual(self.no_otp.get(path).status_code,403)
        self.assertEqual(self.other.get(path).status_code,403)
        self.assertEqual(self.otp.get(path+'missing/').status_code,404)
        self.assertEqual(self.otp.post(path).status_code,405)
        self.assertEqual(self.otp.post(path+'patient/').status_code,405)
    def test_all_roles_are_static_and_contain_only_preview_links(self):
        paths=['/office/workspace-preview/']+['/office/workspace-preview/'+slug+'/' for slug in PAGES]
        for path in paths:
            with CaptureQueriesContext(connection) as ctx:
                response=self.otp.get(path)
            self.assertEqual(response.status_code,200,path)
            self.assertEqual(response['Cache-Control'],'no-store')
            self.assertFalse(any('onboard_' in q['sql'].lower() for q in ctx.captured_queries), 'preview touched operational data: '+path)
            markup=PageMarkup();markup.feed(response.content.decode())
            self.assertFalse(markup.controls,path)
            self.assertTrue(all(h.startswith('/office/workspace-preview/') or h=='/super-admin/' for h in markup.anchors),path)
            self.assertContains(response,'DEMO')
        invoice=self.otp.get('/office/workspace-preview/invoice/')
        self.assertContains(invoice,'DEMO · NOT PAYABLE')
        self.assertContains(invoice,'No actual patient, provider, receipt, invoice, payment or medical service')
