"""Consent-bound reception, admission/discharge and ward logistics.
A nurse's facility role permits logistics only, never clinical practice.
"""
from datetime import timedelta
from django import forms
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError,transaction
from django.db.models import Count,Q
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .models import Appointment,FacilityDepartment,TeamMember,FacilityVisit,WardStaffAssignment,InpatientPermission,OperationsAudit,FacilityClinicianLink
from .operations import facility_for,member_for,ctx
from .facility import current_facility,reception_facility,appointment_available,active_link
from .care import doctor_for,doctor_valid,patient_for
from .views import rate

def denied():
    return HttpResponseForbidden('Verified role and Authenticator required for this private workflow.')

def audit(request,provider,event,target):
    OperationsAudit.objects.create(actor=request.user,provider=provider,event=event,target=str(target))

def wards(p):
    return FacilityDepartment.objects.filter(branch__provider=p,branch__active=True,active=True,kind='ward',installed_beds__gt=0).select_related('branch')

def leader(request):
    if not request.user.is_verified():return None
    p=current_facility(request.user)
    if p:return p
    m=member_for(request.user)
    return m.provider if m and m.provider_id and m.role=='facility_admin' and m.provider.role in ('hospital','clinic') else None

def reception_scope(request):
    return reception_facility(request.user) if request.user.is_verified() else None

def clinician(request):
    d=doctor_for(request)
    return d if request.user.is_verified() and doctor_valid(d) else None

def appointment_scope(a):
    return bool(a.mode=='in_person' and a.facility_id and a.facility_consent_at and a.patient.user.is_active and appointment_available(a))

def patient_permission(a):
    return InpatientPermission.objects.filter(appointment=a,granted=True).exclude(appointment__facility_visit__status__in=('discharged','released')).filter(Q(expires__gt=timezone.now())|Q(appointment__facility_visit__status='admitted')).exists()

def live_nurses(p,dep=None):
    qs=WardStaffAssignment.objects.filter(active=True,department__branch__provider=p,department__branch__active=True,department__active=True,member__provider=p,member__role='nurse',member__status='active',member__user__is_active=True).select_related('department','member')
    return qs.filter(department=dep) if dep else qs

class StaffAssignmentForm(forms.Form):
    department=forms.ModelChoiceField(queryset=FacilityDepartment.objects.none(),label='Ward')
    member=forms.ModelChoiceField(queryset=TeamMember.objects.none(),label='Nursing role')
    def __init__(self,p,*args,**kw):
        super().__init__(*args,**kw)
        self.fields['department'].queryset=wards(p)
        self.fields['member'].queryset=TeamMember.objects.filter(provider=p,role='nurse',status='active',user__is_active=True)
        self.fields['member'].label_from_instance=lambda m:m.name

class AdmissionForm(forms.Form):
    department=forms.ModelChoiceField(queryset=FacilityDepartment.objects.none(),label='Ward')
    bed=forms.IntegerField(min_value=1,max_value=10000,label='Physical bed number')
    nurse=forms.ModelChoiceField(queryset=TeamMember.objects.none(),label='Assigned nursing team member')
    confirmed=forms.BooleanField(label='I am the treating clinician and have confirmed admission and the correct physical bed with the facility.')
    def __init__(self,p,*args,**kw):
        super().__init__(*args,**kw)
        self.fields['department'].queryset=wards(p)
        self.fields['nurse'].queryset=TeamMember.objects.filter(pk__in=live_nurses(p).values('member_id'))
        self.fields['nurse'].label_from_instance=lambda m:m.name
    def clean(self):
        cleaned=super().clean();dep=cleaned.get('department');nurse=cleaned.get('nurse');bed=cleaned.get('bed')
        if dep and bed and bed>dep.installed_beds:self.add_error('bed','Choose a bed within the installed capacity.')
        if dep and nurse and not live_nurses(dep.branch.provider,dep).filter(member=nurse).exists():self.add_error('nurse','Choose an active nurse assigned to the selected ward.')
        return cleaned

@login_required
@require_http_methods(['GET','POST'])
def leadership(request):
    p=leader(request)
    if not p:return denied()
    form=StaffAssignmentForm(p,request.POST or None)
    if request.method=='POST':
        if not rate(request,'ward-staff-assign',request.user.email):return denied()
        if form.is_valid():
            with transaction.atomic():
                if leader(request)!=p:return denied()
                dep=get_object_or_404(wards(p).select_for_update(),pk=form.cleaned_data['department'].pk)
                member=get_object_or_404(TeamMember.objects.select_for_update(),pk=form.cleaned_data['member'].pk,role='nurse',status='active',provider=p,user__is_active=True)
                obj,created=WardStaffAssignment.objects.update_or_create(department=dep,member=member,defaults={'active':True})
                audit(request,p,'ward_staff_assigned',obj.pk)
            return redirect('inpatient_leadership')
    occupancy=wards(p).annotate(occupied=Count('facilityvisit',filter=Q(facilityvisit__status='admitted')))
    page=Paginator(occupancy.order_by('branch__name','name','pk'),30).get_page(request.GET.get('page'))
    for w in page:w.available=max(w.installed_beds-w.occupied,0)
    assignments=Paginator(live_nurses(p).order_by('department__name','member__name'),30).get_page(request.GET.get('assignpage'))
    return render(request,'inpatient_leadership.html',ctx(request,provider=p,form=form,entries=page,assignments=assignments))

@login_required
@require_POST
def remove_staff(request,pk):
    p=leader(request)
    if not p or not rate(request,'ward-staff-remove',request.user.email):return denied()
    with transaction.atomic():
        if leader(request)!=p:return denied()
        assignment=get_object_or_404(WardStaffAssignment.objects.select_for_update(),pk=pk,member__provider=p,department__branch__provider=p)
        if assignment.active:
            assignment.active=False;assignment.save(update_fields=['active','updated'])
            audit(request,p,'ward_staff_unassigned',assignment.pk)
    return redirect('inpatient_leadership')

@login_required
@require_GET
def reception(request):
    p=reception_scope(request)
    if not p:return denied()
    today=timezone.localdate()
    qs=Appointment.objects.filter(facility=p,mode='in_person',facility_consent_at__isnull=False,status='accepted',starts__date=today).select_related('doctor','patient','facility_visit').order_by('starts')
    entries=Paginator(qs,30).get_page(request.GET.get('page'))
    audit(request,p,'reception_checkin_viewed',p.pk)
    return render(request,'inpatient_reception.html',ctx(request,provider=p,entries=entries))

@login_required
@require_POST
def checkin(request,uid):
    p=reception_scope(request)
    if not p or not rate(request,'reception-checkin',request.user.email):return denied()
    with transaction.atomic():
        if reception_scope(request)!=p:return denied()
        a=get_object_or_404(Appointment.objects.select_for_update().select_related('patient__user','doctor__provider__user','facility__user'),uid=uid,facility=p,mode='in_person',facility_consent_at__isnull=False,status='accepted')
        if timezone.localdate(a.starts)!=timezone.localdate() or not appointment_scope(a):return denied()
        v,created=FacilityVisit.objects.get_or_create(appointment=a,defaults={'patient':a.patient})
        if created:audit(request,p,'reception_checked_in',v.pk)
    return redirect('inpatient_reception')

@login_required
@require_http_methods(['GET','POST'])
def consent(request,uid):
    patient=patient_for(request)
    if not patient:return denied()
    if not request.user.is_verified():return redirect('records_patient_mfa')
    a=get_object_or_404(Appointment.objects.select_related('facility__user','patient__user','doctor__provider__user'),uid=uid,patient=patient,mode='in_person',facility_consent_at__isnull=False)
    perm=InpatientPermission.objects.filter(appointment=a).first()
    visit=FacilityVisit.objects.filter(appointment=a).first()
    if request.method=='POST':
        if not rate(request,'inpatient-consent',request.user.email):return denied()
        action=request.POST.get('action')
        with transaction.atomic():
            a=get_object_or_404(Appointment.objects.select_for_update(),pk=a.pk,patient=patient)
            if action=='grant':
                v=FacilityVisit.objects.filter(appointment=a).first()
                if request.POST.get('confirmed')!='yes' or not appointment_scope(a) or (v and v.status in ('discharged','released')) or (a.status!='accepted' and not (v and v.status=='admitted')):return denied()
                # Before admission, consent must be recent. A new admission must occur before expiry.
                InpatientPermission.objects.update_or_create(appointment=a,defaults={'granted':True,'expires':timezone.now()+timedelta(hours=24)})
            elif action=='withdraw':
                InpatientPermission.objects.filter(appointment=a).update(granted=False)
            else:return denied()
            audit(request,a.facility,'inpatient_permission_'+action,a.uid)
        return redirect('inpatient_consent',uid=uid)
    return render(request,'inpatient_consent.html',ctx(request,appointment=a,permission=perm,visit=visit,granted=patient_permission(a)))

@login_required
@require_GET
def doctor_visits(request):
    d=clinician(request)
    if not d:return denied()
    qs=FacilityVisit.objects.filter(appointment__doctor=d,status__in=('checked_in','admitted')).select_related('appointment__facility','appointment__patient','department','nurse').order_by('-checked_in')
    entries=Paginator(qs,30).get_page(request.GET.get('page'))
    return render(request,'inpatient_doctor.html',ctx(request,entries=entries))

@login_required
@require_http_methods(['GET','POST'])
def admission(request,pk):
    d=clinician(request)
    if not d:return denied()
    v=get_object_or_404(FacilityVisit.objects.select_related('appointment__facility__user','appointment__patient__user','appointment__doctor__provider__user'),pk=pk,appointment__doctor=d,status='checked_in')
    a=v.appointment;p=a.facility
    if not appointment_scope(a) or a.status!='accepted' or not patient_permission(a):return denied()
    form=AdmissionForm(p,request.POST or None)
    if request.method=='POST':
        if not rate(request,'inpatient-admission',request.user.email):return denied()
        if form.is_valid():
            try:
                with transaction.atomic():
                    if clinician(request)!=d:return denied()
                    v=get_object_or_404(FacilityVisit.objects.select_for_update().select_related('appointment'),pk=pk,appointment__doctor=d,status='checked_in')
                    a=v.appointment
                    if not appointment_scope(a) or a.status!='accepted' or not patient_permission(a):return denied()
                    dep=get_object_or_404(wards(p).select_for_update(),pk=form.cleaned_data['department'].pk)
                    bed=form.cleaned_data['bed']; nurse=form.cleaned_data['nurse']
                    if bed>dep.installed_beds or not live_nurses(p,dep).filter(member=nurse).exists():return denied()
                    v.department=dep;v.bed=bed;v.nurse=nurse;v.status='admitted';v.admitted=timezone.now()
                    v.save(update_fields=['department','bed','nurse','status','admitted'])
                    audit(request,p,'inpatient_admitted',v.pk)
            except IntegrityError:form.add_error(None,'That bed or patient already has an active admission. Refresh availability.')
            else:return redirect('inpatient_doctor')
    return render(request,'inpatient_admission.html',ctx(request,provider=p,visit=v,form=form,entries=wards(p).annotate(occupied=Count('facilityvisit',filter=Q(facilityvisit__status='admitted')))))

@login_required
@require_POST
def discharge(request,pk):
    d=clinician(request)
    if not d or request.POST.get('confirmed')!='yes' or not rate(request,'inpatient-discharge',request.user.email):return denied()
    with transaction.atomic():
        if clinician(request)!=d:return denied()
        v=get_object_or_404(FacilityVisit.objects.select_for_update().select_related('appointment__facility__user'),pk=pk,appointment__doctor=d,status='admitted')
        a=v.appointment
        if not appointment_available(a):return denied()
        v.status='discharged';v.discharged=timezone.now();v.save(update_fields=['status','discharged'])
        audit(request,a.facility,'inpatient_discharged',v.pk)
    return redirect('inpatient_doctor')

@login_required
@require_GET
def nursing(request):
    m=member_for(request.user)
    if not m or not m.provider_id or m.role!='nurse' or not request.user.is_verified() or m.provider.role not in ('hospital','clinic'):return denied()
    p=m.provider
    active=live_nurses(p).filter(member=m).values('department_id')
    qs=FacilityVisit.objects.filter(nurse=m,department_id__in=active,appointment__facility=p,status='admitted',appointment__inpatient_permission__granted=True).select_related('appointment__doctor','appointment__patient','department__branch').order_by('department__name','bed')
    entries=Paginator(qs,30).get_page(request.GET.get('page'))
    audit(request,p,'nurse_station_viewed',m.pk)
    return render(request,'inpatient_nursing.html',ctx(request,provider=p,entries=entries))

class ReassignForm(forms.Form):
    nurse=forms.ModelChoiceField(queryset=TeamMember.objects.none(),label='Assigned nursing team member')
    confirmed=forms.BooleanField(label='I have confirmed the new assignment with my facility.')
    def __init__(self,p,dep,*args,**kw):
        super().__init__(*args,**kw)
        self.fields['nurse'].queryset=TeamMember.objects.filter(pk__in=live_nurses(p,dep).values('member_id'))
        self.fields['nurse'].label_from_instance=lambda m:m.name

@login_required
@require_http_methods(['GET','POST'])
def reassign(request,pk):
    d=clinician(request)
    if not d:return denied()
    v=get_object_or_404(FacilityVisit.objects.select_related('appointment__facility__user','appointment__doctor__provider__user','appointment__patient__user','department'),pk=pk,appointment__doctor=d,status='admitted')
    a=v.appointment;p=a.facility
    if not appointment_scope(a) or not patient_permission(a):return denied()
    form=ReassignForm(p,v.department,request.POST or None)
    if request.method=='POST':
        if not rate(request,'inpatient-nurse-reassign',request.user.email):return denied()
        if form.is_valid():
            with transaction.atomic():
                if clinician(request)!=d:return denied()
                v=get_object_or_404(FacilityVisit.objects.select_for_update().select_related('appointment','department'),pk=pk,appointment__doctor=d,status='admitted')
                nurse=form.cleaned_data['nurse']
                if not appointment_scope(v.appointment) or not patient_permission(v.appointment) or not live_nurses(p,v.department).filter(member=nurse).exists():return denied()
                v.nurse=nurse;v.save(update_fields=['nurse'])
                audit(request,p,'inpatient_nurse_reassigned',v.pk)
            return redirect('inpatient_doctor')
    return render(request,'inpatient_admission.html',ctx(request,provider=p,visit=v,form=form,reassign=True))

# Continuity fallback when a treating clinician can no longer authenticate to
# this facility. This is only administrative reconciliation of a documented
# real-world decision by an authorised clinician; not diagnosis or discharge.
RECONCILIATION_REASONS=[('documented_discharge','Clinician-authorised discharge already documented offline'),('documented_transfer','Clinician-authorised transfer already documented offline')]
class ReconcileForm(forms.Form):
    reason=forms.ChoiceField(choices=RECONCILIATION_REASONS,label='Offline clinician decision')
    confirmed=forms.BooleanField(label='I independently checked the applicable signed clinician decision and that the patient has physically left this bed. I am recording the resulting administrative bed release, not authorising discharge or transfer.')

def may_reconcile(v):
    return v.status=='admitted' and not appointment_available(v.appointment)

@login_required
@require_GET
def reconciliation(request):
    p=leader(request)
    if not p:return denied()
    # No patient names, identities, diagnosis or note fields in this screen.
    qs=FacilityVisit.objects.filter(status='admitted',department__branch__provider=p,appointment__facility=p).select_related('department__branch','appointment__doctor__provider__user','appointment__facility__user').order_by('department__name','bed','pk')
    entries=Paginator(qs,30).get_page(request.GET.get('page'))
    visible=[v for v in entries if may_reconcile(v)]
    return render(request,'inpatient_reconciliation.html',ctx(request,provider=p,entries=entries,visible=visible,form=ReconcileForm()))

@login_required
@require_POST
def release_bed(request,pk):
    p=leader(request)
    if not p or not rate(request,'inpatient-bed-reconcile',request.user.email):return denied()
    form=ReconcileForm(request.POST)
    if not form.is_valid():return denied()
    with transaction.atomic():
        if leader(request)!=p:return denied()
        v=get_object_or_404(FacilityVisit.objects.select_for_update().select_related('appointment__doctor__provider__user','appointment__facility__user'),pk=pk,status='admitted',department__branch__provider=p,appointment__facility=p)
        if not may_reconcile(v):return denied()
        v.status='released';v.discharged=timezone.now();v.save(update_fields=['status','discharged'])
        audit(request,p,'bed_release_'+form.cleaned_data['reason'],v.pk)
    return redirect('inpatient_reconciliation')
