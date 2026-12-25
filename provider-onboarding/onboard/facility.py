"""Verified facility affiliation and consented reception schedule, not EHR access."""
from django import forms
from django.db import transaction
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_http_methods,require_GET,require_POST
from .models import FacilityClinicianLink,Appointment,ClinicalCredential,OperationsAudit
from .operations import facility_for,member_for,ctx
from .care import doctor_valid,doctor_ready,doctor_for
from .verification import valid
from .views import rate

def current_facility(user):
    p=facility_for(user)
    return p if p and p.role in ('hospital','clinic') else None
def reception_facility(user):
    p=current_facility(user)
    if p:return p
    m=member_for(user)
    return m.provider if m and m.provider_id and m.provider.role in ('hospital','clinic') and m.role in ('facility_admin','reception') else None
def active_link(link):
    return bool(link and link.status=='active' and link.provider.role in ('hospital','clinic') and link.provider.user.is_active and valid(link.provider) and doctor_ready(link.doctor))
def active_links(doctor):
    return [l for l in FacilityClinicianLink.objects.filter(doctor=doctor,status='active').select_related('provider__user','doctor__provider__user') if active_link(l)]
def appointment_available(a):
    if a.mode=='video':
        from .care import clinical_open
        return clinical_open()
    if a.mode=='in_person' and a.facility_id and a.facility_consent_at:
        link=FacilityClinicianLink.objects.filter(provider_id=a.facility_id,doctor=a.doctor,status='active',visit_address=a.visit_address).select_related('provider__user','doctor__provider__user').first()
        return active_link(link)
    return False
class InviteClinician(forms.Form):
    email=forms.EmailField(label='Verified clinician account email',max_length=150)
    visit_address=forms.CharField(label='Exact address for in-person appointments',max_length=240)
    confirmed=forms.BooleanField(label='I have authority to invite this practising clinician to this facility.')
    def clean_email(self):return self.cleaned_data['email'].strip().lower()
@login_required
@require_http_methods(['GET','POST'])
def roster(request):
    p=current_facility(request.user)
    if not p:return HttpResponseForbidden('Verified hospital or clinic administrator required')
    if not request.user.is_verified():return redirect('operations_mfa')
    f=InviteClinician(request.POST or None);notice=None
    if request.method=='POST' and f.is_valid():
        if not rate(request,'facility-clinician-invite',request.user.email):return HttpResponseForbidden('Try later')
        c=ClinicalCredential.objects.filter(provider__user__email__iexact=f.cleaned_data['email']).select_related('provider__user').first()
        if not c or not doctor_ready(c):f.add_error('email','The clinician must first have an independently verified, MFA-protected professional account.')
        else:
            with transaction.atomic():
                if not current_facility(request.user) or not doctor_ready(c):return HttpResponseForbidden('Verification required')
                link=FacilityClinicianLink.objects.select_for_update().filter(provider=p,doctor=c).first()
                if link and link.status in ('active','invited'):f.add_error('email','An active or pending affiliation already exists. Revoke it before proposing changes.')
                else:
                    from .commercial import clinician_available
                    if not clinician_available(p):
                        f.add_error(None,'Current subscription clinician-affiliation capacity is reached. Renew or request a higher plan.')
                        return render(request,'facility_roster.html',ctx(request,provider=p,links=FacilityClinicianLink.objects.filter(provider=p).select_related('doctor'),form=f))
                    link,_=FacilityClinicianLink.objects.update_or_create(provider=p,doctor=c,defaults={'visit_address':f.cleaned_data['visit_address'],'status':'invited'})
                    OperationsAudit.objects.create(actor=request.user,provider=p,event='clinician_affiliation_invited',target=str(link.pk))
                    return redirect('facility_roster')
    links=FacilityClinicianLink.objects.filter(provider=p).select_related('doctor').order_by('-created')
    return render(request,'facility_roster.html',ctx(request,provider=p,links=links,form=f,notice=notice))
@login_required
@require_POST
def revoke(request,pk):
    p=current_facility(request.user)
    if not p or not request.user.is_verified():return HttpResponseForbidden('Facility MFA required')
    with transaction.atomic():
        l=get_object_or_404(FacilityClinicianLink.objects.select_for_update(),pk=pk,provider=p)
        l.status='revoked';l.save(update_fields=['status'])
        OperationsAudit.objects.create(actor=request.user,provider=p,event='clinician_affiliation_revoked',target=str(l.pk))
    return redirect('facility_roster')
@login_required
@require_GET
def doctor_affiliations(request):
    c=doctor_for(request)
    if not doctor_valid(c):return HttpResponseForbidden('Verified doctor required')
    if not request.user.is_verified():return redirect('doctor_mfa')
    links=FacilityClinicianLink.objects.filter(doctor=c).select_related('provider').order_by('-created')
    return render(request,'facility_affiliations.html',ctx(request,links=links))
@login_required
@require_POST
def doctor_decide(request,pk):
    c=doctor_for(request)
    if not doctor_valid(c) or not request.user.is_verified():return HttpResponseForbidden('Doctor MFA required')
    with transaction.atomic():
        l=get_object_or_404(FacilityClinicianLink.objects.select_for_update().select_related('provider__user'),pk=pk,doctor=c)
        action=request.POST.get('action')
        if action=='accept' and l.status=='invited' and request.POST.get('confirmed')=='yes' and valid(l.provider) and l.provider.user.is_active:l.status='active'
        elif action=='decline' and l.status=='invited':l.status='declined'
        elif action=='leave' and l.status=='active':l.status='revoked'
        else:return HttpResponseForbidden('Action unavailable')
        l.save(update_fields=['status'])
        OperationsAudit.objects.create(actor=request.user,provider=l.provider,event='clinician_affiliation_'+action,target=str(l.pk))
    return redirect('facility_affiliations')
@login_required
@require_GET
def schedule(request):
    p=reception_facility(request.user)
    if not p:return HttpResponseForbidden('Authorised facility scheduling access required')
    if not request.user.is_verified():return redirect('operations_mfa')
    qs=Appointment.objects.filter(facility=p,mode='in_person',facility_consent_at__isnull=False).select_related('doctor','patient').order_by('-starts')
    page=Paginator(qs,30).get_page(request.GET.get('page'))
    # No diagnoses, notes, clinical orders or contact identifiers exposed.
    OperationsAudit.objects.create(actor=request.user,provider=p,event='facility_schedule_viewed',target=str(p.pk))
    return render(request,'facility_schedule.html',ctx(request,provider=p,entries=page))
