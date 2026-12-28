from unittest.mock import patch
from urllib.parse import urlparse,parse_qs
from datetime import timedelta
from django.test import TestCase,Client
from django.utils import timezone
from .models import Provider,PatientProfile,PatientEnrollment,CareControl,ClinicalCredential
from .provider_directory import portal_path
from .test_facility_directory import account,mfa
from .test_verification import fixture_evidence,PW
class ProviderPortalTests(TestCase):
    def setUp(self):
        self.p=Provider.objects.create(user=account('port-hospital'),role='hospital',label='Fixture Hospital',status='approved')
        fixture_evidence(self.p)
        self.other=Provider.objects.create(user=account('port-clinic'),role='clinic',label='Fixture Hidden Clinic',status='approved')
        fixture_evidence(self.other)
        self.c=mfa(self.p.user)
        CareControl.objects.update_or_create(pk=1,defaults={'patient_intake':True})
    def publish(self):
        self.assertEqual(self.c.post('/provider/public-portal/',{'public_listing':'on'}).status_code,302)
        self.p.refresh_from_db();self.assertTrue(self.p.public_listing)
    def test_publication_and_scope(self):
        url=portal_path(self.p)
        self.assertEqual(Client().get(url).status_code,404)
        no_mfa=Client();no_mfa.force_login(self.p.user)
        self.assertEqual(no_mfa.post('/provider/public-portal/',{'public_listing':'on'}).status_code,302)
        self.p.refresh_from_db();self.assertFalse(self.p.public_listing)
        self.publish()
        self.assertContains(Client().get(url),self.p.label)
        self.assertNotContains(Client().get(url),self.p.user.email)
        self.assertNotContains(Client().get(url),'Fictional representative')
        self.assertContains(Client().get('/providers/'),self.p.label)
        self.assertNotContains(Client().get('/providers/'),self.other.label)
        self.assertRedirects(Client().get(f'/providers/id/{self.p.pk}/'),url)
        self.assertEqual(Client().get(url.replace('fixture-hospital','impersonator')).status_code,404)
        self.p.status='revoked';self.p.save(update_fields=['status'])
        self.assertEqual(Client().get(url).status_code,404)
        self.assertNotContains(Client().get('/providers/'),self.p.label)
    def test_patient_preference_verified_and_private(self):
        self.publish()
        c=Client()
        self.assertContains(c.get(f'/patient/register/?provider={self.p.pk}'),self.p.label)
        self.assertNotContains(c.get('/patient/register/'),self.other.label)
        data={'email':'port-patient@example.invalid','name':'Fixture Patient','adult':'on','consent':'on','preferred_provider':self.other.pk}
        self.assertContains(c.post('/patient/register/',data),'Select a valid choice')
        self.assertFalse(PatientEnrollment.objects.filter(email=data['email']).exists())
        data['preferred_provider']=self.p.pk
        with patch('onboard.care.send_secure_link') as send:
            self.assertContains(c.post('/patient/register/',data),'Check your email')
            token=parse_qs(urlparse(send.call_args.args[2]).query)['token'][0]
        self.assertEqual(PatientEnrollment.objects.get(email=data['email']).preferred_provider,self.p)
        self.assertEqual(c.post('/patient/verify/',{'token':token,'new_password1':PW,'new_password2':PW}).status_code,302)
        self.assertEqual(PatientProfile.objects.get(user__email=data['email']).preferred_provider,self.p)
        self.assertContains(c.get('/patient/dashboard/'),self.p.label)
        self.assertNotContains(self.c.get('/facility/appointments/'),'Fixture Patient')
        self.assertEqual(c.post('/patient/preferred-provider/',{'provider':''}).status_code,302)
        self.assertIsNone(PatientProfile.objects.get(user__email=data['email']).preferred_provider)
