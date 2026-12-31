from django.db import models
from django.conf import settings
PLAN_SEGMENTS=[('hospital','Major hospital'),('medical_center','Mid-size hospital / medical centre'),('clinic','Clinic / primary care'),('doctor','Independent doctor'),('lab','Laboratory'),('pharmacy','Pharmacy'),('partner','Healthcare technology partner')]
ROLES=[('doctor','Private / independent doctor'),('hospital','Hospital / medical centre'),('clinic','Clinic / outpatient care'),('lab','Laboratory / diagnostics'),('pharmacy','Pharmacy'),('partner','Healthcare technology partner')]
class Application(models.Model):
    email=models.EmailField(unique=True,max_length=150)
    role=models.CharField(max_length=20,choices=ROLES)
    label=models.CharField(max_length=80)
    representative_name=models.CharField(max_length=100,blank=True,default='')
    designation=models.CharField(max_length=32,blank=True,default='')
    institution_kind=models.CharField(max_length=32,blank=True,default='')
    location=models.CharField(max_length=120,blank=True,default='')
    digest=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField()
    claimed=models.BooleanField(default=False)
class Provider(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    role=models.CharField(max_length=20,choices=ROLES)
    label=models.CharField(max_length=80)
    representative_name=models.CharField(max_length=100,blank=True,default='')
    designation=models.CharField(max_length=32,blank=True,default='')
    institution_kind=models.CharField(max_length=32,blank=True,default='')
    location=models.CharField(max_length=120,blank=True,default='')
    profile_verified=models.BooleanField(default=False)
    public_listing=models.BooleanField(default=False,db_default=False)
    trial_started=models.DateTimeField(null=True,blank=True,editable=False)
    status=models.CharField(max_length=16,choices=[('pending','Pending office review'),('approved','Onboarding accepted'),('revoked','Revoked')],default='pending')
    created=models.DateTimeField(auto_now_add=True)
class ReviewEvent(models.Model):
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT)
    reviewer=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True)
    action=models.CharField(max_length=16)
    timestamp=models.DateTimeField(auto_now_add=True)
class RateBucket(models.Model):
    key=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField(db_index=True)
    count=models.PositiveIntegerField(default=0)

class ConsultationRoom(models.Model):
    # Fictional rehearsal only. No patient/provider identity, diagnosis or recordings.
    room_id=models.UUIDField(unique=True,editable=False)
    owner=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    patient_code=models.CharField(max_length=64,unique=True)
    doctor_code=models.CharField(max_length=64,unique=True)
    patient_claimed=models.BooleanField(default=False)
    doctor_claimed=models.BooleanField(default=False)
    created=models.DateTimeField(auto_now_add=True)
    expires=models.DateTimeField(db_index=True)
    ended=models.BooleanField(default=False)
    appointment=models.OneToOneField('Appointment',null=True,blank=True,on_delete=models.CASCADE)
    operations_meeting=models.OneToOneField('OperationsMeeting',null=True,blank=True,on_delete=models.CASCADE)

class ConsultationSignal(models.Model):
    room=models.ForeignKey(ConsultationRoom,on_delete=models.CASCADE)
    sender=models.CharField(max_length=8,choices=[('patient','Patient'),('doctor','Doctor')])
    kind=models.CharField(max_length=8)
    payload=models.JSONField(default=dict)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        indexes=[models.Index(fields=['room','id'])]

class CareControl(models.Model):
    provider_intake=models.BooleanField(default=False)
    patient_intake=models.BooleanField(default=False)
    clinical_video=models.BooleanField(default=False)
    clinical_records=models.BooleanField(default=False)
    changed=models.DateTimeField(auto_now=True)

class PatientEnrollment(models.Model):
    preferred_provider=models.ForeignKey(Provider,null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    email=models.EmailField(unique=True,max_length=150)
    name=models.CharField(max_length=80)
    digest=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField(db_index=True)

class PatientProfile(models.Model):
    preferred_provider=models.ForeignKey(Provider,null=True,blank=True,on_delete=models.SET_NULL,related_name='+')
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    name=models.CharField(max_length=80)
    created=models.DateTimeField(auto_now_add=True)
    consent_version=models.CharField(max_length=30)

class ClinicalCredential(models.Model):
    provider=models.OneToOneField(Provider,on_delete=models.PROTECT)
    name=models.CharField(max_length=100)
    specialty=models.CharField(max_length=80)
    registration_ref=models.CharField(max_length=80)
    license_expires=models.DateField()
    status=models.CharField(max_length=12,choices=[('pending','Pending credentials review'),('verified','Verified by Office'),('revoked','Revoked')],default='pending')
    verified_by=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.PROTECT)
    verified_at=models.DateTimeField(null=True)
    updated=models.DateTimeField(auto_now=True)

class Appointment(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    patient=models.ForeignKey(PatientProfile,on_delete=models.PROTECT)
    doctor=models.ForeignKey(ClinicalCredential,on_delete=models.PROTECT)
    facility=models.ForeignKey(Provider,null=True,blank=True,on_delete=models.PROTECT,related_name='facility_appointments')
    mode=models.CharField(max_length=12,choices=[('video','Video consultation'),('in_person','In-person appointment')],default='video')
    visit_address=models.CharField(max_length=240,blank=True,default='')
    facility_consent_at=models.DateTimeField(null=True,blank=True)
    starts=models.DateTimeField(db_index=True)
    status=models.CharField(max_length=12,choices=[('requested','Requested'),('accepted','Accepted'),('declined','Declined'),('cancelled','Cancelled'),('completed','Completed')],default='requested')
    created=models.DateTimeField(auto_now_add=True)

class ProviderEvidence(models.Model):
    provider=models.ForeignKey(Provider,on_delete=models.CASCADE)
    kind=models.CharField(max_length=20)
    issuer=models.CharField(max_length=100)
    reference=models.CharField(max_length=100)
    expires=models.DateField(null=True,blank=True)
    encrypted=models.BinaryField(default=b'',editable=False)
    submitted=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['provider','kind'],name='provider_unique_evidence_kind')]

TEAM_ROLES=[('apt_md','APT Managing Director (company employee)'),('md_staff','MD Office staff'),('field_agent','APT official field agent'),('facility_admin','Facility administrator'),('reception','Reception'),('doctor_staff','Doctor (facility team)'),('nurse','Nursing'),('laboratory','Laboratory'),('pharmacy','Pharmacy'),('finance','Finance')]
class TeamMember(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    provider=models.ForeignKey(Provider,null=True,blank=True,on_delete=models.PROTECT,related_name='team_members')
    name=models.CharField(max_length=100)
    role=models.CharField(max_length=20,choices=TEAM_ROLES)
    location=models.CharField(max_length=100,blank=True)
    status=models.CharField(max_length=12,choices=[('active','Active'),('suspended','Suspended'),('archived','Archived')],default='active')
    created=models.DateTimeField(auto_now_add=True)

class TeamInvitation(models.Model):
    email=models.EmailField(unique=True,max_length=150)
    provider=models.ForeignKey(Provider,null=True,blank=True,on_delete=models.PROTECT)
    issued_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    name=models.CharField(max_length=100)
    role=models.CharField(max_length=20,choices=TEAM_ROLES)
    location=models.CharField(max_length=100,blank=True)
    digest=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField()
    state=models.CharField(max_length=12,choices=[('pending','Pending'),('claimed','Claimed'),('cancelled','Cancelled')],default='pending')
    created=models.DateTimeField(auto_now_add=True)

class OperationsAudit(models.Model):
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    provider=models.ForeignKey(Provider,null=True,on_delete=models.PROTECT)
    event=models.CharField(max_length=40)
    target=models.CharField(max_length=64)
    timestamp=models.DateTimeField(auto_now_add=True)

class OperationsMeeting(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    host=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='health_meetings_hosted')
    guest=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='health_meetings_invited')
    status=models.CharField(max_length=12,choices=[('pending','Invitation sent'),('accepted','Accepted'),('declined','Declined'),('ended','Ended')],default='pending')
    created=models.DateTimeField(auto_now_add=True)
    expires=models.DateTimeField(db_index=True)

class OperationsConference(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    owner=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    expires=models.DateTimeField(db_index=True)
    ended=models.BooleanField(default=False)
    created=models.DateTimeField(auto_now_add=True)

class ConferenceParticipant(models.Model):
    conference=models.ForeignKey(OperationsConference,on_delete=models.CASCADE)
    user=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    status=models.CharField(max_length=12,choices=[('invited','Invited'),('accepted','Accepted'),('declined','Declined'),('left','Left')],default='invited')
    epoch=models.PositiveIntegerField(default=0)
    ready=models.BooleanField(default=False)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['conference','user'],name='unique_operations_conference_member')]

class ConferenceSignal(models.Model):
    conference=models.ForeignKey(OperationsConference,on_delete=models.CASCADE)
    sender=models.ForeignKey(ConferenceParticipant,on_delete=models.CASCADE,related_name='conference_signals_sent')
    receiver=models.ForeignKey(ConferenceParticipant,on_delete=models.CASCADE,related_name='conference_signals_received')
    sender_epoch=models.PositiveIntegerField()
    receiver_epoch=models.PositiveIntegerField()
    kind=models.CharField(max_length=8)
    payload=models.JSONField(default=dict)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        indexes=[models.Index(fields=['receiver','id'])]

class ClinicalRecordConsent(models.Model):
    appointment=models.OneToOneField(Appointment,on_delete=models.PROTECT)
    granted=models.BooleanField(default=False)
    changed=models.DateTimeField(auto_now=True)

class EncounterNote(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    appointment=models.ForeignKey(Appointment,on_delete=models.PROTECT,related_name='clinical_notes')
    author=models.ForeignKey(ClinicalCredential,on_delete=models.PROTECT)
    author_label=models.CharField(max_length=100)
    corrects=models.ForeignKey('self',null=True,blank=True,on_delete=models.PROTECT,related_name='corrections')
    encrypted=models.BinaryField(editable=False)
    created=models.DateTimeField(auto_now_add=True)

class ServiceCredential(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT)
    role=models.CharField(max_length=12,choices=[('lab','Medical laboratory scientist'),('pharmacy','Registered pharmacist')])
    name=models.CharField(max_length=100)
    registration_ref=models.CharField(max_length=100)
    licence_expires=models.DateField()
    certificate=models.BinaryField(editable=False,default=b'')
    status=models.CharField(max_length=12,choices=[('pending','Awaiting independent review'),('verified','Verified'),('revoked','Revoked')],default='pending')
    submitted=models.DateTimeField(auto_now=True)
    verified_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,related_name='service_credentials_verified')
    verified_at=models.DateTimeField(null=True)

class ClinicalOrder(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    appointment=models.ForeignKey(Appointment,on_delete=models.PROTECT,related_name='clinical_orders')
    author=models.ForeignKey(ClinicalCredential,on_delete=models.PROTECT)
    author_label=models.CharField(max_length=100)
    specialist=models.ForeignKey(ServiceCredential,on_delete=models.PROTECT)
    specialist_label=models.CharField(max_length=150)
    kind=models.CharField(max_length=12,choices=[('lab','Laboratory request'),('pharmacy','Pharmacy referral')])
    encrypted=models.BinaryField(editable=False)
    status=models.CharField(max_length=12,choices=[('pending','Awaiting patient sharing consent'),('shared','Shared with assigned professional'),('accepted','Accepted by professional'),('completed','Completed by professional'),('declined','Declined'),('cancelled','Cancelled')],default='pending')
    consent_at=models.DateTimeField(null=True)
    created=models.DateTimeField(auto_now_add=True)

class ClinicalResponse(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    order=models.ForeignKey(ClinicalOrder,on_delete=models.PROTECT,related_name='responses')
    author=models.ForeignKey(ServiceCredential,on_delete=models.PROTECT)
    author_label=models.CharField(max_length=100)
    encrypted=models.BinaryField(editable=False)
    created=models.DateTimeField(auto_now_add=True)

class ClinicalAccessEvent(models.Model):
    appointment=models.ForeignKey(Appointment,on_delete=models.PROTECT)
    actor=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    order=models.ForeignKey(ClinicalOrder,null=True,on_delete=models.PROTECT)
    action=models.CharField(max_length=40)
    timestamp=models.DateTimeField(auto_now_add=True)

class FacilityClinicianLink(models.Model):
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT,related_name='clinician_links')
    doctor=models.ForeignKey(ClinicalCredential,on_delete=models.PROTECT,related_name='facility_links')
    visit_address=models.CharField(max_length=240)
    status=models.CharField(max_length=12,choices=[('invited','Invited'),('active','Active'),('declined','Declined'),('revoked','Revoked')],default='invited')
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['provider','doctor'],name='unique_facility_clinician_link')]

class HealthPlan(models.Model):
    role=models.CharField(max_length=20,choices=ROLES)
    segment=models.CharField(max_length=20,choices=PLAN_SEGMENTS)
    level=models.CharField(max_length=12,choices=[('starter','Starter'),('professional','Professional'),('enterprise','Enterprise')])
    name=models.CharField(max_length=80)
    staff_limit=models.PositiveIntegerField(default=0)
    clinician_limit=models.PositiveIntegerField(default=0)
    workload_guideline=models.PositiveIntegerField(default=0)
    price_kobo=models.PositiveBigIntegerField(null=True,blank=True)
    published=models.BooleanField(default=False)
    updated=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['segment','level'],name='health_unique_plan_segment_level')]

class HealthQuote(models.Model):
    uid=models.UUIDField(unique=True,editable=False)
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT)
    plan=models.ForeignKey(HealthPlan,on_delete=models.PROTECT)
    plan_label=models.CharField(max_length=80)
    staff_limit=models.PositiveIntegerField()
    clinician_limit=models.PositiveIntegerField()
    workload_guideline=models.PositiveIntegerField()
    months=models.PositiveSmallIntegerField(default=1)
    amount_kobo=models.PositiveBigIntegerField(null=True)
    status=models.CharField(max_length=12,choices=[('requested','Quote requested'),('quoted','Quote ready'),('accepted','Accepted by provider'),('paid','Payment verified'),('rejected','Declined'),('cancelled','Cancelled')],default='requested')
    payment_reference=models.CharField(max_length=120,unique=True,null=True,blank=True)
    paid_at=models.DateTimeField(null=True)
    verified_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True)
    created=models.DateTimeField(auto_now_add=True)

class HealthSubscription(models.Model):
    quote=models.OneToOneField(HealthQuote,on_delete=models.PROTECT)
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT)
    plan=models.ForeignKey(HealthPlan,on_delete=models.PROTECT)
    begins=models.DateTimeField()
    ends=models.DateTimeField(db_index=True)
    created=models.DateTimeField(auto_now_add=True)

# Internal organisation directory. Addresses and capacity are administrative
# records, not a public facility licence or patient/bed assignment.
class FacilityBranch(models.Model):
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT,related_name='branches')
    name=models.CharField(max_length=80)
    name_key=models.CharField(max_length=160,editable=False)
    address=models.CharField(max_length=180)
    active=models.BooleanField(default=True)
    created=models.DateTimeField(auto_now_add=True)
    updated=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['provider','name_key'],name='health_unique_branch_name')]
        ordering=['name','pk']
    def __str__(self): return self.name

DEPARTMENT_KINDS=[('administration','Administration'),('reception','Reception / registration'),('outpatient','Outpatient department'),('emergency','Emergency department'),('ward','Inpatient ward'),('theatre','Theatre'),('laboratory','Laboratory'),('pharmacy','Pharmacy'),('imaging','Imaging / radiology'),('maternity','Maternity'),('finance','Finance'),('support','Support services'),('other','Other department')]
class FacilityDepartment(models.Model):
    branch=models.ForeignKey(FacilityBranch,on_delete=models.PROTECT,related_name='departments')
    name=models.CharField(max_length=80)
    name_key=models.CharField(max_length=160,editable=False)
    kind=models.CharField(max_length=20,choices=DEPARTMENT_KINDS)
    installed_beds=models.PositiveIntegerField(default=0)
    active=models.BooleanField(default=True)
    created=models.DateTimeField(auto_now_add=True)
    updated=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['branch','name_key'],name='health_unique_department_name'),models.CheckConstraint(condition=models.Q(installed_beds__lte=10000)&(models.Q(kind='ward')|models.Q(installed_beds=0)),name='health_ward_capacity_only')]
        ordering=['name','pk']
    def __str__(self): return self.name

class DoctorAppointmentSlot(models.Model):
    doctor=models.ForeignKey(ClinicalCredential,on_delete=models.PROTECT,related_name='appointment_slots')
    starts=models.DateTimeField(db_index=True)
    active=models.BooleanField(default=True)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['doctor','starts'],name='health_unique_doctor_slot')]
        ordering=['starts','pk']
from .sponsorship_models import SponsoredPlacement

from .inpatient_models import WardStaffAssignment, InpatientPermission, FacilityVisit

from .finance_models import MedicalInvoice, MedicalInvoiceLine, MedicalReceipt, MedicalBillingConsent

# Referral metadata is exclusively for provider software customers. Never attach
# these records to PatientProfile, appointments, care, or clinical payments.
import uuid
from django.utils import timezone
class ProviderReferral(models.Model):
    application=models.OneToOneField(Application,on_delete=models.PROTECT)
    provider=models.OneToOneField(Provider,null=True,blank=True,on_delete=models.PROTECT)
    registration_id=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    source=models.CharField(max_length=16,choices=[('partner','Referral partner'),('social_media','Social media'),('direct','Direct'),('other','Other')])
    selection_proof=models.CharField(max_length=4096,blank=True,default='')
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[models.CheckConstraint(condition=models.Q(source__in=['partner','social_media','direct','other']),name='health_referral_source_valid')]

class ProviderReferralEvent(models.Model):
    referral=models.ForeignKey(ProviderReferral,on_delete=models.PROTECT)
    sequence=models.PositiveSmallIntegerField()
    action=models.CharField(max_length=16,choices=[('register','Register'),('approved','Approved'),('active','Active')])
    event_id=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    state=models.CharField(max_length=12,choices=[('pending','Pending'),('sent','Sent'),('review','Review required')],default='pending')
    attempts=models.PositiveIntegerField(default=0)
    available_at=models.DateTimeField(default=timezone.now,db_index=True)
    lease=models.UUIDField(null=True,blank=True)
    lease_until=models.DateTimeField(null=True,blank=True)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['referral','sequence'],name='health_referral_event_once'),
            models.CheckConstraint(condition=models.Q(sequence=0,action='register')|models.Q(sequence=1,action='approved')|models.Q(sequence=2,action='active'),name='health_referral_event_order'),
            models.CheckConstraint(condition=models.Q(state__in=['pending','sent','review']),name='health_referral_event_state'),
        ]
