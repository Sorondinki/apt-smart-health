from datetime import timedelta
from django.test import Client,TestCase,override_settings
from django.utils import timezone
from .test_facility_directory import account,mfa
from .models import Provider,ClinicalCredential,PatientProfile,Appointment,DoctorAppointmentSlot,CareControl
from .test_verification import fixture_evidence
@override_settings(HEALTH_TURN_SECRET='fixture-schedule-turn-secret-123456')
class ScheduleTests(TestCase):
    def doctor(self,name):
        u=account(name);p=Provider.objects.create(user=u,role='doctor',label='Fixture practice',status='approved');fixture_evidence(p)
        d=ClinicalCredential.objects.create(provider=p,name=name,specialty='Fixture',registration_ref='FIXTURE',license_expires=timezone.localdate()+timedelta(days=120),status='verified')
        return d,mfa(u,'/doctor/mfa/')
    def patient(self,name):
        u=account(name);PatientProfile.objects.create(user=u,name=name,consent_version='fixture')
        c=Client();c.force_login(u);return c
    def setUp(self):
        self.d,self.dc=self.doctor('doctor-one');self.d2,self.dc2=self.doctor('doctor-two')
        CareControl.objects.update_or_create(pk=1,defaults={'clinical_video':True})
        self.p=self.patient('patient-one');self.p2=self.patient('patient-two')
        self.starts=(timezone.localtime()+timedelta(days=1)).replace(hour=10,minute=0,second=0,microsecond=0)
        self.timestr=self.starts.strftime('%Y-%m-%dT%H:%M')
        self.url=f'/appointment/request/{self.d.pk}/'
    def publish(self,c,n=2):
        self.assertEqual(c.post('/doctor/schedule/',{'start':self.timestr,'count':n}).status_code,302)
    def test_publish_book_decline_and_rebook(self):
        self.assertContains(self.dc.get('/doctor/dashboard/'),'Appointment availability')
        self.assertContains(self.p.post(self.url,{'starts':self.timestr}),'not published')
        self.publish(self.dc)
        self.assertEqual(DoctorAppointmentSlot.objects.filter(doctor=self.d).count(),2)
        self.assertContains(self.p.get(self.url),self.timestr)
        self.assertEqual(self.p.post(self.url,{'starts':self.timestr}).status_code,302)
        a=Appointment.objects.get(doctor=self.d);self.assertEqual(a.status,'requested')
        self.assertNotContains(self.p2.get(self.url),self.timestr)
        self.assertContains(self.p2.post(self.url,{'starts':self.timestr}),'not published')
        self.publish(self.dc2)
        self.assertContains(self.p.post(f'/appointment/request/{self.d2.pk}/',{'starts':self.timestr}),'already have an appointment')
        slot=DoctorAppointmentSlot.objects.get(doctor=self.d,starts=self.starts)
        self.assertEqual(self.dc.post(f'/doctor/schedule/{slot.pk}/close/').status_code,403)
        self.assertEqual(self.dc.post(f'/appointment/{a.uid}/decision/',{'action':'decline'}).status_code,302)
        self.assertEqual(self.p2.post(self.url,{'starts':self.timestr}).status_code,302)
        b=Appointment.objects.get(doctor=self.d,status='requested')
        self.assertEqual(self.dc.post(f'/appointment/{b.uid}/decision/',{'action':'accept'}).status_code,302)
        self.assertEqual(self.dc.post(f'/appointment/{b.uid}/decision/',{'action':'cancel'}).status_code,302)
        self.assertContains(self.p.get(self.url),self.timestr)
    def test_closed_slot_scope_and_mfa(self):
        self.publish(self.dc)
        slot=DoctorAppointmentSlot.objects.get(doctor=self.d,starts=self.starts)
        self.assertEqual(self.dc2.post(f'/doctor/schedule/{slot.pk}/close/').status_code,404)
        self.assertEqual(self.p.post(f'/doctor/schedule/{slot.pk}/close/').status_code,403)
        c=Client();c.force_login(self.d.provider.user);self.assertEqual(c.get('/doctor/schedule/').status_code,403)
        self.assertEqual(self.dc.post(f'/doctor/schedule/{slot.pk}/close/').status_code,302)
        self.assertNotContains(self.p.get(self.url),self.timestr)
        self.publish(self.dc)
        self.assertContains(self.p.get(self.url),self.timestr)
        self.d.status='revoked';self.d.save(update_fields=['status'])
        self.assertEqual(self.dc.get('/doctor/schedule/').status_code,403)
        self.assertEqual(self.p.get(self.url).status_code,403)
