from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django_otp.oath import TOTP
from django_otp.plugins.otp_totp.models import TOTPDevice
from .models import CareControl, Provider
from .navigation import SERVICES, PATHWAYS
U=get_user_model()
PW='Fixture-Navigation-Passphrase-123!'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class NavigationTests(TestCase):
    def test_landing_page_links_and_each_service(self):
        c=Client()
        landing=c.get('/')
        for slug,(_,title,_,links,_) in SERVICES.items():
            url='/services/'+slug+'/'
            self.assertContains(landing,'href="'+url+'"')
            detail=c.get(url)
            self.assertEqual(detail.context["title"],title)
            for _,_,href in links:
                self.assertContains(detail,'href="'+href+'"')
        self.assertEqual(c.get('/services/missing/').status_code,404)
        self.assertEqual(c.post('/services/telemedicine/').status_code,405)
        patient=c.get('/patient/')
        self.assertContains(patient,'href="/services/telemedicine/"')
        self.assertContains(patient,'href="/patient/dashboard/"')
        self.assertContains(patient,'href="/providers/"')

    def test_provider_pathways_preselect_and_retain_intake(self):
        c=Client()
        landing=c.get('/')
        for role,(_,title,_,_) in PATHWAYS.items():
            url='/pathways/'+role+'/'
            self.assertContains(landing,'href="'+url+'"')
            self.assertContains(c.get(url),'href="/register/?role='+role+'"')
            self.assertContains(c.get(url),title)
        self.assertContains(c.get('/register/?role=clinic'),'Registration is not open')
        CareControl.objects.update_or_create(pk=1,defaults={'provider_intake':True})
        for role in PATHWAYS:
            self.assertEqual(c.get('/register/?role='+role).context['form'].initial['role'],role)
        self.assertFalse(c.get('/register/?role=invalid').context['form'].initial)
        self.assertEqual(c.get('/pathways/missing/').status_code,404)

    def test_founder_denied_with_office_return(self):
        founder=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        device=TOTPDevice.objects.create(user=founder,name='fixture',confirmed=True)
        code=f'{TOTP(device.bin_key,device.step,device.t0,device.digits,device.drift).token():06d}'
        c=Client()
        self.assertEqual(c.post('/office/login/',{'username':founder.username,'password':PW,'otp':code}).status_code,302)
        for url in ('/facility/directory/','/doctor/schedule/'):
            page=c.get(url)
            self.assertContains(page,'Your current account does not have this access',status_code=403)
            self.assertContains(page,'Return to Super Admin Office',status_code=403)
            self.assertNotContains(page,'name="count"',status_code=403)
            self.assertNotContains(page,'name="address"',status_code=403)
            self.assertEqual(Client().get(url).status_code,302)
            self.assertEqual(c.post(url,{'name':'unauthorised'}).status_code,403)
