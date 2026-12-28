from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from .models import Provider,TeamMember,FacilityBranch,FacilityDepartment,OperationsAudit
from .test_verification import fixture_evidence
U=get_user_model()
PW='Fixture-Directory-Passphrase-123!'
URL='/facility/directory/'
def account(name,staff=False):
    e=name+'@example.invalid'
    return U.objects.create_user(e,email=e,password=PW,is_staff=staff)
def mfa(u,path='/operations/mfa/'):
    c=Client();c.force_login(u);d=TOTPDevice.objects.create(user=u,name='fixture',confirmed=True)
    code=f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
    assert c.post(path,{'otp':code}).status_code==302
    return c
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class DirectoryTests(TestCase):
    def setUp(self):
        self.u=account('hospital')
        self.p=Provider.objects.create(user=self.u,role='hospital',label='Fixture hospital',status='approved');fixture_evidence(self.p)
        self.c=mfa(self.u)
        self.other=account('clinic')
        self.other_p=Provider.objects.create(user=self.other,role='clinic',label='Fixture clinic',status='approved');fixture_evidence(self.other_p)
        self.oc=mfa(self.other)
    def branch(self):
        self.assertEqual(self.c.post(URL,{'name':'Main Branch','address':'Fixture address'}).status_code,302)
        return FacilityBranch.objects.get(provider=self.p)
    def test_branch_and_department_workflow(self):
        b=self.branch();url=f'{URL}{b.pk}/'
        self.assertContains(self.c.get('/operations/workspace/'),'Facility directory')
        self.assertContains(self.c.post(URL,{'name':' main branch ','address':'Second address'}),'already registered')
        self.assertEqual(self.c.post(url,{'action':'add_department','name':'Women’s Ward','kind':'ward','installed_beds':12}).status_code,302)
        dep=FacilityDepartment.objects.get(branch=b)
        self.assertContains(self.c.post(url,{'action':'add_department','name':'Reception','kind':'reception','installed_beds':2}),'Only an inpatient ward')
        self.assertContains(self.c.get(URL),'12')
        self.assertEqual(self.c.post(url,{'action':'edit_department','department':dep.pk,'name':'Ward A','kind':'ward','installed_beds':16}).status_code,302)
        self.assertContains(self.c.get(url),'16 installed beds')
        self.assertEqual(self.c.post(url+'state/',{'action':'archive'}).status_code,403)
        self.assertEqual(self.c.post(url+'state/',{'action':'archive','department':dep.pk}).status_code,302)
        self.assertEqual(self.c.post(url+'state/',{'action':'archive'}).status_code,302)
        self.assertContains(self.c.get(URL+'?status=archived'),'Main Branch')
        self.assertEqual(self.c.post(url+'state/',{'action':'restore'}).status_code,302)
        self.assertEqual(self.c.post(url+'state/',{'action':'restore','department':dep.pk}).status_code,302)
        self.assertTrue(FacilityDepartment.objects.get(pk=dep.pk).active)
        self.assertTrue(OperationsAudit.objects.filter(actor=self.u,provider=self.p,event='facility_department_restore').exists())
    def test_tenant_scope_revocation_and_staff(self):
        b=self.branch();url=f'{URL}{b.pk}/'
        self.assertNotContains(self.oc.get(URL),'Main Branch')
        self.assertEqual(self.oc.get(url).status_code,404)
        self.assertEqual(self.oc.post(url,{'action':'edit_branch','name':'Hijack','address':'X'}).status_code,404)
        staff=account('reception');TeamMember.objects.create(user=staff,provider=self.p,name='Fixture Reception',role='reception')
        r=mfa(staff);self.assertContains(r.get(url),'Read-only')
        self.assertEqual(r.post(url,{'action':'add_department','name':'X','kind':'ward','installed_beds':2}).status_code,403)
        self.assertEqual(r.post(url+'state/',{'action':'archive'}).status_code,403)
        admin=account('facility-admin');TeamMember.objects.create(user=admin,provider=self.p,name='Fixture Admin',role='facility_admin');a=mfa(admin)
        self.assertEqual(a.post(url,{'action':'add_department','name':'Outpatient','kind':'outpatient','installed_beds':0}).status_code,302)
        otp_free=Client();otp_free.force_login(self.u);self.assertEqual(otp_free.get(URL).status_code,403)
        founder=account('founder',True);f=Client();d=TOTPDevice.objects.create(user=founder,name='fixture',confirmed=True)
        code=f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
        self.assertEqual(f.post('/office/login/',{'username':founder.username,'password':PW,'otp':code}).status_code,302)
        self.assertEqual(f.get(URL).status_code,403)
        self.p.status='revoked';self.p.save(update_fields=['status'])
        self.assertEqual(self.c.get(URL).status_code,403)
        self.assertEqual(r.get(URL).status_code,403)
        self.assertEqual(a.get(URL).status_code,403)
