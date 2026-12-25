"""Credential evidence: private, attachment-only, owner-reviewed; no clinical authority delegated."""
from datetime import timedelta
import os
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse, HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_GET
from .models import Provider,ProviderEvidence,ReviewEvent,ClinicalCredential
from .views import office_allowed,rate

REQUIRED={
 'doctor':{'professional':'Professional registration certificate (MDCN)','licence':'Current MDCN annual practising licence','identity':'Identity/name verification evidence (redact unnecessary identifiers)'},
 'hospital':{'facility':'Current health facility operating licence','registration':'Facility establishment / registration certificate (as applicable)','representative':'Authorised representative / medical director evidence'},
 'clinic':{'facility':'Current health facility operating licence','registration':'Facility establishment / registration certificate (as applicable)','representative':'Authorised representative / medical director evidence'},
 'lab':{'facility':'Current facility operating licence from relevant authority','registration':'Professional or facility registration certificate','representative':'Authorised representative evidence'},
 'pharmacy':{'facility':'Current pharmacy premises operating licence','registration':'Relevant professional or facility registration certificate','representative':'Authorised representative evidence'},
 'partner':{'registration':'Business registration evidence','representative':'Authorised representative evidence'}
}
LIMIT=512*1024
def key():
    return HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=b'APT Smart Health provider evidence v1').derive(settings.SECRET_KEY.encode())
def aad(p,kind):return f'health-evidence:{p.pk}:{kind}'.encode()
def encrypt(p,kind,data):
    nonce=os.urandom(12)
    return nonce+AESGCM(key()).encrypt(nonce,data,aad(p,kind))
def decrypt(e):
    data=bytes(e.encrypted)
    return AESGCM(key()).decrypt(data[:12],data[12:],aad(e.provider,e.kind))
def required(p):return REQUIRED.get(p.role,{})
def ready(p):
    docs={d.kind:d for d in ProviderEvidence.objects.filter(provider=p).exclude(encrypted=b'').defer('encrypted')}
    return bool(required(p) and all(k in docs and (k not in ('licence','facility') or docs[k].expires and docs[k].expires>=timezone.localdate()) for k in required(p)))
def valid(p):
    # Once approved, evidence metadata survives controlled attachment retention.
    docs={d.kind:d for d in ProviderEvidence.objects.filter(provider=p).defer('encrypted')}
    return bool(p.status=='approved' and required(p) and all(k in docs and (k not in ('licence','facility') or docs[k].expires and docs[k].expires>=timezone.localdate()) for k in required(p)))
class EvidenceForm(forms.Form):
    issuer=forms.CharField(max_length=100,label='Issuing authority')
    reference=forms.CharField(max_length=100,label='Certificate or licence reference (not NIN or BVN)')
    expires=forms.DateField(required=False,label='Expiry date (if applicable)',widget=forms.DateInput(attrs={'type':'date'}))
    document=forms.FileField(label='Certificate PDF (maximum 512 KB)')
    consent=forms.BooleanField(label='I am authorised to submit this evidence; unnecessary personal details and ALL patient information have been removed.')
    def __init__(self,kind,*args,**kwargs):
        self.kind=kind;super().__init__(*args,**kwargs)
        if kind in ('licence','facility'):self.fields['expires'].required=True
        self.fields['document'].widget.attrs.update(accept='application/pdf,.pdf')
    def clean_expires(self):
        d=self.cleaned_data['expires']
        if d and d<timezone.localdate():raise forms.ValidationError('Submit current evidence.')
        return d
    def clean_document(self):
        f=self.cleaned_data['document']
        if f.size>LIMIT:raise forms.ValidationError('Maximum 512 KB per PDF.')
        data=f.read(LIMIT+1)
        if not data.startswith(b'%PDF-') or not data.rstrip().endswith(b'%%EOF') or len(data)>LIMIT:raise forms.ValidationError('Submit a PDF certificate.')
        return data
def page(request,p,kind=None,form=None):
    docs={e.kind:e for e in ProviderEvidence.objects.filter(provider=p).defer('encrypted')}
    return render(request,'verification.html',dict(public=settings.PUBLIC,office_link=office_allowed(request),provider=p,items=[(k,label,docs.get(k)) for k,label in required(p).items()],kind=kind,label=required(p).get(kind),form=form,ready=ready(p)))
@login_required
@require_GET
def overview(request):
    p=get_object_or_404(Provider,user=request.user)
    if p.status=='revoked':return HttpResponseForbidden('Contact Office')
    return page(request,p)
@login_required
@require_http_methods(['GET','POST'])
def upload(request,kind):
    p=get_object_or_404(Provider,user=request.user)
    if p.status=='revoked' or kind not in required(p):return HttpResponseForbidden('Unavailable')
    f=EvidenceForm(kind,request.POST or None,request.FILES or None)
    if request.method=='POST':
        if not rate(request,'provider-evidence',request.user.email):return HttpResponseForbidden('Try again later')
        if not request.user.check_password(request.POST.get('password','')):f.add_error(None,'Confirm your account password.')
        elif f.is_valid():
            with transaction.atomic():
                p=Provider.objects.select_for_update().get(pk=p.pk)
                if p.status=='revoked':return HttpResponseForbidden('Contact Office')
                data=f.cleaned_data
                ProviderEvidence.objects.update_or_create(provider=p,kind=kind,defaults={'issuer':data['issuer'],'reference':data['reference'],'expires':data['expires'],'encrypted':encrypt(p,kind,data['document'])})
                Provider.objects.filter(pk=p.pk).update(status='pending')
                ClinicalCredential.objects.filter(provider=p).exclude(status='revoked').update(status='pending',verified_by=None,verified_at=None)
                ReviewEvent.objects.create(provider=p,action='evidence_upload')
            return redirect('provider_verification')
    return page(request,p,kind,f)
@require_GET
def download(request,pk):
    if not office_allowed(request):return HttpResponseForbidden('Office MFA required')
    e=get_object_or_404(ProviderEvidence,pk=pk)
    if not e.encrypted:return HttpResponse('Evidence attachment expired; request a fresh copy.',status=410)
    result=HttpResponse(decrypt(e),content_type='application/octet-stream')
    result['Content-Disposition']=f'attachment; filename="certificate-{e.pk}.pdf"'
    result['X-Content-Type-Options']='nosniff'
    ReviewEvent.objects.create(provider=e.provider,reviewer=request.user,action='evidence_access')
    return result
def purge_evidence():
    return ProviderEvidence.objects.filter(submitted__lt=timezone.now()-timedelta(days=90)).exclude(encrypted=b'').update(encrypted=b'')
