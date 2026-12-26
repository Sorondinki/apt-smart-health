import re
from datetime import timedelta
from urllib.parse import urlparse,parse_qs
from django.core import mail
from django.test import TestCase,Client,override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .models import Provider,TeamMember,TeamInvitation,OperationsMeeting,OperationsAudit,ConsultationRoom
from .test_verification import fixture_evidence
U=get_user_model()
PW='Fictional-APT-Ops-Passphrase-912!'
def otp(d):return f'{TOTP(d.bin_key,d.step,d.t0,d.digits,d.drift).token():06d}'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid',HEALTH_TURN_SECRET='fictional-turn-secret-xxxxxxxxxxxxxxxx')
class OperationsTests(TestCase):
    def setUp(self):
        self.u=U.objects.create_user('founder@example.invalid',email='founder@example.invalid',password=PW,is_staff=True)
        self.office=Client();d=TOTPDevice.objects.create(user=self.u,name='fixture',confirmed=True)
        self.assertEqual(self.office.post('/office/login/',{'username':self.u.username,'password':PW,'otp':otp(d)}).status_code,302)
    def invite(self,client,email,role):
        r=client.post('/operations/team/',{'name':'Test staff','email':email,'role':role,'location':'Test region','confirmed':'on'})
        self.assertContains(r,'Secure invitation sent')
        link=re.search(r'https?://\S+',mail.outbox[-1].body).group()
        return parse_qs(urlparse(link).query)['token'][0]
    def claim(self,token):
        a=Client();self.assertRedirects(a.post('/team/accept/',{'token':token,'new_password1':PW,'new_password2':PW}),'/operations/mfa/',fetch_redirect_response=False)
        row=TeamInvitation.objects.get(digest=__import__('onboard.views',fromlist=['digest']).digest(token));m=TeamMember.objects.get(user__username=row.email)
        self.assertFalse(m.user.is_staff)
        self.assertRedirects(a.get('/operations/workspace/'),'/operations/mfa/',fetch_redirect_response=False)
        self.assertEqual(a.post('/operations/mfa/',{'action':'enrol','password':PW}).status_code,302)
        d=TOTPDevice.objects.get(user=m.user);self.assertEqual(a.post('/operations/mfa/',{'otp':otp(d)}).status_code,302)
        self.assertContains(a.get('/operations/workspace/',follow=True),'Authenticator verified')
        return a,m
    def facility(self,email):
        u=U.objects.create_user(email,email=email,password=PW)
        p=Provider.objects.create(user=u,role='hospital',label='Test facility',status='approved');fixture_evidence(p)
        a=Client();a.force_login(u)
        self.assertRedirects(a.get('/operations/team/'),'/operations/mfa/',fetch_redirect_response=False)
        self.assertEqual(a.post('/operations/mfa/',{'action':'enrol','password':PW}).status_code,302)
        d=TOTPDevice.objects.get(user=u);self.assertEqual(a.post('/operations/mfa/',{'otp':otp(d)}).status_code,302)
        return a,p
    def test_invitation_and_governance(self):
        self.assertContains(self.office.get('/office/'),'FOUNDER EXECUTIVE OFFICE')
        self.assertEqual(Client().get('/operations/team/').status_code,302)
        token=self.invite(self.office,'agent@example.invalid','field_agent');agent,m=self.claim(token)
        self.assertContains(self.office.get('/operations/team/'),'agent@example.invalid')
        self.assertEqual(agent.get('/office/').status_code,403)
        self.assertEqual(agent.post('/operations/team/',{'name':'Bad','email':'other@example.invalid','role':'md_staff','confirmed':'on'}).status_code,302)
        self.assertEqual(TeamInvitation.objects.count(),1)
        self.assertContains(Client().get('/team/accept/',{'token':token}),'Invitation unavailable')
        self.assertEqual(self.office.post(f'/operations/team/{m.pk}/status/',{'action':'suspended'}).status_code,302)
        self.assertEqual(agent.get('/operations/workspace/').status_code,403)
        self.assertEqual(self.office.post(f'/operations/team/{m.pk}/status/',{'action':'active'}).status_code,302)
        self.assertTrue(OperationsAudit.objects.filter(event='team_suspended',target=str(m.pk)).exists())
    def test_facility_scope_and_decline(self):
        a,p=self.facility('hospital1@example.invalid'); b,other=self.facility('hospital2@example.invalid')
        token=self.invite(a,'nurse@example.invalid','nurse');n,m=self.claim(token)
        self.assertEqual(m.provider_id,p.pk)
        self.assertNotContains(b.get('/operations/team/'),'nurse@example.invalid')
        self.assertEqual(b.post(f'/operations/team/{m.pk}/status/',{'action':'suspended'}).status_code,404)
        self.assertContains(a.post('/operations/team/',{'name':'Test escalation','email':'evil@example.invalid','role':'md_staff','confirmed':'on'}),'Select a valid choice')
        self.assertEqual(n.get('/doctor/dashboard/').status_code,403)
        self.assertEqual(n.get('/office/').status_code,403)
        self.assertNotContains(a.get('/operations/communications/'),'hospital2@example.invalid')
        self.assertEqual(a.post('/operations/communications/',{'target':other.user_id}).status_code,403)
        p.status='revoked';p.save(update_fields=['status'])
        self.assertEqual(n.get('/operations/workspace/').status_code,403)
    def test_direct_call_account_bound(self):
        token=self.invite(self.office,'agent@example.invalid','field_agent');agent,m=self.claim(token)
        self.assertEqual(self.office.post('/operations/communications/',{'target':m.user_id}).status_code,302)
        meet=OperationsMeeting.objects.get()
        self.assertEqual(self.office.post(f'/operations/communications/{meet.uid}/action/',{'action':'join','consent':'yes'}).status_code,403)
        self.assertEqual(agent.post(f'/operations/communications/{meet.uid}/action/',{'action':'accept'}).status_code,302)
        for c in (self.office,agent):
            self.assertEqual(c.post(f'/operations/communications/{meet.uid}/action/',{'action':'join','consent':'yes'}).status_code,302)
            self.assertContains(c.get('/consultation/room/'),'PRIVATE OPERATIONS CALL')
        room=ConsultationRoom.objects.get(operations_meeting=meet)
        self.assertTrue(room.doctor_claimed and room.patient_claimed)
        outsider=Client();outsider.force_login(U.objects.create_user('outsider@example.invalid',password=PW))
        self.assertEqual(outsider.get('/consultation/events/').status_code,403)
        self.assertEqual(self.office.get('/consultation/events/').status_code,200)
        self.assertEqual(self.office.post(f'/operations/team/{m.pk}/status/',{'action':'suspended'}).status_code,302)
        self.assertEqual(agent.get('/consultation/events/').status_code,403)
        self.assertEqual(self.office.get('/consultation/events/').status_code,403)

    def test_three_party_conference_scope_and_epochs(self):
        agent,m=self.claim(self.invite(self.office,'agent1@example.invalid','field_agent'))
        staff,n=self.claim(self.invite(self.office,'staff2@example.invalid','md_staff'))
        from .models import OperationsConference,ConferenceParticipant,ConferenceSignal
        self.assertEqual(self.office.post('/operations/conferences/',{'guests':[m.user_id,n.user_id]}).status_code,302)
        conf=OperationsConference.objects.get();base=f'/operations/conferences/{conf.uid}/'
        self.assertEqual(agent.get(base+'room/').status_code,403)
        for c in (agent,staff):
            self.assertEqual(c.post(base+'decision/',{'action':'accept','consent':'yes'}).status_code,302)
        states=[]
        for c in (self.office,agent,staff):
            self.assertContains(c.get(base+'room/'),'PRIVATE GROUP OPERATIONS CALL')
            self.assertEqual(c.post(base+'start/',{}).status_code,403)
            response=c.post(base+'start/',{'consent':'yes'});self.assertEqual(response.status_code,200);states.append(response.json())
        a,b=states[0],states[1]
        import json
        self.assertEqual(len(self.office.get(base+'events/',HTTP_X_CONFERENCE_EPOCH=str(a['epoch'])).json()['peers']),2)
        self.assertEqual(self.office.post(base+'signal/',json.dumps({'to':b['id'],'epoch':b['epoch'],'kind':'offer','payload':{'type':'offer','sdp':'v=0\r\n'}}),content_type='application/json',HTTP_X_CONFERENCE_EPOCH=str(a['epoch'])).status_code,200)
        self.assertEqual(len(agent.get(base+'events/',HTTP_X_CONFERENCE_EPOCH=str(b['epoch'])).json()['signals']),1)
        self.assertEqual(staff.get(base+'events/',HTTP_X_CONFERENCE_EPOCH=str(states[2]['epoch'])).json()['signals'],[])
        # Rejoining invalidates old signals and replaces media generation.
        b2=agent.post(base+'start/',{'consent':'yes'}).json();self.assertGreater(b2['epoch'],b['epoch'])
        self.assertEqual(self.office.post(base+'signal/',json.dumps({'to':b['id'],'epoch':b['epoch'],'kind':'ice','payload':{'candidate':'old'}}),content_type='application/json',HTTP_X_CONFERENCE_EPOCH=str(a['epoch'])).status_code,409)
        self.assertEqual(self.office.post(base+'decision/',{'action':'end'}).status_code,302)
        self.assertEqual(agent.get(base+'events/').status_code,403)
        self.assertEqual(ConferenceSignal.objects.count(),0)

    def test_distinct_company_managing_director(self):
        self.assertRedirects(self.office.get('/super-admin/'),'/office/',fetch_redirect_response=False)
        self.assertContains(self.office.get('/office/'),'Founder · Super Admin Command Center')
        self.assertEqual(self.office.get('/management/').status_code,403)
        md,m=self.claim(self.invite(self.office,'md@example.invalid','apt_md'))
        self.assertRedirects(md.get('/operations/workspace/'),'/management/',fetch_redirect_response=False)
        self.assertContains(md.get('/management/'),'APT company employee')
        self.assertNotContains(md.get('/management/'),'Office access')
        self.assertEqual(md.get('/super-admin/').status_code,403)
        for url in ['/office/','/office/security/','/office/health-commercial/','/office/healthcare/','/office/professional-licences/']:
            self.assertEqual(md.get(url).status_code,403)
        self.assertEqual(md.post('/operations/team/',{'name':'Bad','email':'bad@example.invalid','role':'apt_md','confirmed':'on'}).status_code,302)
        self.assertEqual(TeamInvitation.objects.count(),1)
        agent,a=self.claim(self.invite(self.office,'agent@example.invalid','field_agent'))
        self.assertEqual(agent.get('/management/').status_code,403)
        self.assertContains(md.get('/operations/communications/'),f'<option value="{a.user_id}">')
        fac,p=self.facility('facility@example.invalid')
        self.assertEqual(fac.get('/management/').status_code,403)
        self.assertContains(fac.post('/operations/team/',{'name':'Test escalation','email':'evil@example.invalid','role':'apt_md','confirmed':'on'}),'Select a valid choice')
        self.assertEqual(self.office.post(f'/operations/team/{m.pk}/status/',{'action':'suspended'}).status_code,302)
        self.assertEqual(md.get('/management/').status_code,403)
