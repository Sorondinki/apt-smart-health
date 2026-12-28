"""Role-scoped APT and facility operations. Never grants a clinical licence."""
import secrets,uuid
from datetime import timedelta,datetime,time
from urllib.parse import urlencode
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model,login
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.decorators import login_required
from django.db import transaction,DatabaseError
from django.db.models import Q,Count
from django.http import HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from .models import Provider,PatientProfile,ClinicalCredential,Appointment,TeamMember,TeamInvitation,OperationsAudit,OperationsMeeting,ConsultationRoom,TEAM_ROLES
from .views import office_allowed,owner_account,rate,digest,OfficeCode,verified_device
from .verification import valid
from .mail import send_secure_link
U=get_user_model()
INTERNAL={'apt_md','md_staff','field_agent'}
FACILITY={'hospital','clinic','lab','pharmacy'}
FACILITY_ROLES={r for r,_ in TEAM_ROLES}-INTERNAL
def member_for(user):
    if not user.is_authenticated or not user.is_active:return None
    m=TeamMember.objects.select_related('provider').filter(user=user,status='active').first()
    if m and ((not m.provider_id and m.role in INTERNAL) or (m.provider_id and m.role in FACILITY_ROLES and valid(m.provider) and m.provider.user.is_active)):return m
    return None
def facility_for(user):
    if not user.is_authenticated or not user.is_active:return None
    p=Provider.objects.filter(user=user,role__in=FACILITY,status='approved').first()
    return p if p and valid(p) else None
def allowed_user(user):
    return bool(owner_account(user) or member_for(user) or facility_for(user))
def verified(request):
    return bool(allowed_user(request.user) and request.user.is_verified())
def ctx(request,**kw):
    return dict(public=settings.PUBLIC,office_link=office_allowed(request),**kw)
def audit(user,event,target,provider=None):
    OperationsAudit.objects.create(actor=user,event=event,target=str(target),provider=provider)
def scope(request):
    if office_allowed(request):return True,None
    if request.user.is_authenticated and request.user.is_verified():
        p=facility_for(request.user)
        if p:return True,p
    return False,None
def require_mfa_redirect(request):
    if not allowed_user(request.user):return HttpResponseForbidden('Authorised operations access required')
    return redirect('operations_mfa')
def directory_context():
    prov=Provider.objects.values('role','status').annotate(total=Count('id'))
    end=timezone.localdate()+timedelta(days=1);start=end-timedelta(days=30);trend=[]
    for low,high in [(0,9),(9,16),(16,23),(23,30)]:
        a,b=start+timedelta(days=low),start+timedelta(days=high)
        lo=timezone.make_aware(datetime.combine(a,time.min));hi=timezone.make_aware(datetime.combine(b,time.min))
        nums=[model.objects.filter(created__gte=lo,created__lt=hi).count() for model in (Provider,PatientProfile,Appointment,TeamMember)]
        trend.append({'label':a.strftime('%d %b')+'–'+(b-timedelta(days=1)).strftime('%d %b'),'providers':nums[0],'patients':nums[1],'appointments':nums[2],'staff':nums[3]})
    max_count=max([1]+[x[k] for x in trend for k in ('providers','patients','appointments','staff')])
    return {'trend':trend,'trend_max':max_count,'provider_total':Provider.objects.count(),'hospital_total':Provider.objects.filter(role__in=['hospital','clinic']).count(),'doctor_total':Provider.objects.filter(role='doctor').count(),'pending_total':Provider.objects.filter(status='pending').count(),'active_staff':TeamMember.objects.filter(status='active').count(),'agent_total':TeamMember.objects.filter(role='field_agent',status='active').count(),'patient_total':PatientProfile.objects.count(),'appointment_total':Appointment.objects.count(),'provider_counts':list(prov)}
class InviteForm(forms.Form):
    name=forms.CharField(max_length=100,label='Full name')
    email=forms.EmailField(max_length=150)
    role=forms.ChoiceField()
    location=forms.CharField(max_length=100,required=False,label='Office or region')
    confirmed=forms.BooleanField(label='I confirm this person is authorised to receive an invitation.')
    def __init__(self,provider,*args,**kwargs):
        super().__init__(*args,**kwargs)
        allowed=FACILITY_ROLES if provider else INTERNAL
        self.fields['role'].choices=[(v,l) for v,l in TEAM_ROLES if v in allowed]
    def clean_email(self):return self.cleaned_data['email'].strip().lower()
@require_http_methods(['GET','POST'])
@login_required
def team(request):
    ok,p=scope(request)
    if not ok:return require_mfa_redirect(request)
    form=InviteForm(p,request.POST or None);notice=None
    if request.method=='POST' and form.is_valid():
        data=form.cleaned_data; email=data['email']
        if not rate(request,'team-invite',email,True):form.add_error(None,'Invitation limit reached. Try again later.')
        elif U.objects.filter(username=email).exists():form.add_error('email','This email already has an account. Use an authorised account-linking process; no duplicate account is created.')
        elif settings.PUBLIC and not settings.RESEND_KEY:form.add_error(None,'Verified email service is required.')
        else:
            token=secrets.token_urlsafe(32)
            with transaction.atomic():
                old=TeamInvitation.objects.select_for_update().filter(email=email).first()
                from .commercial import staff_available
                if p and not staff_available(p,exclude_email=email):
                    form.add_error(None,'Your current subscription team capacity is reached. Renew or choose an appropriate plan before adding another staff account.')
                elif old and (old.provider_id!=(p.pk if p else None) or old.state=='claimed'):
                    form.add_error('email','This email belongs to another invitation scope.')
                else:
                    invite,_=TeamInvitation.objects.update_or_create(email=email,defaults={'provider':p,'issued_by':request.user,'name':data['name'],'role':data['role'],'location':data['location'],'digest':digest(token),'expires':timezone.now()+timedelta(minutes=30),'state':'pending'})
                    audit(request.user,'team_invite_created',invite.pk,p)
            if not form.errors:
                try:
                    send_secure_link(email,'team_invite',settings.ORIGIN+'/team/accept/?'+urlencode({'token':token}))
                    notice='Secure invitation sent. The recipient chooses a password and enrolls an Authenticator.'
                    form=InviteForm(p)
                except (OSError,RuntimeError,ValueError):
                    TeamInvitation.objects.filter(pk=invite.pk,digest=digest(token)).update(state='cancelled')
                    notice='Email was not accepted. Create a fresh invitation when delivery is working.'
    members=TeamMember.objects.filter(provider=p).select_related('user').order_by('name')[:100]
    facility_members=TeamMember.objects.filter(provider__isnull=False).select_related('provider','user').order_by('provider__label','name')[:100] if p is None else []
    invites=TeamInvitation.objects.filter(provider=p).exclude(state='claimed').order_by('-created')[:100]
    return render(request,'operations_team.html',ctx(request,provider=p,form=form,members=members,facility_members=facility_members,invites=invites,notice=notice))
@require_http_methods(['GET','POST'])
def accept(request):
    raw=(request.POST if request.method=='POST' else request.GET).get('token','')
    if not 1<=len(raw)<=128:return render(request,'care_form.html',ctx(request,title='Invitation unavailable',notice='Request a new invitation from your office.'))
    a=TeamInvitation.objects.select_related('provider','issued_by').filter(digest=digest(raw),expires__gt=timezone.now(),state='pending').first()
    if not a or (a.provider and not valid(a.provider)) or not a.issued_by.is_active:return render(request,'care_form.html',ctx(request,title='Invitation unavailable',notice='Request a new invitation from your office.'))
    if request.user.is_authenticated:return render(request,'care_form.html',ctx(request,title='Sign out first',notice='Sign out of the current account before activating another account.'))
    user=U(username=a.email,email=a.email,is_staff=False,is_superuser=False)
    form=SetPasswordForm(user,request.POST or None)
    if request.method=='POST' and form.is_valid():
        if not rate(request,'team-accept',a.email):return HttpResponseForbidden('Try later')
        try:
            with transaction.atomic():
                from .commercial import staff_available
                if a.provider and not staff_available(a.provider,exclude_email=a.email):raise ValueError()
                if TeamInvitation.objects.filter(pk=a.pk,digest=digest(raw),state='pending',expires__gt=timezone.now()).update(state='claimed')!=1 or U.objects.filter(username=a.email).exists():raise ValueError()
                u=form.save()
                m=TeamMember.objects.create(user=u,provider=a.provider,name=a.name,role=a.role,location=a.location)
                audit(u,'team_invite_claimed',m.pk,a.provider)
            login(request,u,backend='django.contrib.auth.backends.ModelBackend')
            return redirect('operations_mfa')
        except (DatabaseError,ValueError):form.add_error(None,'Invitation unavailable.')
    return render(request,'care_form.html',ctx(request,title='Activate your APT Smart Health team account',form=form,button='Activate and set up Authenticator',token=raw,notice=f'{a.get_role_display()} · {a.name}'))
@require_POST
def member_status(request,pk):
    ok,p=scope(request)
    if not ok:return HttpResponseForbidden('Authorised MFA required')
    action=request.POST.get('action')
    if action not in ('active','suspended','archived'):return HttpResponseForbidden('Invalid action')
    with transaction.atomic():
        q=TeamMember.objects.select_for_update()
        if p:q=q.filter(provider=p)
        # The founder may suspend platform access across organisations, never edit clinical records.
        m=get_object_or_404(q,pk=pk)
        if action=='active' and m.provider and not valid(m.provider):return HttpResponseForbidden('Facility verification required')
        m.status=action;m.save(update_fields=['status'])
        audit(request.user,'team_'+action,m.pk,m.provider)
    return redirect('operations_team')
@require_POST
def cancel_invite(request,pk):
    ok,p=scope(request)
    if not ok:return HttpResponseForbidden('Authorised MFA required')
    i=get_object_or_404(TeamInvitation,pk=pk,provider=p,state='pending')
    i.state='cancelled';i.save(update_fields=['state'])
    audit(request.user,'team_invite_cancelled',i.pk,p)
    return redirect('operations_team')
@login_required
@require_http_methods(['GET','POST'])
def mfa(request):
    partner=Provider.objects.filter(user=request.user,role='partner',profile_verified=True).first()
    partner_portal=bool(partner and request.user.is_active and valid(partner))
    if (not allowed_user(request.user) and not partner_portal) or owner_account(request.user):return HttpResponseForbidden('Active team or verified provider required')
    destination='provider_public_portal' if partner_portal else 'operations_workspace'
    if request.user.is_verified():return redirect(destination)
    confirmed=TOTPDevice.objects.filter(user=request.user,confirmed=True).exists()
    pending=TOTPDevice.objects.filter(user=request.user,confirmed=False).first() if not confirmed else None
    if request.method=='POST' and request.POST.get('action')=='enrol':
        if confirmed or not rate(request,'team-mfa-enrol',request.user.email) or not request.user.check_password(request.POST.get('password','')):return HttpResponseForbidden('Cannot start enrolment')
        with transaction.atomic():
            if TOTPDevice.objects.filter(user=request.user,confirmed=True).exists():return HttpResponseForbidden('Already enrolled')
            TOTPDevice.objects.filter(user=request.user,confirmed=False).delete()
            TOTPDevice.objects.create(user=request.user,name='Operations authenticator',confirmed=False)
        return redirect('operations_mfa')
    form=OfficeCode(request.POST or None)
    if request.method=='POST' and form.is_valid():
        if not rate(request,'team-otp',request.user.email):return HttpResponseForbidden('Try later')
        device=verified_device(request.user,form.cleaned_data['otp']) if confirmed else None
        if pending and not confirmed:
            with transaction.atomic():
                d=TOTPDevice.objects.select_for_update().filter(pk=pending.pk,user=request.user,confirmed=False).first()
                if d and d.verify_token(form.cleaned_data['otp']):
                    d.confirmed=True;d.save(update_fields=['confirmed']);device=d
        if device:otp_login(request,device);return redirect(destination)
        form.add_error('otp','Unable to verify code.')
    return render(request,'operations_mfa.html',ctx(request,form=form,confirmed=confirmed,uri=pending.config_url if pending else None))
@login_required
@require_GET
def workspace(request):
    if not verified(request):return require_mfa_redirect(request)
    if office_allowed(request):return redirect('office')
    p=facility_for(request.user); member=member_for(request.user)
    if member and member.role=='apt_md' and not member.provider_id:return redirect('apt_management')
    from .identity import title,kind
    return render(request,'operations_workspace.html',ctx(request,provider=p,member=member,department=member.get_role_display() if member else 'Facility management',provider_title=title(p) if p else '',provider_category=kind(p) if p else ''))
def counterparties(user):
    # Office and active APT staff may coordinate with verified facilities; facility teams stay in organisation scope.
    if not allowed_user(user):return []
    result={}
    def add(u,label):
        if u.pk!=user.pk and u.is_active and allowed_user(u):result[u.pk]=(u,label)
    if owner_account(user):
        for p in Provider.objects.filter(role__in=FACILITY,status='approved').select_related('user'):add(p.user,p.label)
        for m in TeamMember.objects.filter(provider__isnull=True,status='active').select_related('user'):add(m.user,m.name+' · '+m.get_role_display())
    else:
        owner=U.objects.filter(username__iexact=settings.OFFICE_OWNER_EMAIL,email__iexact=settings.OFFICE_OWNER_EMAIL,is_staff=True,is_active=True).first()
        if owner:add(owner,'APT Founder / Super Admin')
        member=member_for(user);p=facility_for(user) or (member.provider if member else None)
        if member and member.role in INTERNAL:
            for colleague in TeamMember.objects.filter(provider__isnull=True,status='active').select_related('user'):
                if member.role=='apt_md' or colleague.role=='apt_md':add(colleague.user,colleague.name+' · '+colleague.get_role_display())
            for fac in Provider.objects.filter(role__in=FACILITY,status='approved').select_related('user'):add(fac.user,fac.label)
        elif p:
            add(p.user,p.label+' · Facility administrator')
            for m in TeamMember.objects.filter(provider=p,status='active').select_related('user'):add(m.user,m.name+' · '+m.get_role_display())
    return sorted(result.values(),key=lambda x:x[1].casefold())
def meeting_scope(request,m):
    if not verified(request) or m.expires<=timezone.now() or m.status!='accepted' or not allowed_user(m.host) or not allowed_user(m.guest):return None
    if request.user.pk==m.host_id:return 'doctor'
    if request.user.pk==m.guest_id:return 'patient'
    return None
@login_required
@require_http_methods(['GET','POST'])
def communications(request):
    if not verified(request):return require_mfa_redirect(request)
    targets=counterparties(request.user)
    notice=None
    if request.method=='POST':
        target=next((u for u,label in targets if str(u.pk)==request.POST.get('target')),None)
        if not settings.HEALTH_TURN_SECRET:return HttpResponseForbidden('Secure relay must be configured')
        from .conferencing import active_conferences
        if active_conferences().exists():return render(request,'operations_communications.html',ctx(request,targets=targets,meetings=[],notice='An executive conference is active; wait for it to close before starting another operations call.',relay=True))
        if not target or not rate(request,'operations-call',request.user.email):return HttpResponseForbidden('Unavailable')
        with transaction.atomic():
            if OperationsMeeting.objects.filter(Q(host=request.user)|Q(guest=request.user),status__in=['pending','accepted'],expires__gt=timezone.now()).exists():notice='Finish the current invitation or call first.'
            else:
                m=OperationsMeeting.objects.create(uid=uuid.uuid4(),host=request.user,guest=target,expires=timezone.now()+timedelta(minutes=30))
                audit(request.user,'operations_call_created',m.pk)
                return redirect('operations_communications')
    meetings=OperationsMeeting.objects.filter(Q(host=request.user)|Q(guest=request.user),expires__gt=timezone.now()).select_related('host','guest').order_by('-created')[:20]
    return render(request,'operations_communications.html',ctx(request,targets=targets,meetings=meetings,notice=notice,relay=bool(settings.HEALTH_TURN_SECRET)))
@login_required
@require_POST
def meeting_action(request,uid):
    if not verified(request):return HttpResponseForbidden('Operations MFA required')
    with transaction.atomic():
        m=get_object_or_404(OperationsMeeting.objects.select_for_update().select_related('host','guest'),Q(host=request.user)|Q(guest=request.user),uid=uid,expires__gt=timezone.now())
        action=request.POST.get('action')
        if action=='accept' and m.guest_id==request.user.pk and m.status=='pending' and allowed_user(m.host) and settings.HEALTH_TURN_SECRET:
            m.status='accepted';m.save(update_fields=['status']);audit(request.user,'operations_call_accepted',m.pk)
        elif action=='end' and m.status in ('pending','accepted'):
            m.status='declined' if m.status=='pending' else 'ended';m.save(update_fields=['status']);ConsultationRoom.objects.filter(operations_meeting=m).update(ended=True);audit(request.user,'operations_call_ended',m.pk)
        elif action=='join':
            role=meeting_scope(request,m)
            from .conferencing import active_conferences
            if active_conferences().exists():return HttpResponseForbidden('Executive conference active; try after it ends')
            if not role or request.POST.get('consent')!='yes' or not settings.HEALTH_TURN_SECRET:return HttpResponseForbidden('Accepted invitation and consent required')
            r,_=ConsultationRoom.objects.get_or_create(operations_meeting=m,defaults={'room_id':uuid.uuid4(),'owner':m.host,'patient_code':digest(secrets.token_urlsafe(32)),'doctor_code':digest(secrets.token_urlsafe(32)),'expires':m.expires})
            if r.ended:return HttpResponseForbidden('Call ended')
            setattr(r,role+'_claimed',True);r.save(update_fields=[role+'_claimed'])
            request.session['consult_room']=str(r.room_id);request.session['consult_role']=role
            return redirect('consult_room')
        else:return HttpResponseForbidden('Action unavailable')
    return redirect('operations_communications')

from .identity import IdentityFields,identity_kwargs
class ProviderInviteForm(IdentityFields):
    email=forms.EmailField(max_length=150)
    confirmed=forms.BooleanField(label='I confirm the recipient has agreed to receive this invitation.')
    def clean_email(self):return self.cleaned_data['email'].strip().lower()
@require_http_methods(['GET','POST'])
def provider_invite(request):
    if not office_allowed(request):return HttpResponseForbidden('MD Office MFA required')
    from .models import Application
    f=ProviderInviteForm(request.POST or None)
    if request.method=='POST' and f.is_valid():
        data=f.cleaned_data;email=data['email']
        if U.objects.filter(username=email).exists():f.add_error('email','This email already has an account.')
        elif not rate(request,'provider-invite',email,True):f.add_error(None,'Invitation limit reached. Try later.')
        elif settings.PUBLIC and not settings.RESEND_KEY:f.add_error(None,'Verified email required.')
        else:
            token=secrets.token_urlsafe(32)
            with transaction.atomic():
                if Application.objects.filter(email=email,claimed=True).exists():f.add_error('email','This invitation already became an account.')
                else:
                    a,_=Application.objects.update_or_create(email=email,defaults={'role':data['role'],'label':data['label'],'digest':digest(token),'expires':timezone.now()+timedelta(minutes=30),'claimed':False,**identity_kwargs(data)})
                    audit(request.user,'provider_invited',a.pk)
            if not f.errors:
                try:
                    send_secure_link(email,'verify',settings.ORIGIN+'/verify/?'+urlencode({'token':token}))
                    return render(request,'care_form.html',ctx(request,title='Invitation sent',notice='The invited provider sets a password, then submits KYC/KYB evidence. This does not approve their clinical access.'))
                except (OSError,RuntimeError,ValueError):f.add_error(None,'Email not accepted; try again.')
    return render(request,'care_form.html',ctx(request,title='Invite a provider or medical facility',form=f,button='Send secure provider invitation',notice='Registration remains subject to independent KYC/KYB review.'))
