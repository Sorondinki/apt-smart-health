"""Owner-only self-service TOTP replacement; never an MFA recovery bypass."""
import base64
import secrets
from django import forms
from django.contrib.auth import get_user_model
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django_otp import login as otp_login, verify_token
from django_otp.plugins.otp_totp.models import TOTPDevice
from .models import OperationsAudit
from .views import office_allowed, owner_account, rate, OfficeCode

PENDING = 'office_security_pending'
URL = '/office/security/'

class StartReplacement(OfficeCode):
    password = forms.CharField(label='Current Office password', widget=forms.PasswordInput(attrs={'autocomplete':'current-password'}))
    field_order = ['password','otp']

class ConfirmReplacement(OfficeCode):
    otp = forms.RegexField(regex=r'^\d{6}$',label='New Authenticator code',widget=forms.TextInput(attrs={'inputmode':'numeric','autocomplete':'one-time-code'}))

def page(request, **ctx):
    response = render(request, 'office_security.html', dict(title='Security & 2FA', office_link=office_allowed(request), is_office=True, **ctx))
    response['Cache-Control'] = 'no-store'
    response['Referrer-Policy'] = 'same-origin'
    return response

def pending_for(request):
    p = request.session.get(PENDING)
    old = getattr(request.user, 'otp_device', None)
    if not isinstance(old, TOTPDevice) or not old.confirmed or not isinstance(p,dict) or p.get('expires',0) <= int(timezone.now().timestamp()) or p.get('user') != request.user.pk or p.get('old') != old.pk:
        request.session.pop(PENDING,None)
        return None
    return p

def prompt_new(request,p,form=None,notice=None):
    key = base64.b32encode(bytes.fromhex(p['key'])).decode('ascii').rstrip('=')
    return page(request,setup_key=key,nonce=p['nonce'],form=form if form is not None else ConfirmReplacement(),notice=notice)

@require_http_methods(['GET','POST'])
def security(request):
    if not office_allowed(request) or not isinstance(getattr(request.user,'otp_device',None),TOTPDevice):
        return HttpResponseForbidden('Office MFA required')
    if request.method == 'GET':
        p=pending_for(request)
        if p:return prompt_new(request,p)
        return page(request,form=StartReplacement(),rotated=request.session.pop('office_security_rotated',False))
    action=request.POST.get('action')
    if action == 'cancel':
        request.session.pop(PENDING,None)
        return redirect(URL)
    if not rate(request,'office-security-'+('confirm' if action=='confirm' else 'start'),request.user.username):
        request.session.pop(PENDING,None)
        return page(request,form=StartReplacement(),notice='Too many attempts. Existing Authenticator remains unchanged.')
    if action == 'start':
        request.session.pop(PENDING,None)
        form=StartReplacement(request.POST)
        old=request.user.otp_device
        if form.is_valid():
            if request.user.check_password(form.cleaned_data['password']) and verify_token(request.user,old.persistent_id,form.cleaned_data['otp']):
                p={'user':request.user.pk,'old':old.pk,'expires':int(timezone.now().timestamp())+300,'key':secrets.token_hex(20),'nonce':secrets.token_urlsafe(24)}
                request.session[PENDING]=p
                return redirect(URL)
            form.add_error(None,'Unable to verify your password and current Authenticator. Try a fresh code.')
        return page(request,form=form)
    if action != 'confirm':
        return HttpResponseForbidden('Unknown action')
    p=pending_for(request)
    if not p or not secrets.compare_digest(request.POST.get('nonce',''),p['nonce']):
        return page(request,form=StartReplacement(),notice='Setup expired or changed. Start again; your current Authenticator is still active.')
    form=ConfirmReplacement(request.POST)
    if not form.is_valid():return prompt_new(request,p,form)
    try:
        with transaction.atomic():
            user=get_user_model().objects.select_for_update().get(pk=request.user.pk)
            old=TOTPDevice.objects.select_for_update().get(pk=p['old'],user=user,confirmed=True)
            if not owner_account(user):raise ValueError()
            device=TOTPDevice.objects.create(user=user,name='Office Authenticator',key=p['key'],confirmed=False)
            if not device.verify_token(form.cleaned_data['otp']):raise ValueError()
            device.confirmed=True
            device.save(update_fields=['confirmed'])
            old.delete()
            OperationsAudit.objects.create(actor=user,event='office_authenticator_rotated',target=str(device.pk))
    except (ValueError,TOTPDevice.DoesNotExist,get_user_model().DoesNotExist):
        form.add_error('otp','New code not accepted. Your existing Authenticator is unchanged.')
        return prompt_new(request,p,form)
    request.session.pop(PENDING,None)
    request.session.cycle_key()
    otp_login(request,device)
    request.session['office_security_rotated']=True
    return redirect(URL)
