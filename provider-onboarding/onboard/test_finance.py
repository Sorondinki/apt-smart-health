"""Fictional medical billing end-to-end tests, no actual payments."""
from datetime import timedelta
import uuid
from django.contrib.auth import get_user_model
from django.test import Client,TestCase,override_settings
from django.utils import timezone
from django_otp import DEVICE_ID_SESSION_KEY
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_otp.oath import TOTP
from .test_verification import fixture_evidence
from .models import Provider,TeamMember,PatientProfile,ClinicalCredential,ServiceCredential,Appointment,ClinicalOrder,OperationsAudit,MedicalInvoice,MedicalInvoiceLine,MedicalReceipt,MedicalBillingConsent
U=get_user_model()
PW='Fixture-Medical-Accounts-123!'
@override_settings(OFFICE_OWNER_EMAIL='founder@example.invalid')
class FinanceTests(TestCase):
    def user(self,name,staff=False):
        email=name+'@example.invalid'
        return U.objects.create_user(email,email=email,password=PW,is_staff=staff)
    def auth(self,user,mfa=True):
        client=Client();client.force_login(user)
        if mfa:
            device,_=TOTPDevice.objects.get_or_create(user=user,name='fixture',defaults={'confirmed':True})
            s=client.session;s[DEVICE_ID_SESSION_KEY]=device.persistent_id;s.save()
        return client
    def provider(self,name,role):
        u=self.user(name);p=Provider.objects.create(user=u,role=role,label='Fixture '+name,status='approved')
        fixture_evidence(p);return p,self.auth(u)
    def patient(self,name):
        u=self.user(name);p=PatientProfile.objects.create(user=u,name='Fixture '+name,consent_version='test');return p,self.auth(u)
    def staff(self,name,p,role):
        u=self.user(name)
        TeamMember.objects.create(user=u,provider=p,name='Fixture '+name,role=role,status='active')
        return self.auth(u)
    def appointment(self,patient=None,facility=None,consent=True,status='accepted'):
        return Appointment.objects.create(uid=uuid.uuid4(),patient=patient or self.p,doctor=self.doctor,facility=facility,mode='in_person' if facility else 'video',facility_consent_at=timezone.now() if facility and consent else None,starts=timezone.now(),status=status)
    def setUp(self):
        self.fac,self.fm=self.provider('hospital','hospital')
        self.other_fac,self.other=self.provider('clinic','clinic')
        self.fin=self.staff('finance',self.fac,'finance')
        self.nurse=self.staff('nurse',self.fac,'nurse')
        self.reception=self.staff('reception',self.fac,'reception')
        self.md=self.staff('apt-md',None,'apt_md')
        doc,self.dc=self.provider('doctor','doctor')
        self.doctor=ClinicalCredential.objects.create(provider=doc,name='Fixture doctor',specialty='General',registration_ref='FIXTURE',license_expires=timezone.localdate()+timedelta(days=30),status='verified')
        self.p,self.pt=self.patient('patient')
        self.q,self.qt=self.patient('other_patient')
        self.a=self.appointment(facility=self.fac)
        self.founder=self.auth(self.user('founder',True))
    def grant(self,source,kind='appointment',client=None,action='grant'):
        c=client or self.pt
        return c.post(f'/patient/billing/consent/{kind}/{source.uid}/',{'action':action,'confirmed':'yes'})
    def create(self,source,client=None,kind='appointment',category='consultation'):
        c=client or self.fin
        return c.post(f'/facility/finance/create/{kind}/{source.uid}/',{'confirmed':'on','qty_'+category:'2','unit_'+category:'100.25','qty_administration':'1','unit_administration':'49.50'})
    def invoice_url(self,i):return f'/facility/finance/invoice/{i.uid}/'
    def receipt(self,i,amount,reference,client=None,method='transfer'):
        return (client or self.fin).post(self.invoice_url(i)+'receipt/',{'amount':amount,'reference':reference,'method':method,'confirmed':'on'})
    def test_facility_consent_role_isolation_and_exact_ledger(self):
        create=f'/facility/finance/create/appointment/{self.a.uid}/'
        self.assertEqual(self.fin.get(create).status_code,404)
        self.assertNotContains(self.fin.get('/facility/finance/'),'Fixture patient')
        for c in (self.nurse,self.reception,self.md,self.founder,self.pt):
            self.assertEqual(c.get('/facility/finance/').status_code,403)
        self.assertRedirects(self.auth(self.fac.user,mfa=False).get('/facility/finance/'),'/operations/mfa/',fetch_redirect_response=False)
        self.assertEqual(self.qt.post(f'/patient/billing/consent/appointment/{self.a.uid}/',{'action':'grant','confirmed':'yes'}).status_code,404)
        self.assertContains(self.pt.get('/patient/billing/'),'Grant billing permission')
        self.assertEqual(self.grant(self.a).status_code,302)
        self.assertContains(self.fin.get('/facility/finance/'),'Fixture patient')
        self.assertEqual(self.other.get(create).status_code,404)
        self.assertEqual(self.dc.get(create).status_code,404)
        self.assertEqual(self.create(self.a).status_code,302)
        i=MedicalInvoice.objects.get()
        self.assertEqual(i.total_kobo,25000)
        self.assertEqual(i.lines.count(),2)
        self.assertEqual(self.create(self.a).status_code,302)
        self.assertEqual(MedicalInvoice.objects.count(),1)
        url=self.invoice_url(i)
        self.assertContains(self.fm.get(url),'₦250.00')
        self.assertEqual(self.other.get(url).status_code,404)
        self.assertEqual(self.founder.get(url).status_code,403)
        self.assertEqual(self.other.post(url+'receipt/',{'amount':'1.00','reference':'x','confirmed':'on','method':'cash'}).status_code,404)
        self.assertContains(self.receipt(i,'250.01','overpay'),'Amount exceeds')
        self.assertFalse(MedicalReceipt.objects.exists())
        self.assertEqual(self.receipt(i,'100.25','TXN-ONE').status_code,302)
        self.assertEqual(self.receipt(i,'100.25','txn-one').status_code,302)
        self.assertEqual(MedicalReceipt.objects.count(),1)
        self.assertContains(self.receipt(i,'100.00','txn-one'),'already been used')
        self.assertContains(self.fin.get(url),'₦149.75')
        self.assertEqual(self.fin.post(url+'void/',{'confirmed':'on'}).status_code,403)
        self.assertEqual(self.receipt(i,'149.75','txn-two').status_code,302)
        self.assertContains(self.fin.get(url),'Paid in full')
        self.assertContains(self.fin.get('/facility/finance/'),'₦0.00')
        self.assertContains(self.fin.get('/facility/finance/'),'Actual receipts · last 30 days')
        self.assertContains(self.fin.get(url+'?print=1'),'Print invoice &amp; receipts')
        self.assertNotContains(self.fin.get(url+'?print=1'),'Record received payment')
        self.assertNotContains(self.fin.get(url+'?print=1'),'txn-one')
        self.assertEqual(self.other.get(url+'?print=1').status_code,404)
        pturl=f'/patient/billing/{i.uid}/'
        self.assertContains(self.pt.get(pturl),'Paid in full')
        self.assertContains(self.pt.get(pturl+'?print=1'),'₦250.00')
        self.assertEqual(self.qt.get(pturl+'?print=1').status_code,404)
        self.assertNotContains(self.pt.get(pturl),'txn-one')
        self.assertEqual(self.qt.get(pturl).status_code,404)
        self.assertEqual(self.founder.get(pturl).status_code,403)
        self.assertEqual(self.grant(self.a,action='withdraw').status_code,302)
        self.assertContains(self.pt.get(pturl),'Paid in full')
        self.assertTrue(OperationsAudit.objects.filter(provider=self.fac,event='medical_invoice_receipt').exists())
    def test_void_withdrawal_reissue_and_tenant_reference(self):
        self.grant(self.a)
        self.create(self.a)
        i=MedicalInvoice.objects.get()
        self.assertEqual(self.fin.post(self.invoice_url(i)+'void/',{'confirmed':'on'}).status_code,302)
        i.refresh_from_db();self.assertEqual(i.status,'void');self.assertTrue(i.void_at)
        self.assertEqual(self.grant(self.a,action='withdraw').status_code,302)
        self.assertEqual(self.create(self.a).status_code,404)
        self.assertEqual(self.grant(self.a).status_code,302)
        self.create(self.a)
        current=MedicalInvoice.objects.get(status='issued')
        self.receipt(current,'1.00','cash-r1')
        second=self.appointment(facility=self.fac)
        self.grant(second);self.create(second)
        second_invoice=MedicalInvoice.objects.get(appointment=second)
        self.assertContains(self.receipt(second_invoice,'1.00','CASH-R1'),'already been used')
        other=self.appointment(facility=self.other_fac)
        self.grant(other);self.create(other,client=self.other)
        other_invoice=MedicalInvoice.objects.get(appointment=other)
        self.assertEqual(self.receipt(other_invoice,'1.00','cash-r1',client=self.other).status_code,302)
        self.assertEqual(MedicalReceipt.objects.count(),2)
        denied=self.appointment(facility=self.fac,consent=False)
        self.assertEqual(self.grant(denied).status_code,403)
        cancelled=self.appointment(facility=self.fac,status='cancelled')
        self.assertEqual(self.grant(cancelled).status_code,403)
    def test_independent_clinician_own_source_only(self):
        a=self.appointment()
        self.assertEqual(self.create(a,client=self.dc).status_code,404)
        self.assertEqual(self.grant(a).status_code,302)
        self.assertEqual(self.create(a,client=self.fin).status_code,404)
        self.assertEqual(self.create(a,client=self.dc).status_code,302)
        i=MedicalInvoice.objects.get(appointment=a)
        self.assertEqual(i.provider_id,self.doctor.provider_id)
        self.assertEqual(self.receipt(i,'25.00','doc-1',client=self.dc).status_code,302)
        self.assertContains(self.pt.get(f'/patient/billing/{i.uid}/'),'₦225.00')
    def test_lab_and_pharmacy_require_order_scope_and_consent(self):
        for role,cat in (('lab','laboratory'),('pharmacy','pharmacy')):
            p,c=self.provider(role,role)
            specialist=ServiceCredential.objects.create(user=p.user,provider=p,role=role,name='Fixture specialist',registration_ref='FIXTURE',licence_expires=timezone.localdate()+timedelta(days=30),status='verified')
            order=ClinicalOrder.objects.create(uid=uuid.uuid4(),appointment=self.a,author=self.doctor,author_label='Fixture doctor',specialist=specialist,specialist_label='Fixture specialist',kind=role,encrypted=b'private clinical details',status='accepted',consent_at=timezone.now())
            self.assertEqual(self.create(order,client=c,kind='order',category=cat).status_code,404)
            self.assertEqual(self.grant(order,kind='order').status_code,302)
            self.assertEqual(self.create(order,client=self.fin,kind='order',category=cat).status_code,404)
            self.assertEqual(self.create(order,client=c,kind='order',category=cat).status_code,302)
            i=MedicalInvoice.objects.get(order=order)
            self.assertEqual(i.provider_id,p.pk)
            self.assertNotContains(c.get(self.invoice_url(i)),'private clinical details')
            self.assertNotContains(self.pt.get(f'/patient/billing/{i.uid}/'),'private clinical details')
            self.assertEqual(self.receipt(i,'10.00','order-1',client=c).status_code,302)

    def test_facility_internal_services_and_active_consent(self):
        self.grant(self.a)
        url=f'/facility/finance/create/appointment/{self.a.uid}/'
        page=self.fin.get(url)
        for label in ('Inpatient ward / accommodation','Facility-provided laboratory services','Facility-provided pharmacy services'):
            self.assertContains(page,label)
        fields={'confirmed':'on'}
        for cat in ('appointment','consultation','ward','facility_lab','facility_pharmacy','administration'):
            fields['qty_'+cat]='1'
            fields['unit_'+cat]='10.00'
        self.assertEqual(self.fin.post(url,fields).status_code,302)
        i=MedicalInvoice.objects.get(appointment=self.a)
        self.assertEqual(i.total_kobo,6000)
        self.assertEqual(i.lines.count(),6)
        solo=self.appointment()
        self.grant(solo)
        url=f'/facility/finance/create/appointment/{solo.uid}/'
        self.assertNotContains(self.dc.get(url),'Inpatient ward / accommodation')
        self.assertContains(self.dc.post(url,{'confirmed':'on','qty_ward':'1','unit_ward':'100.00','qty_consultation':'1','unit_consultation':'50.00'}),'outside this billing scope')
        self.assertFalse(MedicalInvoice.objects.filter(appointment=solo).exists())
        rev=self.appointment(facility=self.other_fac)
        Provider.objects.filter(pk=self.other_fac.pk).update(status='revoked')
        self.assertEqual(self.grant(rev).status_code,403)
        new_source=self.appointment()
        self.p.user.is_active=False;self.p.user.save(update_fields=['is_active'])
        self.grant(new_source)
        self.assertFalse(MedicalBillingConsent.objects.filter(patient=self.p,appointment=new_source).exists())
