"""Founder recovery: verified password session, email challenge, then new TOTP."""
import base64
import hashlib
import hmac
import logging
import secrets
from pathlib import Path
from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.db import transaction, DatabaseError
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from . import mail
from .models import OperationsAudit
from .views import owner_account, rate, OfficeCode

STATE='office_recovery_pending'
URL='/office/mfa/recover/'
U=get_user_model()

class RecoveryCode(forms.Form):
    code=forms.RegexField(regex=r'^[0-9]{8}$',label='Email recovery code (8 digits)',widget=forms.TextInput(attrs={'inputmode':'numeric','autocomplete':'one-time-code','maxlength':8}))

class NewCode(OfficeCode):
    otp=forms.RegexField(regex=r'^[0-9]{6}$',label='New Authenticator code',widget=forms.TextInput(attrs={'inputmode':'numeric','autocomplete':'one-time-code','maxlength':6}))

def now(): return int(timezone.now().timestamp())
def keyed(value): return hmac.new(settings.SECRET_KEY.encode(),('office-recovery:'+value).encode(),hashlib.sha256).hexdigest()
def fingerprint(user):
    # Any change to the owner's confirmed TOTP set invalidates pending recovery.
    return list(TOTPDevice.objects.filter(user=user,confirmed=True).order_by('pk').values_list('pk',flat=True))

def pending_owner(request):
    p=request.session.get('pending_office')
    u=U.objects.filter(pk=p.get('id')).first() if isinstance(p,dict) and isinstance(p.get('id'),int) else None
    if request.user.is_authenticated or not u or not owner_account(u) or p.get('expires',0)<=now() or not hmac.compare_digest(p.get('hash',''),u.get_session_auth_hash()):
        request.session.pop('pending_office',None)
        request.session.pop(STATE,None)
        return None
    return u

def valid_state(request,u):
    p=request.session.get(STATE)
    if not isinstance(p,dict) or p.get('expires',0)<=now() or p.get('user')!=u.pk or p.get('devices')!=fingerprint(u):
        request.session.pop(STATE,None);return None
    return p

def new_key(p):
    return keyed('setup:'+p['nonce'])[:40]

def page(request,p=None,form=None,notice=None):
    setup=p and p.get('stage')=='setup'
    response=render(request,'office_recovery.html',{'title':'Recover Founder Authenticator','stage':p.get('stage') if p else 'start','form':form if form is not None else NewCode() if setup else RecoveryCode() if p else None,'setup_key':base64.b32encode(bytes.fromhex(new_key(p))).decode('ascii').rstrip('=') if setup else None,'nonce':p.get('nonce') if p else None,'notice':notice})
    response['Cache-Control']='no-store'
    response['Referrer-Policy']='no-referrer'
    return response

@require_http_methods(['GET','POST'])
def recover(request):
    u=pending_owner(request)
    if not u:return redirect('login')
    p=valid_state(request,u)
    if request.method=='GET':return page(request,p)
    action=request.POST.get('action')
    if action=='cancel':
        request.session.pop(STATE,None);request.session.pop('pending_office',None)
        return redirect('login')
    if action=='send':
        if p:return page(request,p,notice='An active recovery is already in progress. Complete it or start again.')
        if not rate(request,'office-recovery-mail',u.username,mail=True):return page(request,notice='Too many requests. Try again later.')
        if settings.PUBLIC and not settings.RESEND_KEY:return page(request,notice='Email recovery unavailable. Contact the trusted server administrator.')
        code=f'{secrets.randbelow(10**8):08d}'
        nonce=secrets.token_urlsafe(32)
        p={'user':u.pk,'devices':fingerprint(u),'nonce':nonce,'stage':'email','digest':keyed(nonce+':'+code),'expires':min(now()+300,request.session['pending_office']['expires']),'attempts':0}
        try:mail.send_office_recovery_code(u.email,code)
        except (OSError,ValueError,RuntimeError):
            logging.getLogger(__name__).warning('Founder authenticator recovery delivery unavailable')
            return page(request,notice='The email provider did not accept the recovery request. Existing Authenticator unchanged.')
        request.session[STATE]=p
        return redirect(URL)
    if action not in ('verify','confirm') or not p or not secrets.compare_digest(request.POST.get('nonce',''),p['nonce']):
        return page(request,p,notice='Recovery expired or changed. Sign in again.')
    if (action=='verify' and p['stage']!='email') or (action=='confirm' and p['stage']!='setup'):
        return HttpResponseForbidden('Invalid recovery stage')
    if not rate(request,'office-recovery-'+action,u.username) or p['attempts']>=5:
        request.session.pop(STATE,None);request.session.pop('pending_office',None)
        return redirect('login')
    p['attempts']+=1
    request.session[STATE]=p
    if action=='verify':
        f=RecoveryCode(request.POST)
        if not f.is_valid() or not hmac.compare_digest(p['digest'],keyed(p['nonce']+':'+f.cleaned_data['code'])):
            f.add_error(None,'Recovery code not accepted. Existing Authenticator unchanged.')
            return page(request,p,f)
        # Consume email challenge and grant only the temporary enrollment stage in this session.
        p.pop('digest')
        p.update(stage='setup',nonce=secrets.token_urlsafe(32),expires=now()+300,attempts=0)
        request.session[STATE]=p
        pending=dict(request.session['pending_office']);pending['expires']=p['expires'];request.session['pending_office']=pending
        request.session.cycle_key()
        return redirect(URL)
    form=NewCode(request.POST)
    if not form.is_valid():return page(request,p,form)
    try:
        with transaction.atomic():
            user=U.objects.select_for_update().get(pk=u.pk)
            if not owner_account(user) or not hmac.compare_digest(request.session['pending_office']['hash'],user.get_session_auth_hash()) or p['expires']<=now() or fingerprint(user)!=p['devices']:
                raise ValueError('stale')
            d=TOTPDevice.objects.create(user=user,name='Office Authenticator recovery',key=new_key(p),confirmed=False)
            if not d.verify_token(form.cleaned_data['otp']):raise ValueError('invalid')
            d.confirmed=True;d.save(update_fields=['confirmed'])
            TOTPDevice.objects.filter(user=user).exclude(pk=d.pk).delete()
            OperationsAudit.objects.create(actor=user,event='office_authenticator_recovered',target=str(d.pk))
    except (ValueError,U.DoesNotExist,DatabaseError):
        form.add_error(None,'New code not accepted or recovery changed. Existing Authenticator remains active.')
        return page(request,p,form)
    request.session.pop(STATE,None);request.session.pop('pending_office',None)
    login(request,user,backend='django.contrib.auth.backends.ModelBackend');otp_login(request,d)
    request.session['office_security_rotated']=True
    return redirect('office')

@require_http_methods(['GET'])
def js(request):
    return HttpResponse((Path(__file__).resolve().parent.parent/'static/office-recovery.js').read_text(),content_type='application/javascript')
