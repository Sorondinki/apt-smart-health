"""Treating-clinician-authored records; no automatic medical recommendations."""
import json,os,uuid
from datetime import timedelta
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives import hashes
from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import HttpResponse,HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from django_otp import login as otp_login
from django_otp.plugins.otp_totp.models import TOTPDevice
from .models import Appointment,ClinicalRecordConsent,EncounterNote,ClinicalOrder,ClinicalResponse,ClinicalAccessEvent,ServiceCredential,Provider,TeamMember,OperationsAudit
from .care import controls,doctor_valid,doctor_ready,patient_for
from .views import office_allowed,rate,OfficeCode,verified_device
from .operations import facility_for,member_for
from .verification import valid,LIMIT

def key():
    return HKDF(algorithm=hashes.SHA256(),length=32,salt=None,info=b'APT Smart Health clinical records v1').derive(settings.SECRET_KEY.encode())
def seal(tag,uid,data):
    nonce=os.urandom(12);aad=f'{tag}:{uid}'.encode()
    return nonce+AESGCM(key()).encrypt(nonce,data,aad)
def open_bytes(tag,uid,data):
    data=bytes(data);return AESGCM(key()).decrypt(data[:12],data[12:],f'{tag}:{uid}'.encode())
def pack(tag,uid,data):
    return seal(tag,uid,json.dumps(data,ensure_ascii=False,separators=(',',':')).encode())
def unpack(tag,row):
    return json.loads(open_bytes(tag,row.uid,row.encrypted))
def page(request,template,**ctx):
    return render(request,template,dict(public=settings.PUBLIC,office_link=office_allowed(request),**ctx))
def log(request,a,action,order=None):
    ClinicalAccessEvent.objects.create(actor=request.user,appointment=a,action=action,order=order)
def record_open():return bool(controls().clinical_records)
def consent(a):
    return ClinicalRecordConsent.objects.filter(appointment=a,granted=True).exists()
def party(request,a):
    if not request.user.is_authenticated or not request.user.is_active or not request.user.is_verified():return None
    if a.patient.user_id==request.user.pk:return 'patient'
    if a.doctor.provider.user_id==request.user.pk and doctor_valid(a.doctor):return 'doctor'
    return None
def can_document(a):
    return record_open() and a.status in ('accepted','completed') and a.starts<=timezone.now()+timedelta(minutes=15) and consent(a)
def appt(uid):return get_object_or_404(Appointment.objects.select_related('patient__user','doctor__provider__user'),uid=uid)
def patient_guard(request):
    return redirect('records_patient_mfa') if patient_for(request) else HttpResponseForbidden('Private clinical access required')
@login_required
@require_http_methods(['GET','POST'])
def patient_mfa(request):
    if not patient_for(request):return HttpResponseForbidden('Patient access required')
    if request.user.is_verified():return redirect('patient_dashboard')
    confirmed=TOTPDevice.objects.filter(user=request.user,confirmed=True).exists()
    pending=TOTPDevice.objects.filter(user=request.user,confirmed=False).first() if not confirmed else None
    if request.method=='POST' and request.POST.get('action')=='enrol':
        if confirmed or not rate(request,'patient-mfa-enrol',request.user.email) or not request.user.check_password(request.POST.get('password','')):return HttpResponseForbidden('Unable to enrol')
        with transaction.atomic():
            if TOTPDevice.objects.filter(user=request.user,confirmed=True).exists():return HttpResponseForbidden('Already enrolled')
            TOTPDevice.objects.filter(user=request.user,confirmed=False).delete()
            TOTPDevice.objects.create(user=request.user,name='Patient authenticator',confirmed=False)
        return redirect('records_patient_mfa')
    f=OfficeCode(request.POST or None)
    if request.method=='POST' and f.is_valid():
        if not rate(request,'patient-otp',request.user.email):return HttpResponseForbidden('Try later')
        device=verified_device(request.user,f.cleaned_data['otp']) if confirmed else None
        if pending and not confirmed:
            with transaction.atomic():
                d=TOTPDevice.objects.select_for_update().filter(pk=pending.pk,user=request.user,confirmed=False).first()
                if d and d.verify_token(f.cleaned_data['otp']):
                    d.confirmed=True;d.save(update_fields=['confirmed']);device=d
        if device:
            otp_login(request,device);return redirect('patient_dashboard')
        f.add_error('otp','Unable to verify code.')
    return page(request,'operations_mfa.html',form=f,confirmed=confirmed,uri=pending.config_url if pending else None)
class NoteForm(forms.Form):
    corrects=forms.ChoiceField(required=False,label='Correct an earlier signed entry (optional)')
    def __init__(self,appointment,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.previous={str(n.pk):n for n in EncounterNote.objects.filter(appointment=appointment).defer('encrypted').order_by('-created')[:100]}
        self.fields['corrects'].choices=[('','New clinical entry')]+[(pk,n.created.strftime('%d %b %Y %H:%M')+' · Entry '+str(n.uid)[:8]) for pk,n in self.previous.items()]
    def clean_corrects(self):
        return self.previous.get(self.cleaned_data['corrects'])
    complaint=forms.CharField(label='Patient-reported concerns',max_length=1500,widget=forms.Textarea(attrs={'rows':3}))
    findings=forms.CharField(label='Clinician findings / observations',max_length=2000,widget=forms.Textarea(attrs={'rows':4}))
    assessment=forms.CharField(label='Clinician assessment',max_length=1500,widget=forms.Textarea(attrs={'rows':3}))
    plan=forms.CharField(label='Clinician-authored care plan / follow-up',max_length=2000,widget=forms.Textarea(attrs={'rows':4}))
    confirmed=forms.BooleanField(label='I authored and reviewed this clinical entry. It will be retained as a signed record; corrections require a new entry.')
class OrderForm(forms.Form):
    specialist=forms.ChoiceField(label='Verified receiving professional')
    requested=forms.CharField(label='Clinician-authored request or referral instructions',max_length=2500,widget=forms.Textarea(attrs={'rows':4}))
    details=forms.CharField(label='Minimum relevant clinical context (optional)',required=False,max_length=1500,widget=forms.Textarea(attrs={'rows':3}))
    confirmed=forms.BooleanField(label='I reviewed this request and selected the appropriate verified service professional.')
    def __init__(self,*args,**kw):
        super().__init__(*args,**kw)
        self.eligible={c.pk:c for c in ServiceCredential.objects.filter(status='verified',licence_expires__gte=timezone.localdate()).select_related('provider__user','user').defer('certificate') if service_valid(c)}
        self.fields['specialist'].choices=[(str(c.pk),f'{c.name} — {c.provider.label} ({c.get_role_display()})') for c in self.eligible.values()]
    def clean_specialist(self):
        c=self.eligible.get(int(self.cleaned_data['specialist']))
        if not c or not service_valid(c):raise forms.ValidationError('Choose a current verified professional.')
        return c
@login_required
@require_http_methods(['GET','POST'])
def encounter(request,uid):
    a=appt(uid);role=party(request,a)
    if not role:
        if a.patient.user_id==request.user.pk:return patient_guard(request)
        if a.doctor.provider.user_id==request.user.pk and doctor_valid(a.doctor):return redirect('doctor_mfa')
        return HttpResponseForbidden('Private clinical access required')
    notice=None;granted=consent(a);editable=role=='doctor' and can_document(a)
    note_form=NoteForm(a) if editable else None;order_form=OrderForm() if editable else None
    if request.method=='POST':
        action=request.POST.get('action')
        if action in ('grant','withdraw') and role=='patient':
            if action=='grant' and (not record_open() or a.status not in ('accepted','completed') or request.POST.get('confirmed')!='yes'):return HttpResponseForbidden('Accepted appointment and explicit permission required')
            with transaction.atomic():
                ClinicalRecordConsent.objects.update_or_create(appointment=a,defaults={'granted':action=='grant'})
                log(request,a,'record_consent_'+action)
            return redirect('records_encounter',uid=a.uid)
        if not editable:return HttpResponseForbidden('Current clinical permission required')
        if not rate(request,'clinical-record-write',request.user.email):return HttpResponseForbidden('Try later')
        if action=='note':
            note_form=NoteForm(a,request.POST)
            if note_form.is_valid():
                with transaction.atomic():
                    a.refresh_from_db()
                    if not can_document(a) or not doctor_valid(a.doctor):return HttpResponseForbidden('Clinical access unavailable')
                    rid=uuid.uuid4()
                    data={k:note_form.cleaned_data[k] for k in ('complaint','findings','assessment','plan')}
                    EncounterNote.objects.create(uid=rid,appointment=a,author=a.doctor,author_label=a.doctor.name,corrects=note_form.cleaned_data['corrects'],encrypted=pack('note',rid,data))
                    log(request,a,'note_correction_signed' if note_form.cleaned_data['corrects'] else 'note_signed')
                return redirect('records_encounter',uid=a.uid)
        elif action=='order':
            order_form=OrderForm(request.POST)
            if order_form.is_valid():
                c=order_form.cleaned_data['specialist']
                with transaction.atomic():
                    a.refresh_from_db();c.refresh_from_db()
                    if not can_document(a) or not doctor_valid(a.doctor) or not service_valid(c):return HttpResponseForbidden('Clinical access unavailable')
                    rid=uuid.uuid4()
                    order=ClinicalOrder.objects.create(uid=rid,appointment=a,author=a.doctor,author_label=a.doctor.name,specialist=c,specialist_label=c.name+' · '+c.provider.label,kind=c.role,encrypted=pack('order',rid,{'requested':order_form.cleaned_data['requested'],'details':order_form.cleaned_data['details']}))
                    log(request,a,'order_created',order)
                return redirect('records_order',uid=order.uid)
        else:return HttpResponseForbidden('Unknown action')
    notes=[(row,unpack('note',row)) for row in EncounterNote.objects.filter(appointment=a).order_by('-created')[:50]]
    orders=ClinicalOrder.objects.filter(appointment=a).order_by('-created')[:50]
    log(request,a,'encounter_viewed')
    access=[{'action':e.action.replace('_',' '),'role':'You' if e.actor_id==a.patient.user_id else 'Treating clinician' if e.actor_id==a.doctor.provider.user_id else 'Assigned professional','timestamp':e.timestamp} for e in ClinicalAccessEvent.objects.filter(appointment=a).order_by('-timestamp')[:30]] if role=='patient' else []
    return page(request,'records_encounter.html',access=access,a=a,role=role,granted=granted,editable=editable,records_open=record_open(),note_form=note_form,order_form=order_form,notes=notes,orders=orders,notice=notice)
def service_account(user):
    p=facility_for(user)
    if p and p.role in ('lab','pharmacy'):return p,p.role
    m=member_for(user)
    if m and m.provider_id and m.role in ('laboratory','pharmacy'):
        return m.provider,'lab' if m.role=='laboratory' else 'pharmacy'
    return None,None
def service_valid(c):
    if not c or c.status!='verified' or c.licence_expires<timezone.localdate() or not c.user.is_active:return False
    p,role=service_account(c.user)
    return bool(p and p.pk==c.provider_id and role==c.role and TOTPDevice.objects.filter(user=c.user,confirmed=True).exists())
class ProfessionalForm(forms.Form):
    name=forms.CharField(label='Registered professional name',max_length=100)
    registration_ref=forms.CharField(label='Professional registration / licence reference',max_length=100)
    licence_expires=forms.DateField(label='Current practising licence expiry',widget=forms.DateInput(attrs={'type':'date'}))
    certificate=forms.FileField(label='Current practising licence PDF (maximum 512 KB)')
    confirmed=forms.BooleanField(label='I am the named licensed professional, and I submit only the required evidence with unnecessary identifiers redacted.')
    def clean_licence_expires(self):
        d=self.cleaned_data['licence_expires']
        if d<timezone.localdate():raise forms.ValidationError('Submit an unexpired practising licence.')
        return d
    def clean_certificate(self):
        f=self.cleaned_data['certificate']
        if f.size>LIMIT:raise forms.ValidationError('Maximum 512 KB per PDF.')
        data=f.read(LIMIT+1)
        if len(data)>LIMIT or not data.startswith(b'%PDF-') or not data.rstrip().endswith(b'%%EOF'):raise forms.ValidationError('Submit a PDF licence.')
        return data
@login_required
@require_http_methods(['GET','POST'])
def professional(request):
    p,role=service_account(request.user)
    if not p:return HttpResponseForbidden('Eligible facility professional account required')
    if not request.user.is_verified():return redirect('operations_mfa')
    existing=ServiceCredential.objects.filter(user=request.user).first()
    if existing and existing.status=='revoked':return HttpResponseForbidden('Contact Office for independent review')
    f=ProfessionalForm(request.POST or None,request.FILES or None)
    if request.method=='POST':
        if not rate(request,'service-licence-submit',request.user.email):return HttpResponseForbidden('Try later')
        if not request.user.check_password(request.POST.get('password','')):f.add_error(None,'Confirm your account password.')
        elif f.is_valid():
            with transaction.atomic():
                if not service_account(request.user)[0]:return HttpResponseForbidden('Facility access unavailable')
                data=f.cleaned_data
                c,_=ServiceCredential.objects.update_or_create(user=request.user,defaults={'provider':p,'role':role,'name':data['name'],'registration_ref':data['registration_ref'],'licence_expires':data['licence_expires'],'certificate':seal('service-licence',request.user.pk,data['certificate']),'status':'pending','verified_at':None,'verified_by':None})
                OperationsAudit.objects.create(actor=request.user,provider=p,event='professional_licence_submitted',target=str(c.pk))
            return redirect('records_professional')
    return page(request,'records_professional.html',provider=p,role=role,credential=existing,form=f)
@require_GET
def review_office(request):
    if not office_allowed(request):return HttpResponseForbidden('Office MFA required')
    return page(request,'records_review.html',credentials=ServiceCredential.objects.select_related('provider','user').defer('certificate').order_by('-submitted')[:100])
@require_GET
def licence_download(request,pk):
    if not office_allowed(request):return HttpResponseForbidden('Office MFA required')
    c=get_object_or_404(ServiceCredential,pk=pk)
    if not c.certificate:return HttpResponse('Evidence expired; request a fresh copy.',status=410)
    data=open_bytes('service-licence',c.user_id,c.certificate)
    r=HttpResponse(data,content_type='application/octet-stream');r['Content-Disposition']=f'attachment; filename="professional-licence-{c.pk}.pdf"'
    OperationsAudit.objects.create(actor=request.user,provider=c.provider,event='professional_licence_access',target=str(c.pk))
    return r
@require_POST
def licence_review(request,pk):
    if not office_allowed(request):return HttpResponseForbidden('Office MFA required')
    with transaction.atomic():
        c=get_object_or_404(ServiceCredential.objects.select_for_update().select_related('provider','user'),pk=pk)
        action=request.POST.get('action')
        if action=='verify' and c.status=='pending' and c.certificate and c.licence_expires>=timezone.localdate() and request.POST.get('confirmed')=='yes':
            p,role=service_account(c.user)
            if not p or p.pk!=c.provider_id or role!=c.role:return HttpResponseForbidden('Facility professional verification unavailable')
            c.status='verified';c.verified_by=request.user;c.verified_at=timezone.now()
        elif action=='revoke':c.status='revoked'
        elif action=='reopen' and c.status=='revoked':c.status='pending';c.verified_at=None;c.verified_by=None
        else:return HttpResponseForbidden('Independent current licence check required')
        c.save(update_fields=['status','verified_by','verified_at'])
        OperationsAudit.objects.create(actor=request.user,provider=c.provider,event='professional_licence_'+action,target=str(c.pk))
    return redirect('records_review')
def order_role(request,o):
    role=party(request,o.appointment)
    if role:return role
    if request.user.is_authenticated and request.user.pk==o.specialist.user_id and request.user.is_verified() and service_valid(o.specialist) and o.status in ('shared','accepted','completed') and o.consent_at:return 'specialist'
    return None
class ResponseForm(forms.Form):
    response=forms.CharField(label='Professional-authored result / fulfilment record',max_length=4500,widget=forms.Textarea(attrs={'rows':6}))
    confirmed=forms.BooleanField(label='I am the assigned verified professional. I have reviewed and signed this record; corrections require a separate signed entry.')
@login_required
@require_GET
def service_inbox(request):
    if not request.user.is_verified():return redirect('operations_mfa')
    c=ServiceCredential.objects.filter(user=request.user).first()
    if not service_valid(c):return HttpResponseForbidden('Independent professional verification required')
    orders=ClinicalOrder.objects.filter(specialist=c,consent_at__isnull=False,status__in=['shared','accepted','completed']).select_related('appointment__doctor','appointment__patient').order_by('-created')[:100]
    return page(request,'records_inbox.html',credential=c,orders=orders)
@login_required
@require_http_methods(['GET','POST'])
def order_detail(request,uid):
    o=get_object_or_404(ClinicalOrder.objects.select_related('appointment__patient__user','appointment__doctor__provider__user','specialist__provider','specialist__user'),uid=uid)
    role=order_role(request,o)
    if not role:
        if o.appointment.patient.user_id==request.user.pk:return patient_guard(request)
        return HttpResponseForbidden('Private clinical order access required')
    response_form=ResponseForm()
    if request.method=='POST':
        action=request.POST.get('action')
        if not rate(request,'clinical-order-action',request.user.email):return HttpResponseForbidden('Try later')
        with transaction.atomic():
            o=get_object_or_404(ClinicalOrder.objects.select_for_update().select_related('appointment__patient__user','appointment__doctor__provider__user','specialist__provider','specialist__user'),pk=o.pk)
            role=order_role(request,o)
            if role=='patient' and action=='share' and o.status=='pending' and o.appointment.status in ('accepted','completed') and record_open() and consent(o.appointment) and request.POST.get('confirmed')=='yes' and service_valid(o.specialist) and doctor_valid(o.author):
                o.status='shared';o.consent_at=timezone.now()
            elif role in ('patient','doctor') and action=='cancel' and o.status in ('pending','shared'):
                o.status='cancelled'
            elif role=='specialist' and action=='accept' and o.status=='shared' and record_open():o.status='accepted'
            elif role=='specialist' and action=='decline' and o.status=='shared':o.status='declined'
            elif role=='specialist' and action in ('complete','correct') and ((action=='complete' and o.status=='accepted') or (action=='correct' and o.status=='completed')) and record_open():
                response_form=ResponseForm(request.POST)
                if response_form.is_valid():
                    rid=uuid.uuid4();ClinicalResponse.objects.create(uid=rid,order=o,author=o.specialist,author_label=o.specialist.name,encrypted=pack('response',rid,{'response':response_form.cleaned_data['response'],'correction':action=='correct'}))
                    o.status='completed'
                else:
                    return page(request,'records_order.html',order=o,role=role,details=unpack('order',o),responses=[(r,unpack('response',r)) for r in o.responses.order_by('created')],response_form=response_form,records_open=record_open())
            else:return HttpResponseForbidden('Order action unavailable')
            o.save(update_fields=['status','consent_at'])
            log(request,o.appointment,'order_'+action,o)
        return redirect('records_order',uid=o.uid) if o.status!='declined' else redirect('records_inbox') if role=='specialist' else redirect('records_encounter',uid=o.appointment.uid)
    log(request,o.appointment,'order_viewed',o)
    return page(request,'records_order.html',order=o,role=role,details=unpack('order',o),responses=[(r,unpack('response',r)) for r in o.responses.order_by('created')],response_form=response_form,records_open=record_open())
def purge_licences():
    return ServiceCredential.objects.filter(submitted__lt=timezone.now()-timedelta(days=90)).exclude(certificate=b'').update(certificate=b'')

@login_required
@require_GET
def history(request):
    from django.core.paginator import Paginator
    from django.db.models import Q
    p=patient_for(request)
    if p:
        if not request.user.is_verified():return redirect('records_patient_mfa')
        qs=Appointment.objects.filter(patient=p)
        role='patient'
    else:
        from .care import doctor_for
        c=doctor_for(request)
        if not doctor_valid(c):return HttpResponseForbidden('Private clinical access required')
        if not request.user.is_verified():return redirect('doctor_mfa')
        qs=Appointment.objects.filter(doctor=c)
        role='doctor'
    qs=qs.filter(Q(status__in=['accepted','completed'])|Q(clinical_notes__isnull=False)|Q(clinical_orders__isnull=False)).distinct().select_related('doctor','patient').order_by('-starts')
    page_obj=Paginator(qs,25).get_page(request.GET.get('page'))
    return page(request,'records_history.html',entries=page_obj,role=role)
