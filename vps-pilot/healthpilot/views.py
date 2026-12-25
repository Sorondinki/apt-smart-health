import hashlib
from pathlib import Path
from django import forms
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.decorators import login_required
from django.db import transaction, IntegrityError
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render, redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST
from .models import Invite, Provider, ReviewEvent
User=get_user_model()
class PilotHeaders:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request):
        # Loopback direct only; reject any forwarded/proxied request (including future accidental reverse proxy).
        if request.META.get('REMOTE_ADDR') not in ('127.0.0.1','::1') or any(k in request.META for k in ('HTTP_X_FORWARDED_FOR','HTTP_FORWARDED','HTTP_X_FORWARDED_HOST','HTTP_X_FORWARDED_PROTO','HTTP_X_REAL_IP')):
            return HttpResponseForbidden('Private local pilot only.')
        response=self.get_response(request)
        response['Cache-Control']='no-store'; response['Content-Security-Policy']="default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; form-action 'self'"; response['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
        return response
class RegistrationForm(UserCreationForm):
    username=forms.EmailField(label='Invited test email',max_length=150)
    code=forms.CharField(label='One-time invitation code',max_length=128,widget=forms.PasswordInput)
    label=forms.CharField(label='Fictional practice or facility name',max_length=80)
    class Meta(UserCreationForm.Meta): model=User; fields=('username',)
    def clean_username(self):
        email=self.cleaned_data['username'].strip().lower()
        if not email.endswith('@example.invalid'): raise forms.ValidationError('Only fictional @example.invalid addresses may be used in this pilot.')
        return email
    def clean_label(self):
        label=self.cleaned_data['label'].strip()
        if not label.lower().startswith('test '): raise forms.ValidationError('Start the fictional name with Test.')
        return label
@require_http_methods(['GET','POST'])
def register(request):
    if request.user.is_authenticated: return redirect('workspace')
    form=RegistrationForm(request.POST or None)
    if request.method=='POST' and form.is_valid():
        email=form.cleaned_data['username']; digest=hashlib.sha256(form.cleaned_data['code'].encode()).hexdigest()
        try:
            with transaction.atomic():
                invite=Invite.objects.filter(email=email,digest=digest,used=False,expires__gt=timezone.now()).first()
                if not invite: raise ValueError('Invalid invitation')
                if Invite.objects.filter(pk=invite.pk,used=False,expires__gt=timezone.now()).update(used=True)!=1: raise ValueError('Invalid invitation')
                user=form.save(commit=False); user.email=email; user.is_staff=False; user.is_superuser=False; user.save()
                provider=Provider.objects.create(user=user,role=invite.role,label=form.cleaned_data['label']); ReviewEvent.objects.create(provider=provider,action='registered')
            login(request,user); return redirect('workspace')
        except (ValueError,IntegrityError): form.add_error(None,'Unable to activate that invitation.')
    return render(request,'screen.html',{'title':'Activate your provider pilot account','form':form,'action':'Activate test account'})
@require_http_methods(['GET','POST'])
def signin(request):
    if request.user.is_authenticated: return redirect('workspace')
    form=AuthenticationForm(request,data=request.POST or None)
    if request.method=='POST' and form.is_valid():
        user=form.get_user()
        if Provider.objects.filter(user=user).exclude(status='revoked').exists():
            login(request,user); return redirect('workspace')
        form.add_error(None,'Unable to sign in.')
    return render(request,'screen.html',{'title':'Provider sign in','form':form,'action':'Sign in'})
@require_http_methods(['GET'])
@login_required
def workspace(request):
    provider=Provider.objects.filter(user=request.user).exclude(status='revoked').first()
    if not provider: logout(request); return HttpResponseForbidden('Access not available.')
    return render(request,'screen.html',{'title':'Your provider workspace','provider':provider})
@require_POST
def signout(request): logout(request); return redirect('home')
def home(request): return render(request,'screen.html',{'title':'Connected care. Secure beginnings.'})
def health(request):
    from django.db import connection
    with connection.cursor() as c: c.execute('SELECT 1'); c.fetchone()
    return HttpResponse('APT HEALTH PILOT OK',content_type='text/plain')
def css(request): return HttpResponse((Path(__file__).resolve().parent.parent/'static/health.css').read_text(),content_type='text/css')
