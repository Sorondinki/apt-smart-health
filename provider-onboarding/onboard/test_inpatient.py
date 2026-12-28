import uuid
from datetime import timedelta
from django.test import Client,TestCase
from django.db import IntegrityError,transaction
from django.utils import timezone
from .test_facility_directory import account,mfa
from .test_verification import fixture_evidence
from .models import *

class InpatientTests(TestCase):
    def setUp(self):
        self.owner=account('inpatientowner')
        self.p=Provider.objects.create(user=self.owner,role='hospital',label='Fixture Hospital',status='approved');fixture_evidence(self.p)
        self.hc=mfa(self.owner)
        self.other=account('otherinpatientowner')
        self.op=Provider.objects.create(user=self.other,role='hospital',label='Other Fixture Hospital',status='approved');fixture_evidence(self.op)
        self.oc=mfa(self.other)
        self.branch=FacilityBranch.objects.create(provider=self.p,name='Main ward branch',name_key='main ward branch',address='Test')
        self.dep=FacilityDepartment.objects.create(branch=self.branch,name='Ward',name_key='ward',kind='ward',installed_beds=2)
        other_branch=FacilityBranch.objects.create(provider=self.op,name='Other branch',name_key='other branch',address='Test')
        self.other_dep=FacilityDepartment.objects.create(branch=other_branch,name='Other ward',name_key='other ward',kind='ward',installed_beds=5)
        self.r,self.rc=self.staff('fixture-reception','reception')
        self.n,self.nc=self.staff('fixture-nurse','nurse')
        self.n2,self.nc2=self.staff('other-nurse','nurse')
        self.finance,self.fc=self.staff('fixture-finance','finance')
        self.ds,self.dsc=self.staff('doctor-staff','doctor_staff')
        self.doctor,self.dc=self.credential('doctor-one')
        self.other_doctor,self.odc=self.credential('doctor-two')
        self.patient,self.pc=self.patient_account('fixture-patient-one')
        self.patient2,self.pc2=self.patient_account('fixture-patient-two')
        self.a=self.appointment(self.patient)
        self.b=self.appointment(self.patient2)
    def staff(self,name,role):
        user=account(name)
        return TeamMember.objects.create(user=user,provider=self.p,name=name,role=role),mfa(user)
    def credential(self,name):
        user=account(name)
        provider=Provider.objects.create(user=user,role='doctor',label='Fixture Doctor',status='approved');fixture_evidence(provider)
        doctor=ClinicalCredential.objects.create(provider=provider,name=name,specialty='Fixture specialty',registration_ref='FICT',license_expires=timezone.localdate()+timedelta(days=90),status='verified')
        FacilityClinicianLink.objects.create(provider=self.p,doctor=doctor,visit_address='Test',status='active')
        return doctor,mfa(user,'/doctor/mfa/')
    def patient_account(self,name):
        user=account(name)
        p=PatientProfile.objects.create(user=user,name=name,consent_version='fixture')
        return p,mfa(user,'/clinical/patient/mfa/')
    def appointment(self,patient):
        return Appointment.objects.create(uid=uuid.uuid4(),patient=patient,doctor=self.doctor,facility=self.p,mode='in_person',facility_consent_at=timezone.now(),visit_address='Test',starts=timezone.now(),status='accepted')
    def checkin(self,a):
        self.assertEqual(self.rc.post(f'/facility/reception/{a.uid}/check-in/').status_code,302)
        return FacilityVisit.objects.get(appointment=a)
    def permission(self,a,c):
        self.assertEqual(c.post(f'/patient/inpatient-consent/{a.uid}/',{'action':'grant','confirmed':'yes'}).status_code,302)
    def assign(self,n):
        self.assertEqual(self.hc.post('/facility/ward-management/',{'member':n.pk,'department':self.dep.pk}).status_code,302)
    def admit(self,v,bed=2,n=None):
        return self.dc.post(f'/doctor/inpatient/{v.pk}/admit/',{'department':self.dep.pk,'bed':bed,'nurse':(n or self.n).pk,'confirmed':'yes'})
    def test_admission_workflow_consent_and_capacity(self):
        self.assign(self.n)
        v=self.checkin(self.a); w=self.checkin(self.b)
        self.assertEqual(self.admit(v).status_code,403)
        self.permission(self.a,self.pc);self.permission(self.b,self.pc2)
        self.assertEqual(self.admit(v).status_code,302)
        self.assertContains(self.nc.get('/facility/nurse-station/'),self.patient.name)
        self.assertNotContains(self.nc2.get('/facility/nurse-station/'),self.patient.name)
        leader=self.hc.get('/facility/ward-management/')
        self.assertContains(leader,'1 recorded occupied')
        self.assertNotContains(leader,self.patient.name)
        self.assertContains(self.admit(w),'already has an active admission')
        # Partial unique index rejects duplicate bed even if a client bypasses form.
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                FacilityVisit.objects.filter(pk=w.pk).update(department=self.dep,bed=2,nurse=self.n,status='admitted',admitted=timezone.now())
        self.assertEqual(self.hc.post(f'/facility/directory/{self.branch.pk}/',{'action':'edit_department','department':self.dep.pk,'name':'Ward','kind':'ward','installed_beds':1}).status_code,403)
        self.assertEqual(self.hc.post(f'/facility/directory/{self.branch.pk}/state/',{'action':'archive','department':self.dep.pk}).status_code,403)
        self.assertEqual(self.hc.post(f'/facility/directory/{self.branch.pk}/state/',{'action':'archive'}).status_code,403)
        self.assertEqual(self.pc.post(f'/patient/inpatient-consent/{self.a.uid}/',{'action':'withdraw'}).status_code,302)
        self.assertNotContains(self.nc.get('/facility/nurse-station/'),self.patient.name)
        self.assertEqual(self.nc.post(f'/doctor/inpatient/{v.pk}/discharge/',{'confirmed':'yes'}).status_code,403)
        self.assertEqual(self.odc.post(f'/doctor/inpatient/{v.pk}/discharge/',{'confirmed':'yes'}).status_code,404)
        self.assertEqual(self.dc.post(f'/doctor/inpatient/{v.pk}/discharge/',{'confirmed':'yes'}).status_code,302)
        self.assertEqual(self.admit(w).status_code,302)
        self.assertTrue(OperationsAudit.objects.filter(event='inpatient_discharged',provider=self.p,actor=self.doctor.provider.user).exists())
    def test_cross_scope_and_revoked_credentials(self):
        self.assertEqual(self.oc.post(f'/facility/reception/{self.a.uid}/check-in/').status_code,404)
        self.assertEqual(self.fc.get('/facility/reception/').status_code,403)
        self.assertEqual(self.fc.get('/facility/nurse-station/').status_code,403)
        self.assertEqual(self.dsc.get('/doctor/inpatient/').status_code,403)
        self.assertEqual(self.rc.get('/facility/ward-management/').status_code,403)
        self.assertEqual(self.hc.post('/facility/ward-management/',{'member':self.n.pk,'department':self.other_dep.pk}).status_code,200)
        self.assertFalse(WardStaffAssignment.objects.exists())
        self.assertEqual(self.pc2.get(f'/patient/inpatient-consent/{self.a.uid}/').status_code,404)
        self.p.status='revoked';self.p.save(update_fields=['status'])
        self.assertEqual(self.hc.get('/facility/ward-management/').status_code,403)
        self.assertEqual(self.rc.get('/facility/reception/').status_code,403)
        self.assertEqual(self.nc.get('/facility/nurse-station/').status_code,403)
        self.assertEqual(self.dc.get('/doctor/inpatient/').status_code,200)
    def test_permission_expiration_and_reassignment(self):
        self.assign(self.n);self.assign(self.n2)
        v=self.checkin(self.a);self.permission(self.a,self.pc)
        InpatientPermission.objects.filter(appointment=self.a).update(expires=timezone.now()-timedelta(seconds=1))
        self.assertEqual(self.admit(v).status_code,403)
        self.permission(self.a,self.pc);self.assertEqual(self.admit(v).status_code,302)
        InpatientPermission.objects.filter(appointment=self.a).update(expires=timezone.now()-timedelta(seconds=1))
        self.assertContains(self.nc.get('/facility/nurse-station/'),self.patient.name)
        assignment=WardStaffAssignment.objects.get(member=self.n,department=self.dep)
        self.assertEqual(self.hc.post(f'/facility/ward-management/assignment/{assignment.pk}/remove/').status_code,302)
        self.assertNotContains(self.nc.get('/facility/nurse-station/'),self.patient.name)
        self.assertEqual(self.dc.post(f'/doctor/inpatient/{v.pk}/reassign/',{'nurse':self.n2.pk,'confirmed':'yes'}).status_code,302)
        self.assertContains(self.nc2.get('/facility/nurse-station/'),self.patient.name)
        # Same patient cannot occupy a second bed on another appointment.
        a2=self.appointment(self.patient);v2=self.checkin(a2);self.permission(a2,self.pc)
        self.assertContains(self.admit(v2,bed=1,n=self.n2),'already has an active admission')
    def test_continuity_exception_requires_documented_offline_clinician_decision(self):
        self.assign(self.n);v=self.checkin(self.a);self.permission(self.a,self.pc)
        self.assertEqual(self.admit(v).status_code,302)
        path=f'/facility/ward-management/reconciliation/{v.pk}/'
        self.assertEqual(self.hc.post(path,{'reason':'documented_transfer','confirmed':'yes'}).status_code,403)
        FacilityClinicianLink.objects.filter(provider=self.p,doctor=self.doctor).update(status='revoked')
        page=self.hc.get('/facility/ward-management/reconciliation/')
        self.assertContains(page,'Bed 2');self.assertNotContains(page,self.patient.name)
        self.assertEqual(self.hc.post(path,{'reason':'documented_transfer'}).status_code,403)
        self.assertEqual(self.oc.post(path,{'reason':'documented_transfer','confirmed':'yes'}).status_code,404)
        self.assertEqual(self.hc.post(path,{'reason':'documented_transfer','confirmed':'yes'}).status_code,302)
        v.refresh_from_db();self.assertEqual(v.status,'released')
        self.assertTrue(OperationsAudit.objects.filter(event='bed_release_documented_transfer',actor=self.owner,provider=self.p,target=str(v.pk)).exists())
        self.assertNotContains(self.nc.get('/facility/nurse-station/'),self.patient.name)
