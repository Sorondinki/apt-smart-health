import re,json
from datetime import timedelta
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from django.utils import timezone
from .models import ConsultationRoom,ConsultationSignal
@override_settings(OFFICE_OWNER_EMAIL='pilot-office@example.invalid')
class ConsultationTests(TestCase):
    def setUp(self):
        self.pswd='Fictional-Office-Passphrase-781!'
        self.owner=get_user_model().objects.create_user('pilot-office@example.invalid',email='pilot-office@example.invalid',password=self.pswd,is_staff=True)
        self.device=TOTPDevice.objects.create(user=self.owner,name='test',confirmed=True)
        self.office=Client()
        otp=f'{TOTP(self.device.bin_key,self.device.step,self.device.t0,self.device.digits,self.device.drift).token():06d}'
        self.assertEqual(self.office.post('/office/login/',{'username':self.owner.username,'password':self.pswd,'otp':otp}).status_code,302)
    def codes(self):
        response=self.office.post('/office/consultation/create/')
        self.assertEqual(response.status_code,200)
        raw=response.content.decode()
        p=re.search(r'id="patient-code" readonly value="([^"]+)"',raw).group(1)
        d=re.search(r'id="doctor-code" readonly value="([^"]+)"',raw).group(1)
        self.assertNotEqual(p,d)
        self.assertNotEqual(ConsultationRoom.objects.latest('id').patient_code,p)
        return p,d
    def claim(self,c,code):
        return c.post('/consultation/pilot/',{'code':code,'consent':'on'})
    def post_signal(self,c,kind,payload):
        return c.post('/consultation/signal/',json.dumps(dict(kind=kind,payload=payload)),content_type='application/json')
    def test_office_only_and_media_policy(self):
        anon=Client()
        self.assertEqual(anon.post('/office/consultation/create/').status_code,403)
        self.assertEqual(anon.get('/consultation/room/').status_code,302)
        self.assertEqual(anon.get('/consultation/events/').status_code,403)
        self.assertIn('camera=()',anon.get('/').headers['Permissions-Policy'])
        p,d=self.codes();self.assertEqual(self.claim(anon,p).status_code,302)
        self.assertIn('camera=(self)',anon.get('/consultation/room/').headers['Permissions-Policy'])
        self.assertEqual(anon.session['consult_role'],'patient')
        self.assertNotContains(anon.get('/consultation/room/'),d)
        self.assertEqual(self.claim(Client(),p).status_code,200)
    def test_real_signalling_contract_and_isolation(self):
        p,d=self.codes();patient,doctor,outsider=Client(),Client(),Client()
        self.assertEqual(self.claim(patient,p).status_code,302)
        self.assertEqual(self.claim(doctor,d).status_code,302)
        self.assertEqual(self.post_signal(patient,'offer',{'type':'offer','sdp':'v=0\r\n'}).status_code,400)
        self.assertEqual(self.post_signal(outsider,'ready',{}).status_code,403)
        self.assertEqual(self.post_signal(patient,'ready',{}).status_code,200)
        self.assertEqual(self.post_signal(doctor,'ready',{}).status_code,200)
        self.assertEqual(self.post_signal(doctor,'offer',{'type':'offer','sdp':'v=0\r\n'}).status_code,200)
        self.assertEqual(self.post_signal(patient,'answer',{'type':'answer','sdp':'v=0\r\n'}).status_code,200)
        self.assertEqual(self.post_signal(patient,'ice',{'candidate':'candidate:example','sdpMLineIndex':0}).status_code,200)
        doc_events=doctor.get('/consultation/events/').json()['events']
        self.assertEqual([x['kind'] for x in doc_events],['ready','answer','ice'])
        pat_events=patient.get('/consultation/events/').json()['events']
        self.assertEqual([x['kind'] for x in pat_events],['ready','offer'])
        other_p,other_d=self.codes();self.assertEqual(self.claim(outsider,other_p).status_code,302)
        self.assertEqual(outsider.get('/consultation/events/').json()['events'],[])
        self.assertEqual(self.post_signal(doctor,'hangup',{}).status_code,200)
        self.assertTrue(patient.get('/consultation/events/').json()['ended'])
        self.assertEqual(ConsultationSignal.objects.filter(room__room_id=patient.session['consult_room']).count(),0)
    def test_expiry_blocks_access_and_csrf(self):
        p,d=self.codes();guest=Client();self.assertEqual(self.claim(guest,p).status_code,302)
        ConsultationRoom.objects.update(expires=timezone.now()-timedelta(seconds=1))
        self.assertEqual(guest.get('/consultation/events/').status_code,403)
        self.assertEqual(self.claim(Client(),d).status_code,200)
        self.assertEqual(Client(enforce_csrf_checks=True).post('/consultation/pilot/',{'code':p,'consent':'on'}).status_code,403)
    @override_settings(HEALTH_TURN_SECRET='fictional-test-relay-secret-not-real')
    def test_relay_credentials_only_for_claimed_room(self):
        p,d=self.codes();guest=Client()
        self.assertNotContains(guest.get('/'),'fictional-test-relay-secret-not-real')
        self.assertEqual(guest.get('/consultation/room/').status_code,302)
        self.assertEqual(self.claim(guest,p).status_code,302)
        page=guest.get('/consultation/room/')
        configuration=json.loads(re.search(r'id="rtc-config" type="application/json">([^<]+)</script>',page.content.decode()).group(1))
        # Template output includes an inert JSON script; shared signing key never reaches browser.
        self.assertEqual(configuration['iceTransportPolicy'],'relay')
        self.assertIn(':patient',configuration['iceServers'][0]['username'])
        self.assertNotContains(page,'fictional-test-relay-secret-not-real')
