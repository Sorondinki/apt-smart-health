import hashlib,hmac,secrets,logging
from datetime import timedelta
from urllib.parse import urlencode
from pathlib import Path
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model,login,logout
from django.contrib.auth.forms import AuthenticationForm,SetPasswordForm
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django_otp import login as otp_login, devices_for_user, verify_token
from django.db import transaction, IntegrityError, DatabaseError
from django.db.models import F,Q
from django.http import HttpResponse,HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_POST
from .models import Application,Provider,RateBucket,ReviewEvent,ROLES,PatientProfile
from .mail import send_secure_link
User=get_user_model()
class AccessHeaders:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,r):
        if r.META.get('REMOTE_ADDR') not in ('127.0.0.1','::1') or (not settings.PUBLIC and any(k in r.META for k in ('HTTP_X_FORWARDED_FOR','HTTP_FORWARDED','HTTP_X_FORWARDED_HOST','HTTP_X_FORWARDED_PROTO','HTTP_X_REAL_IP'))): return HttpResponseForbidden('Local upstream only')
        response=self.get_response(r)
        # Read-only Founder assistance for known workspace entry points only.
        # The original permission denial remains intact; no role or tenant is impersonated.
        preview_entries={
            '/facility/clinicians/':'facility','/facility/appointments/':'reception',
            '/facility/ward-management/':'wards','/facility/ward-management/reconciliation/':'wards','/facility/reception/':'reception',
            '/facility/nurse-station/':'nurse','/doctor/dashboard/':'doctor',
            '/doctor/credentials/':'doctor','/doctor/affiliations/':'doctor',
            '/doctor/inpatient/':'admissions','/patient/dashboard/':'patient',
            '/clinical/history/':'patient','/clinical/service/inbox/':'lab-pharmacy',
            '/facility/finance/':'finance','/patient/billing/':'finance',
            '/provider/public-portal/':'provider-settings','/provider/profile/':'provider-settings',
            '/provider/billing/':'billing','/provider/verification/':'provider-settings','/management/':'management',
        }
        if r.method=='GET' and response.status_code==403 and r.path in preview_entries and office_allowed(r):
            response=render(r,'access_required.html',dict(title='Founder workspace preview',description='Your Super Admin account can inspect the workspace layout and support steps without opening a real patient or provider account.',office_link=True,founder=True,preview_url='/office/workspace-preview/'+preview_entries[r.path]+'/',info_url='/office/workspace-preview/'),status=403)
        response['Cache-Control']='no-store'; response['Content-Security-Policy']="default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'"; response['Permissions-Policy']='camera=(self), microphone=(self), geolocation=()' if getattr(r,'consultation_media',False) else 'camera=(), microphone=(), geolocation=()'; return response

def digest(raw): return hashlib.sha256(raw.encode()).hexdigest()
def rate(request,action,email='',mail=False):
    # Keyed hashes avoid retaining raw IP or email in rate-limit storage.
    now=timezone.now(); block=int(now.timestamp())//900; expiry=now+timedelta(minutes=30)
    ip=request.META.get('HTTP_X_REAL_IP','') if settings.PUBLIC else 'local'
    if settings.PUBLIC and not ip: return False
    limits=[(action+':ip:'+ip,10 if mail else 30)]
    if email: limits.append((action+':email:'+email,2 if mail else 8))
    if mail: limits.append(('all-mail',10))
    try:
        with transaction.atomic():
            RateBucket.objects.filter(expires__lt=now).delete()
            if mail:
                daily=hmac.new(settings.SECRET_KEY.encode(),f'mail-day:{int(now.timestamp())//86400}'.encode(),hashlib.sha256).hexdigest()
                RateBucket.objects.get_or_create(key=daily,defaults={'expires':now+timedelta(days=2)})
                if RateBucket.objects.filter(key=daily,count__lt=25).update(count=F('count')+1)!=1: return False
            for key,cap in limits:
                k=hmac.new(settings.SECRET_KEY.encode(),f'{block}:{key}'.encode(),hashlib.sha256).hexdigest()
                RateBucket.objects.get_or_create(key=k,defaults={'expires':expiry})
                if RateBucket.objects.filter(key=k,count__lt=cap).update(count=F('count')+1)!=1: return False
        return True
    except DatabaseError: return False
from .identity import IdentityFields, identity_kwargs
from . import referral
class Apply(IdentityFields):
    email=forms.EmailField(max_length=150)
    consent=forms.BooleanField(label='I understand this is provider onboarding only, not a clinical account; APT may contact me about my application.')
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        if settings.HEALTH_REFERRAL_ENABLED:
            self.fields['referral_source']=forms.ChoiceField(choices=referral.SOURCES,initial='direct',label='How did you hear about Smart Health?')
            self.fields['referral_proof']=forms.CharField(required=False,max_length=4096,widget=forms.HiddenInput)
    def clean(self):
        data=super().clean()
        if settings.HEALTH_REFERRAL_ENABLED:
            source=data.get('referral_source');proof=data.get('referral_proof','')
            if source=='partner':
                try:referral.open_proof(proof)
                except ValueError as exc:self.add_error('referral_source',str(exc))
            elif proof:self.add_error('referral_source','Clear your selected partner before choosing another source.')
        return data
    def clean_email(self):
        email=self.cleaned_data['email'].strip().lower()
        if not settings.PUBLIC and not email.endswith('@example.invalid'): raise forms.ValidationError('Local testing uses @example.invalid only.')
        return email
    def clean_label(self):
        label=self.cleaned_data['label'].strip()
        if not settings.PUBLIC and not label.lower().startswith('test '): raise forms.ValidationError('Use a fictional name starting with Test.')
        return label
class EmailForm(forms.Form): email=forms.EmailField(max_length=150)
class ProviderLogin(AuthenticationForm):
    def clean_username(self): return self.cleaned_data['username'].strip().lower()
class OfficeLogin(ProviderLogin): otp=forms.CharField(label='Authenticator code',min_length=6,max_length=6,widget=forms.TextInput(attrs={'inputmode':'numeric','autocomplete':'one-time-code'}))
class OfficeCode(forms.Form):
    otp=forms.RegexField(regex=r'^\d{6}$',label='Authenticator code',min_length=6,max_length=6,widget=forms.TextInput(attrs={'inputmode':'numeric','autocomplete':'one-time-code'}))
def owner_account(user):
    return bool(user.is_authenticated and user.is_active and user.is_staff and user.username.casefold()==settings.OFFICE_OWNER_EMAIL.casefold() and user.email.casefold()==settings.OFFICE_OWNER_EMAIL.casefold())
def verified_device(user,code):
    for device in devices_for_user(user,confirmed=True):
        accepted=verify_token(user,device.persistent_id,code)
        if accepted: return accepted
    return None
def screen(request,title,**ctx): return render(request,'screen.html',dict(title=title,public=settings.PUBLIC,office_link=office_allowed(request),**ctx))
def workspace_url(request):
    if request.user.is_authenticated:
        from .operations import member_for
        if member_for(request.user):return '/operations/workspace/'
        if PatientProfile.objects.filter(user=request.user).exists():return '/patient/dashboard/'
    return '/workspace/'
def home(request):
    from .care import provider_intake,patient_intake,clinical_open
    from .sponsorship import public_listings
    return render(request,'home.html',dict(sponsored_listings=public_listings(),public=settings.PUBLIC,signups_open=provider_intake(),patient_intake=patient_intake(),clinical=clinical_open(),office_link=office_allowed(request),workspace_url=workspace_url(request)))
def privacy(request): return screen(request,'Privacy & patient protection',privacy=True)
@require_http_methods(['GET','POST'])
def apply(request):
    from .care import provider_intake
    if not provider_intake(): return screen(request,'Registration is not open yet.',notice='Provider registration is paused. Please check again when APT opens intake.')
    role=request.GET.get('role','')
    f=Apply(request.POST or None,initial={'role':role} if role in dict(ROLES) else None)
    if request.method=='POST' and f.is_valid():
        email=f.cleaned_data['email']
        if rate(request,'apply',email,True) and not User.objects.filter(username=email).exists():
            token=secrets.token_urlsafe(32)
            try:
                with transaction.atomic():
                    if not Application.objects.filter(email=email,claimed=True).exists():
                        app,_=Application.objects.update_or_create(email=email,defaults={'role':f.cleaned_data['role'],'label':f.cleaned_data['label'],'digest':digest(token),'expires':timezone.now()+timedelta(minutes=30),'claimed':False,**identity_kwargs(f.cleaned_data)})
                        referral.save_draft(app,f.cleaned_data)
                send_secure_link(email,'verify',settings.ORIGIN+'/verify/?'+urlencode({'token':token}))
            except (DatabaseError,RuntimeError,OSError,ValueError): logging.getLogger(__name__).warning('Provider verification delivery unavailable')
        return screen(request,'Check your email',notice='If your application can be processed, a verification link will arrive. Check spam; links expire in 30 minutes.')
    return screen(request,'Register your provider practice',form=f,action='Send verification link',provider_referral=settings.HEALTH_REFERRAL_ENABLED,referral_prefill=request.GET.get('ref','').strip() if request.method=='GET' and referral.query_valid(request.GET.get('ref','')) else '',notice='Registration is free. New verified providers receive a 14-day software trial after Office approval. No plan selection or payment is required now. Clinical credentials and patient consent remain mandatory; patient services and sponsored listings are separate.')
@require_http_methods(['GET','POST'])
def verify(request):
    raw=request.POST.get('token','') if request.method=='POST' else request.GET.get('token','')
    if not 1<=len(raw)<=128: return screen(request,'Link unavailable',notice='Request a fresh verification link.')
    app=Application.objects.filter(digest=digest(raw),expires__gt=timezone.now(),claimed=False).first()
    if not app: return screen(request,'Link unavailable',notice='Request a fresh verification link.')
    # The email address and role are server-owned. No account exists before the user sets a password.
    user=User(username=app.email,email=app.email,is_staff=False,is_superuser=False)
    form=SetPasswordForm(user,request.POST or None)
    if request.method=='POST' and form.is_valid():
        try:
            with transaction.atomic():
                if Application.objects.filter(pk=app.pk,digest=digest(raw),claimed=False,expires__gt=timezone.now()).update(claimed=True)!=1: raise ValueError('Expired')
                if User.objects.filter(username=app.email).exists(): raise ValueError('Existing')
                user=form.save(); p=Provider.objects.create(user=user,role=app.role,label=app.label,representative_name=app.representative_name,designation=app.designation,institution_kind=app.institution_kind,location=app.location); ReviewEvent.objects.create(provider=p,action='verified_email'); referral.attach_provider(app,p)
            login(request,user,backend='django.contrib.auth.backends.ModelBackend'); return redirect('workspace')
        except (ValueError,DatabaseError): form.add_error(None,'This link can no longer be used.')
    return screen(request,'Verify email and choose password',form=form,action='Activate account',token=raw,notice=f'{app.get_role_display()} · {app.label}')
@require_http_methods(['GET','POST'])
def signin(request):
    f=ProviderLogin(request,data=request.POST or None)
    if request.method=='POST':
        email=request.POST.get('username','').strip().lower()[:150]
        if not rate(request,'login',email): return screen(request,'Try again later',notice='Too many attempts. Try later.')
        if f.is_valid():
            u=f.get_user()
            if owner_account(u):
                # Password is verified, but there is no authenticated Office session until MFA succeeds.
                logout(request)
                request.session.cycle_key()
                request.session['pending_office']={'id':u.pk,'hash':u.get_session_auth_hash(),'expires':int(timezone.now().timestamp())+300}
                return redirect('office_mfa')
            from .operations import member_for
            if not u.is_staff and member_for(u):login(request,u);return redirect('operations_mfa')
            if not u.is_staff and PatientProfile.objects.filter(user=u).exists(): login(request,u); return redirect('patient_dashboard')
            if not u.is_staff and Provider.objects.filter(user=u).exclude(status='revoked').exists(): login(request,u); return redirect('workspace')
            f.add_error(None,'Unable to sign in.')
    return screen(request,'Sign in to APT Smart Health',form=f,action='Sign in',forgot=True)
@require_http_methods(['GET','POST'])
def office_mfa(request):
    pending=request.session.get('pending_office')
    u=User.objects.filter(pk=pending.get('id')).first() if isinstance(pending,dict) and isinstance(pending.get('id'),int) else None
    if not u or not owner_account(u) or pending.get('expires',0)<=int(timezone.now().timestamp()) or not hmac.compare_digest(pending.get('hash',''),u.get_session_auth_hash()):
        request.session.pop('pending_office',None); return redirect('login')
    f=OfficeCode(request.POST or None)
    if request.method=='POST':
        if not rate(request,'office-mfa',u.username):
            request.session.pop('pending_office',None); return redirect('login')
        if f.is_valid():
            device=verified_device(u,f.cleaned_data['otp'])
            if device:
                request.session.pop('pending_office',None)
                login(request,u,backend='django.contrib.auth.backends.ModelBackend'); otp_login(request,device)
                return redirect('office')
            f.add_error('otp','Unable to verify this code. Try the current code.')
    return screen(request,'Verify your Authenticator',form=f,action='Verify and sign in',office_recovery=True)
@require_http_methods(['GET','POST'])
def office_login(request):
    f=OfficeLogin(request,data=request.POST or None)
    if request.method=='POST':
        email=request.POST.get('username','').strip().lower()[:150]
        if not rate(request,'office',email): return screen(request,'Try again later',notice='Too many attempts.')
        if f.is_valid():
            u=f.get_user()
            device=verified_device(u,f.cleaned_data['otp']) if owner_account(u) else None
            if device: login(request,u); otp_login(request,device); return redirect('office')
            f.add_error(None,'Unable to verify office sign-in.')
    return screen(request,'Office secure sign in',form=f,action='Verify and sign in')
@login_required
def workspace(request):
    p=Provider.objects.filter(user=request.user).exclude(status='revoked').first()
    if not p: return HttpResponseForbidden('Access denied')
    from .operations import facility_for
    from .identity import title,kind,profile_complete
    from .commercial import trial_end,trial_active
    return screen(request,'Your provider workspace',trial_end=trial_end(p),trial_active=trial_active(p),provider=p,facility_access=bool(facility_for(request.user)),provider_title=title(p),provider_kind=kind(p),profile_complete=profile_complete(p))
def office_allowed(request): return owner_account(request.user) and request.user.is_verified()
@require_http_methods(['GET'])
def office(request):
    if not office_allowed(request): return redirect('login') if not request.user.is_authenticated else HttpResponseForbidden('Office MFA required')
    from .verification import ready
    from .models import ProviderEvidence
    from django.db.models import Prefetch
    from django.core.paginator import Paginator
    role=request.GET.get('role','');status=request.GET.get('status','');query=request.GET.get('q','').strip()[:100]
    qs=Provider.objects.select_related('user').prefetch_related(Prefetch('providerevidence_set',queryset=ProviderEvidence.objects.defer('encrypted'))).order_by('-created')
    if role in dict(ROLES):qs=qs.filter(role=role)
    if status in ('pending','approved','revoked'):qs=qs.filter(status=status)
    if query:qs=qs.filter(Q(label__icontains=query)|Q(user__email__icontains=query))
    provider_page=Paginator(qs,30).get_page(request.GET.get('page'));providers=list(provider_page.object_list)
    from .identity import title,kind,profile_complete
    for provider in providers:
        provider.evidence_ready=ready(provider) and profile_complete(provider)
        provider.leadership_title=title(provider);provider.kind_label=kind(provider)
    from .operations import directory_context
    return screen(request,'Founder · Super Admin Command Center',providers=providers,is_office=True,hq=directory_context(),provider_page=provider_page,provider_roles=ROLES,role_filter=role,status_filter=status,search_filter=query)
@require_POST
def review(request,pk):
    if not office_allowed(request): return HttpResponseForbidden('Office MFA required')
    decision=request.POST.get('decision');
    if decision not in ('approved','revoked','reopen'): return HttpResponseForbidden('Unknown review decision')
    with transaction.atomic():
        p=get_object_or_404(Provider,pk=pk)
        if decision=='reopen':
            if p.status!='revoked':return HttpResponseForbidden('Not a revoked account')
            Provider.objects.filter(pk=pk,status='revoked').update(status='pending',profile_verified=False)
            from .models import ClinicalCredential
            ClinicalCredential.objects.filter(provider=p).exclude(status='revoked').update(status='pending',verified_by=None,verified_at=None)
            ReviewEvent.objects.create(provider=p,reviewer=request.user,action='reopen')
            return redirect('office')
        if p.status=='revoked': return HttpResponseForbidden('Revoked account')
        if decision=='approved':
            from .verification import ready
            from .identity import profile_complete
            if not ready(p) or not profile_complete(p) or request.POST.get('confirmed')!='yes':
                return screen(request,'Verification incomplete',notice='Review the representative role, institution profile, required evidence and independent checks before approval.')
        updates=dict(status=decision,profile_verified=(decision=='approved'))
        # First approval only. Never reset a trial on revocation/reapproval or alter legacy subscriptions.
        if decision=='approved' and p.status=='pending' and p.trial_started is None and not ReviewEvent.objects.filter(provider=p,action='approved').exists():
            from .models import HealthSubscription
            if not HealthSubscription.objects.filter(provider=p).exists():updates['trial_started']=timezone.now()
        if Provider.objects.filter(pk=pk,status=p.status).update(**updates)==1:
            ReviewEvent.objects.create(provider=p,reviewer=request.user,action=decision)
            if decision=='approved':referral.queue_approval(p)
    return redirect('office')
@require_POST
def signout(request): logout(request); return redirect('home')
@require_http_methods(['GET','POST'])
def forgot(request):
    f=EmailForm(request.POST or None)
    if request.method=='POST' and f.is_valid():
        email=f.cleaned_data['email'].strip().lower()
        if rate(request,'reset',email,True) and (settings.RESEND_KEY or not settings.PUBLIC):
            u=User.objects.filter(Q(provider__status__in=['pending','approved'])|Q(patientprofile__isnull=False)|Q(teammember__status='active'),username=email,is_staff=False,is_active=True).first()
            if u:
                try: send_secure_link(email,'reset',settings.ORIGIN+'/reset/?'+urlencode({'id':u.pk,'token':default_token_generator.make_token(u)}))
                except (OSError,ValueError,RuntimeError): logging.getLogger(__name__).warning('Password recovery delivery unavailable')
        return screen(request,'Check your email',notice='If an eligible account exists, password recovery instructions will arrive.')
    return screen(request,'Recover account access',form=f,action='Send recovery link')
@require_http_methods(['GET','POST'])
def reset(request):
    src=request.POST if request.method=='POST' else request.GET
    uid=src.get('id',''); token=src.get('token','')
    u=User.objects.filter(Q(provider__status__in=['pending','approved'])|Q(patientprofile__isnull=False)|Q(teammember__status='active'),pk=int(uid),is_staff=False,is_active=True).first() if uid.isdecimal() and len(uid)<12 else None
    if not u or not default_token_generator.check_token(u,token): return screen(request,'Link unavailable',notice='Request a new password recovery link.')
    form=SetPasswordForm(u,request.POST or None)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            u.refresh_from_db()
            if not default_token_generator.check_token(u,token): return screen(request,'Link unavailable',notice='Request a new password recovery link.')
            form.save()
        return redirect('login')
    return screen(request,'Choose a new password',form=form,action='Reset password',token=token,uid=uid)
def health(request):
    from django.db import connection
    with connection.cursor() as c: c.execute('SELECT 1'); c.fetchone()
    return HttpResponse('APT HEALTH ONBOARDING OK',content_type='text/plain')
def css(request): return HttpResponse((Path(__file__).resolve().parent.parent/'static/health.css').read_text(),content_type='text/css')

