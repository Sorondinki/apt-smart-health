from datetime import timedelta
from urllib.parse import urlencode
import secrets,uuid
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model,login
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.decorators import login_required
from django.db import transaction,DatabaseError
from django.http import HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .models import CareControl,PatientEnrollment,PatientProfile,ClinicalCredential,Provider,Appointment,ConsultationRoom
from .views import office_allowed,rate,digest,OfficeCode,verified_device
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from .mail import send_secure_link
U=get_user_model()
NOTICE='patient-consent-2026-12-25'
def controls():
    return CareControl.objects.filter(pk=1).first() or CareControl(pk=1)
def provider_intake():
    return settings.SIGNUPS_OPEN or controls().provider_intake
def patient_intake():return controls().patient_intake
def clinical_open():
    return bool(controls().clinical_video and settings.HEALTH_TURN_SECRET)
def doctor_valid(c):
    from .verification import valid
    return bool(c and valid(c.provider) and c.status=='verified' and c.license_expires>=timezone.localdate() and c.provider.status=='approved' and c.provider.role=='doctor' and c.provider.user.is_active)
def doctor_ready(c):return doctor_valid(c) and TOTPDevice.objects.filter(user=c.provider.user,confirmed=True).exists()
def doctors():
    qs=ClinicalCredential.objects.select_related('provider__user').filter(status='verified',license_expires__gte=timezone.localdate(),provider__status='approved',provider__role='doctor',provider__user__is_active=True,provider__user__totpdevice__confirmed=True).distinct().order_by('name')
    return [c for c in qs if doctor_valid(c)]
def template(request,name,**ctx):
    return render(request,name,dict(office_link=office_allowed(request),public=settings.PUBLIC,**ctx))
def patient(request):
    from .facility import active_links
    directory=doctors()[:24]
    for d in directory:d.in_person_links=active_links(d)
    return template(request,'patient.html',intake=patient_intake(),clinical=clinical_open(),doctors=directory,patient_account=patient_for(request))
class SignUp(forms.Form):
    email=forms.EmailField(max_length=150)
    name=forms.CharField(max_length=80,label='Your name')
    preferred_provider=forms.ChoiceField(required=False,label='Preferred registered healthcare provider (optional)',help_text='This choice is a private preference, not consent to share medical records. You can register without selecting a provider.')
    def __init__(self,*args,**kwargs):
        from .provider_directory import selectable
        super().__init__(*args,**kwargs)
        self.providers={str(p.pk):p for p in selectable()}
        self.fields['preferred_provider'].choices=[('', 'No provider selected')]+[(str(p.pk),f'{p.label} · {p.location}') for p in self.providers.values()]
    def clean_preferred_provider(self):
        return self.providers.get(self.cleaned_data['preferred_provider'])
    adult=forms.BooleanField(label='I am 18 years or older.')
    consent=forms.BooleanField(label='I have read the privacy notice and agree to use my name and email for account, appointment and consultation services.')
    def clean_email(self):
        email=self.cleaned_data['email'].strip().lower()
        if not settings.PUBLIC and not email.endswith('@example.invalid'):raise forms.ValidationError('Local development uses fictional accounts only.')
        return email
@require_http_methods(['GET','POST'])
def register(request):
    if not patient_intake():return template(request,'care_form.html',title='Create a patient account',notice='New patient account registration is currently paused. Please check again when the APT office opens intake.')
    f=SignUp(request.POST or None,initial={'preferred_provider':request.GET.get('provider','')})
    if request.method=='POST' and f.is_valid():
        email=f.cleaned_data['email']
        if rate(request,'patient-apply',email,True) and not U.objects.filter(username=email).exists():
            token=secrets.token_urlsafe(32)
            try:
                PatientEnrollment.objects.filter(expires__lte=timezone.now()).delete()
                PatientEnrollment.objects.update_or_create(email=email,defaults={'name':f.cleaned_data['name'],'preferred_provider':f.cleaned_data['preferred_provider'],'digest':digest(token),'expires':timezone.now()+timedelta(minutes=30)})
                send_secure_link(email,'patient_verify',settings.ORIGIN+'/patient/verify/?'+urlencode({'token':token}))
            except (DatabaseError,OSError,ValueError,RuntimeError):pass
        return template(request,'care_form.html',title='Check your email',notice='If your request can be processed, you will receive a private verification link. Check Spam as well. The link expires in 30 minutes.')
    return template(request,'care_form.html',title='Create a patient account',form=f,button='Send verification email')
@require_http_methods(['GET','POST'])
def verify(request):
    raw=(request.POST if request.method=='POST' else request.GET).get('token','')
    if not 1<=len(raw)<=128:return template(request,'care_form.html',title='Link unavailable',notice='Request a new verification link.')
    a=PatientEnrollment.objects.filter(digest=digest(raw),expires__gt=timezone.now()).first()
    if not a:return template(request,'care_form.html',title='Link unavailable',notice='Request a new verification link.')
    u=U(username=a.email,email=a.email,is_staff=False,is_superuser=False);f=SetPasswordForm(u,request.POST or None)
    if request.method=='POST' and f.is_valid():
        try:
            with transaction.atomic():
                count,_=PatientEnrollment.objects.filter(pk=a.pk,digest=digest(raw),expires__gt=timezone.now()).delete()
                if count!=1 or U.objects.filter(username=a.email).exists():raise ValueError()
                from .provider_directory import eligible
                preferred=a.preferred_provider if eligible(a.preferred_provider) else None
                user=f.save();PatientProfile.objects.create(user=user,name=a.name,consent_version=NOTICE,preferred_provider=preferred)
            login(request,user,backend='django.contrib.auth.backends.ModelBackend')
            return redirect('patient_dashboard')
        except (DatabaseError,ValueError):f.add_error(None,'Link unavailable. Request a new one.')
    return template(request,'care_form.html',title='Verify your account and choose a password',form=f,button='Activate account',token=raw)
def patient_for(request):
    return PatientProfile.objects.filter(user=request.user).first() if request.user.is_authenticated else None
def doctor_for(request):
    return ClinicalCredential.objects.select_related('provider__user').filter(provider__user=request.user).first() if request.user.is_authenticated else None
@login_required
@require_GET
def dashboard(request):
    p=patient_for(request)
    if not p:return HttpResponseForbidden('Patient access required')
    appointments=Appointment.objects.filter(patient=p).select_related('doctor').order_by('-starts')[:50]
    from .provider_directory import eligible,portal_path
    preferred=p.preferred_provider if eligible(p.preferred_provider) else None
    return template(request,'care_dashboard.html',patient=p,appointments=appointments,clinical=clinical_open(),preferred=preferred,preferred_path=portal_path(preferred) if preferred else None)
class CredentialForm(forms.ModelForm):
    license_expires=forms.DateField(label='Practising licence expiry date',widget=forms.DateInput(attrs={'type':'date'}))
    class Meta:
        model=ClinicalCredential;fields=['name','specialty','registration_ref','license_expires']
        labels={'name':'Registered professional name','specialty':'Specialty or primary field','registration_ref':'MDCN registration / licence reference'}
class ReviewLicence(forms.Form):
    confirmed=forms.BooleanField(label='I checked the practitioner identity, current practising licence and professional standing with the appropriate authority.')
@login_required
@require_http_methods(['GET','POST'])
def credential(request):
    provider=Provider.objects.filter(user=request.user,role='doctor',status='approved').first()
    if not provider:return HttpResponseForbidden('Approved independent doctor account required')
    existing=doctor_for(request)
    if existing and existing.status=='revoked':return HttpResponseForbidden('Contact Office for credential review')
    f=CredentialForm(request.POST or None,instance=existing)
    if request.method=='POST' and f.is_valid():
        if f.cleaned_data['license_expires']<timezone.localdate():f.add_error('license_expires','Enter an unexpired licence.')
        else:
            from .verification import valid
            from .models import ProviderEvidence
            if not valid(provider) or not ProviderEvidence.objects.filter(provider=provider,kind='licence',expires=f.cleaned_data['license_expires']).exists() or not ProviderEvidence.objects.filter(provider=provider,kind='professional',reference=f.cleaned_data['registration_ref']).exists():
                f.add_error(None,'Complete current KYC evidence first; your registration reference and licence expiry must match the verified evidence.')
                return template(request,'care_form.html',title='Professional credentials',form=f,button='Submit for review')
            with transaction.atomic():
                c=f.save(commit=False);c.provider=provider;c.status='pending';c.verified_by=None;c.verified_at=None;c.save()
            return redirect('doctor_dashboard')
    return template(request,'care_form.html',title='Professional credentials',form=f,button='Submit for review',notice='Your registration reference is private to the Office. Submitting details does not verify a licence.')
@login_required
@require_GET
def doctor_dashboard(request):
    provider=Provider.objects.filter(user=request.user,role='doctor').exclude(status='revoked').first()
    if not provider:return HttpResponseForbidden('Doctor access required')
    c=doctor_for(request)
    if doctor_valid(c) and not request.user.is_verified():return redirect('doctor_mfa')
    apps=Appointment.objects.filter(doctor=c).select_related('patient').order_by('-starts')[:50] if c and doctor_valid(c) and request.user.is_verified() else []
    return template(request,'care_dashboard.html',doctor=c,provider=provider,appointments=apps,clinical=clinical_open() and doctor_valid(c))
class Book(forms.Form):
    mode=forms.ChoiceField(required=False,label='Visit type')
    facility=forms.ChoiceField(required=False,label='Verified facility for in-person appointment')
    facility_consent=forms.BooleanField(required=False,label='For an in-person appointment, I agree to share my name, clinician and appointment time with the selected facility reception team.')
    def __init__(self,doctor,*args,**kwargs):
        from .facility import active_links
        from .doctor_schedule import future_slots
        super().__init__(*args,**kwargs)
        self.doctor=doctor
        self.fields["starts"].widget.choices=[("","Select a published time")]+[(timezone.localtime(slot.starts).strftime("%Y-%m-%dT%H:%M"),timezone.localtime(slot.starts).strftime("%a %d %b %Y · %H:%M WAT")) for slot in future_slots(doctor)[:1500]]
        self.links={str(l.pk):l for l in active_links(doctor)}
        self.fields['mode'].choices=([('video','Private video consultation')] if clinical_open() else [])+([('in_person','In-person appointment')] if self.links else [])
        self.fields['facility'].choices=[('','No facility (video only)')]+[(str(l.pk),l.provider.label+' · '+l.visit_address) for l in self.links.values()]
    def clean(self):
        data=super().clean();mode=data.get('mode') or 'video'
        if mode=='video' and not clinical_open():raise forms.ValidationError('Video consultation is not currently available.')
        if mode=='video' and data.get('facility'):raise forms.ValidationError('Choose no facility for a video consultation.')
        if mode=='in_person' and (data.get('facility') not in self.links or not data.get('facility_consent')):raise forms.ValidationError('Choose the facility and consent to share scheduling details.')
        data['mode']=mode;return data
    starts=forms.DateTimeField(label='Published consultation time (WAT)',widget=forms.Select())
    def clean_starts(self):
        d=self.cleaned_data['starts'];now=timezone.now()
        if d<now+timedelta(minutes=15) or d>now+timedelta(days=30) or d.minute%30 or d.second or d.microsecond:raise forms.ValidationError('Choose a half-hour slot between 15 minutes and 30 days from now.')
        from .doctor_schedule import future_slots
        if not future_slots(self.doctor).filter(starts=d).exists():raise forms.ValidationError('This time is not published or has already been requested. Choose another slot.')
        return d
@login_required
@require_http_methods(['GET','POST'])
def booking(request,pk):
    p=patient_for(request);c=get_object_or_404(ClinicalCredential.objects.select_related('provider__user'),pk=pk)
    from .facility import active_links,active_link
    if not p or not doctor_ready(c) or (not clinical_open() and not active_links(c)):return HttpResponseForbidden('A verified clinician and available consultation service are required.')
    suggested=request.GET.get('facility','')
    f=Book(c,request.POST or None,initial={'facility':suggested,'mode':'in_person'} if any(str(l.pk)==suggested for l in active_links(c)) else None)
    if request.method=='POST' and f.is_valid():
        if not rate(request,'appointment',request.user.email):return HttpResponseForbidden('Try later')
        with transaction.atomic():
            from .doctor_schedule import future_slots
            starts=f.cleaned_data['starts']
            if not doctor_ready(c) or not future_slots(c).filter(starts=starts).exists():f.add_error(None,'This time is no longer available. Choose another slot.')
            elif Appointment.objects.filter(patient=p,starts=starts,status__in=['requested','accepted']).exists():f.add_error(None,'You already have an appointment request or booking at this time.')
            else:
                mode=f.cleaned_data['mode'];link=f.links.get(f.cleaned_data.get('facility')) if mode=='in_person' else None
                if mode=='video' and not clinical_open():return HttpResponseForbidden('Video consultation is not currently available')
                if link:
                    link.refresh_from_db()
                    if not active_link(link):return HttpResponseForbidden('Facility affiliation no longer available')
                Appointment.objects.create(uid=uuid.uuid4(),patient=p,doctor=c,starts=f.cleaned_data['starts'],mode=mode,facility=link.provider if link else None,visit_address=link.visit_address if link else '',facility_consent_at=timezone.now() if link else None)
                return redirect('patient_dashboard')
    return template(request,'care_form.html',title='Request consultation with '+c.name,form=f,button='Request appointment',notice='Choose a time published by the doctor. Your request reserves it until the doctor responds or you cancel. Do not submit medical details here; use the private consultation.')
def scope(request,a):
    if not request.user.is_authenticated:return None
    if a.patient.user_id==request.user.pk:return 'patient'
    if a.doctor.provider.user_id==request.user.pk and doctor_valid(a.doctor) and request.user.is_verified():return 'doctor'
    return None
@require_POST
@login_required
def decide(request,uid):
    with transaction.atomic():
        a=get_object_or_404(Appointment.objects.select_related('patient__user','doctor__provider__user'),uid=uid)
        role=scope(request,a);action=request.POST.get('action','')
        if not role:return HttpResponseForbidden('Not your appointment')
        from .facility import appointment_available
        if role=='patient' and action=='cancel' and a.status in ['requested','accepted']:a.status='cancelled'
        elif role=='doctor' and action=='accept' and a.status=='requested' and a.starts>timezone.now() and appointment_available(a):
            if Appointment.objects.filter(doctor=a.doctor,status='accepted',starts=a.starts).exclude(pk=a.pk).exists() or Appointment.objects.filter(patient=a.patient,status='accepted',starts=a.starts).exclude(pk=a.pk).exists():return HttpResponseForbidden('Time already reserved')
            a.status='accepted'
        elif role=='doctor' and action=='decline' and a.status=='requested':a.status='declined'
        elif role=='doctor' and action=='cancel' and a.status=='accepted' and a.starts>timezone.now():
            if ConsultationRoom.objects.filter(appointment=a,ended=False,expires__gt=timezone.now()).exists():return HttpResponseForbidden('A consultation is active')
            a.status='cancelled'
        elif role=='doctor' and action=='complete' and a.status=='accepted' and a.starts<=timezone.now():a.status='completed'
        else:return HttpResponseForbidden('Not permitted')
        a.save(update_fields=['status'])
    return redirect('patient_dashboard' if role=='patient' else 'doctor_dashboard')
@require_POST
@login_required
def join_visit(request,uid):
    a=get_object_or_404(Appointment.objects.select_related('patient__user','doctor__provider__user'),uid=uid)
    role=scope(request,a);now=timezone.now()
    if not role or a.mode!='video' or not clinical_open() or a.status!='accepted' or not doctor_ready(a.doctor) or not a.starts-timedelta(minutes=15)<=now<=a.starts+timedelta(hours=2) or request.POST.get('consent')!='yes':return HttpResponseForbidden('Consultation is not available or consent is missing')
    with transaction.atomic():
        r,_=ConsultationRoom.objects.get_or_create(appointment=a,defaults={'room_id':uuid.uuid4(),'owner':a.doctor.provider.user,'patient_code':digest(secrets.token_urlsafe(32)),'doctor_code':digest(secrets.token_urlsafe(32)),'expires':a.starts+timedelta(hours=2)})
        if r.ended:return HttpResponseForbidden('Consultation room ended')
        setattr(r,role+'_claimed',True);r.save(update_fields=[role+'_claimed'])
    request.session['consult_room']=str(r.room_id);request.session['consult_role']=role
    return redirect('consult_room')
@require_http_methods(['GET','POST'])
def office_controls(request):
    if not office_allowed(request):return HttpResponseForbidden('Office MFA required')
    if request.method=='POST':
        action=request.POST.get('action')
        c,_=CareControl.objects.get_or_create(pk=1)
        if action in ('provider_intake','patient_intake'):
            value=request.POST.get('value')=='yes'
            if value and settings.PUBLIC and not settings.RESEND_KEY:return HttpResponseForbidden('Verified email is required')
            setattr(c,action,value);c.save(update_fields=[action,'changed'])
        elif action=='clinical_records':
            value=request.POST.get('value')=='yes'
            if value and request.POST.get('confirmed')!='yes':return template(request,'care_office.html',control=controls(),relay=bool(settings.HEALTH_TURN_SECRET),has_doctor=bool(doctors()),credentials=ClinicalCredential.objects.select_related('provider').order_by('-updated')[:100],notice='Confirm data protection and clinical record governance before enabling new entries.')
            c.clinical_records=value;c.save(update_fields=['clinical_records','changed'])
            from .models import OperationsAudit
            OperationsAudit.objects.create(actor=request.user,event='clinical_records_enabled' if value else 'clinical_records_paused',target='clinical_records')
        elif action=='pause_clinical':
            c.clinical_video=False;c.save(update_fields=['clinical_video','changed'])
        elif action=='open_clinical':
            if not settings.HEALTH_TURN_SECRET or not doctors() or request.POST.get('ready')!='yes':return render(request,'care_office.html',dict(public=settings.PUBLIC,office_link=True,control=controls(),relay=bool(settings.HEALTH_TURN_SECRET),has_doctor=bool(doctors()),credentials=ClinicalCredential.objects.select_related('provider').order_by('-updated')[:100],notice='Complete provider KYC/KYB and verify a doctor first. Patient and provider registration can be opened independently.'),status=403)
            c.clinical_video=True;c.save(update_fields=['clinical_video','changed'])
        else:return HttpResponseForbidden('Unknown control')
        return redirect('care_office')
    return template(request,'care_office.html',control=controls(),relay=bool(settings.HEALTH_TURN_SECRET),has_doctor=bool(doctors()),credentials=ClinicalCredential.objects.select_related('provider').order_by('-updated')[:100])
@require_POST
def licence_review(request,pk):
    from .verification import valid as provider_verification_valid
    if not office_allowed(request):return HttpResponseForbidden('Office MFA required')
    c=get_object_or_404(ClinicalCredential.objects.select_related('provider'),pk=pk)
    if request.POST.get('decision')=='revoke':
        c.status='revoked';c.save(update_fields=['status'])
    elif request.POST.get('decision')=='verify' and ReviewLicence(request.POST).is_valid() and c.status=='pending' and c.license_expires>=timezone.localdate() and c.provider.status=='approved' and c.provider.role=='doctor' and provider_verification_valid(c.provider):
        c.status='verified';c.verified_by=request.user;c.verified_at=timezone.now();c.save(update_fields=['status','verified_by','verified_at'])
    else:return HttpResponseForbidden('Independent licence check required')
    return redirect('care_office')

@login_required
@require_http_methods(['GET','POST'])
def doctor_mfa(request):
    p=Provider.objects.filter(user=request.user,role='doctor',status='approved').first()
    if not p:return HttpResponseForbidden('Approved doctor access required')
    if request.user.is_verified():return redirect('doctor_dashboard')
    confirmed=TOTPDevice.objects.filter(user=request.user,confirmed=True).exists()
    pending=TOTPDevice.objects.filter(user=request.user,confirmed=False).first() if not confirmed else None
    if request.method=='POST' and request.POST.get('action')=='enrol':
        if confirmed or not request.user.check_password(request.POST.get('password','')) or not rate(request,'doctor-enrol',request.user.email):return HttpResponseForbidden('Cannot start enrolment')
        with transaction.atomic():
            if TOTPDevice.objects.filter(user=request.user,confirmed=True).exists():return HttpResponseForbidden('Already enrolled')
            TOTPDevice.objects.filter(user=request.user,confirmed=False).delete()
            TOTPDevice.objects.create(user=request.user,name='Doctor authenticator',confirmed=False)
        return redirect('doctor_mfa')
    f=OfficeCode(request.POST or None)
    if request.method=='POST' and f.is_valid():
        if not rate(request,'doctor-otp',request.user.email):return HttpResponseForbidden('Try later')
        device=verified_device(request.user,f.cleaned_data['otp']) if confirmed else None
        if not confirmed and pending:
            with transaction.atomic():
                d=TOTPDevice.objects.filter(pk=pending.pk,user=request.user,confirmed=False).first()
                if d and d.verify_token(f.cleaned_data['otp']):
                    d.confirmed=True;d.save(update_fields=['confirmed']);device=d
        if device:
            otp_login(request,device);return redirect('doctor_dashboard')
        f.add_error('otp','Unable to verify this code.')
    # The private setup secret is exposed only in an authenticated doctor session, never in the public directory.
    uri=pending.config_url if pending else None
    return template(request,'doctor_mfa.html',form=f,confirmed=confirmed,uri=uri)
