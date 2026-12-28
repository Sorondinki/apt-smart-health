"""Medical accounts receivable: only authorised billing scope, no payment gateway."""
from decimal import Decimal
from datetime import timedelta
from django.utils import timezone
from django import forms
from django.db import IntegrityError,transaction
from django.db.models import Q,Sum
from django.core.paginator import Paginator
from django.contrib.auth.decorators import login_required
from django.http import HttpResponseForbidden
from django.shortcuts import render,redirect,get_object_or_404
from django.views.decorators.http import require_GET,require_http_methods,require_POST
from .models import Provider,PatientProfile,Appointment,ClinicalOrder,OperationsAudit,MedicalInvoice,MedicalInvoiceLine,MedicalReceipt,MedicalBillingConsent
from .finance_models import SERVICE_CATEGORIES,PAYMENT_METHODS
from .operations import member_for
from .verification import valid
from .identity import profile_complete
from .care import doctor_valid,doctor_for
from .records import service_valid
from .views import owner_account,rate
from django.conf import settings

CENT=Decimal(100)
MAX_UNIT=Decimal('10000000.00')
MAX_TOTAL=Decimal('100000000.00')
FACILITY_ROLES=('hospital','clinic','lab','pharmacy')
BILLING_ROLES=('facility_admin','finance')

def provider_allowed(p):
    return bool(p and p.user.is_active and p.status=='approved' and p.profile_verified and profile_complete(p) and valid(p))

def billing_scope(user):
    if not user.is_authenticated or not user.is_active or owner_account(user) or user.is_staff or user.is_superuser:return None
    m=member_for(user)
    if m:
        p=m.provider
        return p if m.role in BILLING_ROLES and p and p.role in FACILITY_ROLES and provider_allowed(p) else None
    p=Provider.objects.filter(user=user,role__in=(*FACILITY_ROLES,'doctor')).select_related('user').first()
    if not provider_allowed(p):return None
    if p.role=='doctor' and not doctor_valid(getattr(p,'clinicalcredential',None)):return None
    return p

def denied():
    return HttpResponseForbidden('Authorised medical billing account required')

def billing_mfa(p):
    return redirect('doctor_mfa' if p.role=='doctor' else 'operations_mfa')

def appointments(p):
    qs=Appointment.objects.filter(status__in=['accepted','completed'],medical_billing_consents__provider=p,medical_billing_consents__granted=True)
    if p.role in ('hospital','clinic'):
        return qs.filter(facility=p,facility_consent_at__isnull=False)
    if p.role=='doctor':
        return qs.filter(facility__isnull=True,doctor__provider=p)
    return qs.none()

def orders(p):
    if p.role not in ('lab','pharmacy'):return ClinicalOrder.objects.none()
    from django.utils import timezone
    return ClinicalOrder.objects.filter(medical_billing_consents__provider=p,medical_billing_consents__granted=True,specialist__provider=p,specialist__role=p.role,kind=p.role,status__in=['accepted','completed'],consent_at__isnull=False,specialist__status='verified',specialist__licence_expires__gte=timezone.localdate(),specialist__user__is_active=True)

def source_for(p,kind,uid,lock=False):
    if kind=='appointment':
        q=appointments(p)
        if lock:q=q.select_for_update()
        a=get_object_or_404(q.select_related('patient'),uid=uid)
        categories=('appointment','consultation','administration')
        if p.role in ('hospital','clinic'):
            categories+=('ward','facility_lab','facility_pharmacy')
        return a,a.patient,{'appointment':a},categories
    if kind=='order':
        q=orders(p)
        if lock:q=q.select_for_update()
        o=get_object_or_404(q.select_related('appointment__patient','specialist__provider__user','specialist__user'),uid=uid)
        if not service_valid(o.specialist):raise forms.ValidationError('Current verified specialist required')
        return o,o.appointment.patient,{'order':o},(('laboratory' if p.role=='lab' else 'pharmacy'),'administration')
    from django.http import Http404
    raise Http404

def money(k):return f'₦{Decimal(k)/CENT:,.2f}'
def amounts(invoice):
    paid=invoice.receipts.aggregate(value=Sum('amount_kobo'))['value'] or 0
    balance=0 if invoice.status=='void' else invoice.total_kobo-paid
    return paid,balance

def decorate(invoice):
    paid,balance=amounts(invoice)
    invoice.total_display=money(invoice.total_kobo)
    invoice.paid_display=money(paid)
    invoice.balance_display=money(balance)
    invoice.balance_kobo=balance
    invoice.paid_kobo=paid
    invoice.state_label='Void' if invoice.status=='void' else 'Paid in full' if balance==0 else 'Partly paid' if paid else 'Unpaid'
    return invoice

def ctx(request,**kw):
    return dict(public=settings.PUBLIC,office_link=False,**kw)

def audit(request,p,invoice,action):
    OperationsAudit.objects.create(actor=request.user,provider=p,event='medical_invoice_'+action,target=str(invoice.uid))

class Lines(forms.Form):
    """One item per permitted category, avoiding formset field-count limits."""
    def __init__(self,*args,categories=(),**kwargs):
        super().__init__(*args,**kwargs)
        self.categories=categories
        self.rows=[]
        for value,label in SERVICE_CATEGORIES:
            if value in categories:
                self.fields['qty_'+value]=forms.IntegerField(min_value=1,max_value=100,required=False,label=label+' · quantity')
                self.fields['unit_'+value]=forms.DecimalField(min_value=Decimal('.01'),max_value=MAX_UNIT,decimal_places=2,required=False,label=label+' · unit amount (NGN)')
    def clean(self):
        data=super().clean()
        for key in self.data:
            if key.startswith(('qty_','unit_')) and key not in self.fields:
                raise forms.ValidationError('A submitted service category is outside this billing scope.')
        for category in self.categories:
            qty,amount=data.get('qty_'+category),data.get('unit_'+category)
            if qty is None and amount is None:continue
            if qty is None or amount is None:
                self.add_error('qty_'+category,'Complete both quantity and unit amount.')
            else:self.rows.append({'category':category,'quantity':qty,'unit':amount})
        if not self.rows and not self.errors:
            raise forms.ValidationError('Enter at least one service item.')
        return data

class IssueForm(forms.Form):
    confirmed=forms.BooleanField(label='I confirm that all charges are for services actually supplied by this practice and authorised for this consented care source. No item duplicates another bill, including an independent provider or external referral. Facility laboratory, pharmacy and ward charges are only for internal services actually provided.')

class ReceiptForm(forms.Form):
    amount=forms.DecimalField(min_value=Decimal('.01'),max_value=MAX_TOTAL,decimal_places=2,label='Actual received amount (NGN)')
    reference=forms.RegexField(regex=r'^[a-zA-Z0-9][a-zA-Z0-9._/-]{0,79}$',max_length=80,label='Unique receipt / transaction reference (not an account number)')
    method=forms.ChoiceField(choices=PAYMENT_METHODS,label='Verified payment method')
    confirmed=forms.BooleanField(label='I independently verified this actual payment was received by the practice. This only records a receipt; no money is moved.')
    def clean_reference(self):return self.cleaned_data['reference'].strip().casefold()

class VoidForm(forms.Form):
    confirmed=forms.BooleanField(label='I confirm this unpaid invoice should be voided. The original invoice and audit record will be retained.')

@login_required
@require_GET
def dashboard(request):
    p=billing_scope(request.user)
    if not p:return denied()
    if not request.user.is_verified():return billing_mfa(p)
    all_invoices=MedicalInvoice.objects.filter(provider=p).select_related('patient').order_by('-created')
    page=Paginator(all_invoices,25).get_page(request.GET.get('page',1))
    for i in page:decorate(i)
    appointment_rows=appointments(p).exclude(medical_invoices__provider=p,medical_invoices__status='issued').select_related('patient').order_by('-starts')[:30]
    order_candidates=orders(p).exclude(medical_invoices__provider=p,medical_invoices__status='issued').select_related('appointment__patient','specialist__provider__user','specialist__user').order_by('-created')[:60]
    order_rows=[o for o in order_candidates if service_valid(o.specialist)][:30]
    totals=all_invoices.filter(status='issued').aggregate(v=Sum('total_kobo'))['v'] or 0
    received=MedicalReceipt.objects.filter(provider=p).aggregate(v=Sum('amount_kobo'))['v'] or 0
    recent=MedicalReceipt.objects.filter(provider=p,recorded_at__gte=timezone.now()-timedelta(days=30)).aggregate(v=Sum('amount_kobo'))['v'] or 0
    return render(request,'finance_dashboard.html',ctx(request,provider=p,page=page,appointments=appointment_rows,orders=order_rows,issued=money(totals),received=money(received),outstanding=money(totals-received),recent=money(recent)))

@login_required
@require_http_methods(['GET','POST'])
def issue(request,kind,uid):
    p=billing_scope(request.user)
    if not p:return denied()
    if not request.user.is_verified():return billing_mfa(p)
    try:source,patient,binding,categories=source_for(p,kind,uid)
    except forms.ValidationError:return HttpResponseForbidden('Current verified specialist required')
    existing=MedicalInvoice.objects.filter(provider=p,status='issued',**binding).first()
    if existing:return redirect('medical_invoice',uid=existing.uid)
    f=IssueForm(request.POST or None)
    lines=Lines(request.POST or None,categories=categories)
    notice=None
    if request.method=='POST' and not rate(request,'medical-billing-issue',request.user.email):return HttpResponseForbidden('Try later')
    if request.method=='POST' and f.is_valid() and lines.is_valid():
        rows=lines.rows
        total=sum(int(row['unit']*CENT)*row['quantity'] for row in rows)
        if not 0<total<=int(MAX_TOTAL*CENT):
            notice='Invoice total is outside the permitted range.'
        else:
            try:
                with transaction.atomic():
                    p=billing_scope(request.user)
                    if not p:return denied()
                    source,patient,binding,categories=source_for(p,kind,uid,lock=True)
                    existing=MedicalInvoice.objects.filter(provider=p,status='issued',**binding).first()
                    if existing:return redirect('medical_invoice',uid=existing.uid)
                    if any(row['category'] not in categories for row in rows):return denied()
                    invoice=MedicalInvoice.objects.create(provider=p,patient=patient,total_kobo=total,issued_by=request.user,**binding)
                    MedicalInvoiceLine.objects.bulk_create([MedicalInvoiceLine(invoice=invoice,category=row['category'],quantity=row['quantity'],unit_kobo=int(row['unit']*CENT)) for row in rows])
                    audit(request,p,invoice,'issued')
                    return redirect('medical_invoice',uid=invoice.uid)
            except forms.ValidationError:return denied()
            except IntegrityError:
                notice='An invoice may already exist. Refresh the page and review your invoices.'
    return render(request,'finance_issue.html',ctx(request,provider=p,patient=patient,kind=kind,source=source,form=f,lines=lines,notice=notice))

def detail_context(request,invoice,patient_view=False,form=None,notice=None):
    decorate(invoice)
    lines=invoice.lines.all()
    for l in lines:l.unit_display=money(l.unit_kobo);l.total_display=money(l.total_kobo)
    receipts=invoice.receipts.order_by('recorded_at','pk')
    for r in receipts:r.amount_display=money(r.amount_kobo)
    return ctx(request,invoice=invoice,lines=lines,receipts=receipts,patient_view=patient_view,form=form,void_form=VoidForm(),notice=notice)

@login_required
@require_GET
def detail(request,uid):
    p=billing_scope(request.user)
    if not p:return denied()
    if not request.user.is_verified():return billing_mfa(p)
    invoice=get_object_or_404(MedicalInvoice.objects.select_related('provider','patient'),provider=p,uid=uid)
    if request.GET.get('print')=='1':return render(request,'finance_print.html',detail_context(request,invoice))
    return render(request,'finance_detail.html',detail_context(request,invoice,form=ReceiptForm()))

@login_required
@require_POST
def receive(request,uid):
    p=billing_scope(request.user)
    if not p:return denied()
    if not request.user.is_verified():return billing_mfa(p)
    invoice=get_object_or_404(MedicalInvoice.objects.select_related('provider','patient'),provider=p,uid=uid)
    if not rate(request,'medical-billing-receipt',request.user.email):return HttpResponseForbidden('Try later')
    f=ReceiptForm(request.POST)
    if f.is_valid():
        try:
            with transaction.atomic():
                p=billing_scope(request.user)
                if not p:return denied()
                invoice=get_object_or_404(MedicalInvoice.objects.select_for_update().select_related('patient','provider'),provider=p,uid=uid)
                d=f.cleaned_data
                amount=int(d['amount']*CENT)
                ref=d['reference']
                previous=MedicalReceipt.objects.filter(provider=p,reference=ref).first()
                if previous:
                    if previous.invoice_id==invoice.pk and previous.amount_kobo==amount and previous.method==d['method']:
                        return redirect('medical_invoice',uid=invoice.uid)
                    f.add_error('reference','This reference has already been used for a different receipt.')
                elif invoice.status!='issued':f.add_error(None,'A void invoice cannot receive payments.')
                elif amount>amounts(invoice)[1]:f.add_error('amount','Amount exceeds the outstanding balance.')
                else:
                    MedicalReceipt.objects.create(provider=p,invoice=invoice,amount_kobo=amount,method=d['method'],reference=ref,recorded_by=request.user)
                    audit(request,p,invoice,'receipt')
                    return redirect('medical_invoice',uid=invoice.uid)
        except IntegrityError:f.add_error('reference','Reference already recorded. Refresh and check the receipt history.')
    return render(request,'finance_detail.html',detail_context(request,invoice,form=f))

@login_required
@require_POST
def void(request,uid):
    p=billing_scope(request.user)
    if not p:return denied()
    if not request.user.is_verified():return billing_mfa(p)
    if not rate(request,'medical-billing-void',request.user.email):return HttpResponseForbidden('Try later')
    with transaction.atomic():
        p=billing_scope(request.user)
        if not p:return denied()
        invoice=get_object_or_404(MedicalInvoice.objects.select_for_update(),provider=p,uid=uid)
        f=VoidForm(request.POST)
        if not f.is_valid() or invoice.status!='issued' or invoice.receipts.exists():
            return HttpResponseForbidden('Only an unpaid, non-void invoice may be voided with confirmation.')
        from django.utils import timezone
        invoice.status='void';invoice.void_at=timezone.now();invoice.void_by=request.user
        invoice.save(update_fields=['status','void_at','void_by']);audit(request,p,invoice,'voided')
    return redirect('medical_invoice',uid=invoice.uid)

def patient_profile(request):
    return PatientProfile.objects.filter(user=request.user).first() if request.user.is_authenticated and request.user.is_active and not request.user.is_staff and not request.user.is_superuser else None

@login_required
@require_GET
def patient_billing(request):
    p=patient_profile(request)
    if not p:return HttpResponseForbidden('Patient access required')
    if not request.user.is_verified():return redirect('records_patient_mfa')
    page=Paginator(MedicalInvoice.objects.filter(patient=p).select_related('provider').order_by('-created'),25).get_page(request.GET.get('page',1))
    for invoice in page:decorate(invoice)
    return render(request,'finance_patient.html',ctx(request,page=page,sources=patient_sources(p)))

@login_required
@require_GET
def patient_detail(request,uid):
    p=patient_profile(request)
    if not p:return HttpResponseForbidden('Patient access required')
    if not request.user.is_verified():return redirect('records_patient_mfa')
    invoice=get_object_or_404(MedicalInvoice.objects.select_related('provider','patient'),patient=p,uid=uid)
    if request.GET.get('print')=='1':return render(request,'finance_print.html',detail_context(request,invoice,patient_view=True))
    return render(request,'finance_detail.html',detail_context(request,invoice,patient_view=True))

def patient_sources(patient):
    # The consent grant is independent of reception consent or clinical orders.
    # Only existing accepted/completed, already-authorised care sources are offered.
    result=[]
    arows=Appointment.objects.filter(patient=patient,status__in=['accepted','completed']).select_related('facility__user','doctor__provider__user').order_by('-starts')[:80]
    for a in arows:
        p=a.facility if a.facility_id else a.doctor.provider
        if a.facility_id and not a.facility_consent_at:continue
        if not provider_allowed(p) or (p.role=='doctor' and not doctor_valid(a.doctor)):continue
        consent=MedicalBillingConsent.objects.filter(appointment=a,provider=p,patient=patient).first()
        result.append(dict(kind='appointment',uid=a.uid,provider=p,date=a.starts,label='Appointment billing',granted=bool(consent and consent.granted)))
    orows=ClinicalOrder.objects.filter(appointment__patient=patient,consent_at__isnull=False,status__in=['accepted','completed']).select_related('specialist__provider__user','specialist__user').order_by('-created')[:80]
    for o in orows:
        p=o.specialist.provider
        if not provider_allowed(p) or not service_valid(o.specialist):continue
        consent=MedicalBillingConsent.objects.filter(order=o,provider=p,patient=patient).first()
        result.append(dict(kind='order',uid=o.uid,provider=p,date=o.created,label='Laboratory billing' if o.kind=='lab' else 'Pharmacy billing',granted=bool(consent and consent.granted)))
    listed={(row['kind'],row['uid']) for row in result}
    prior=MedicalBillingConsent.objects.filter(patient=patient,granted=True).select_related('appointment','order','provider').order_by('-changed')[:80]
    for c in prior:
        kind='appointment' if c.appointment_id else 'order'
        source=c.appointment if c.appointment_id else c.order
        if (kind,source.uid) not in listed:
            result.append(dict(kind=kind,uid=source.uid,provider=c.provider,date=c.changed,label='Previously authorised billing',granted=True,withdraw_only=True))
    return result

@login_required
@require_POST
def consent(request,kind,uid):
    patient=patient_profile(request)
    if not patient:return HttpResponseForbidden('Patient access required')
    if not request.user.is_verified():return redirect('records_patient_mfa')
    if not rate(request,'medical-billing-consent',request.user.email):return HttpResponseForbidden('Try later')
    action=request.POST.get('action')
    if action not in ('grant','withdraw') or request.POST.get('confirmed')!='yes':return HttpResponseForbidden('Explicit billing consent choice required')
    with transaction.atomic():
        if kind=='appointment':
            a=get_object_or_404(Appointment.objects.select_for_update().select_related('facility__user','doctor__provider__user'),uid=uid,patient=patient)
            p=a.facility if a.facility_id else a.doctor.provider
            binding={'appointment':a}
            allowed=a.status in ('accepted','completed') and (bool(a.facility_consent_at and p.role in ('hospital','clinic')) if a.facility_id else doctor_valid(a.doctor)) and provider_allowed(p)
        elif kind=='order':
            o=get_object_or_404(ClinicalOrder.objects.select_for_update().select_related('specialist__provider__user','specialist__user'),uid=uid,appointment__patient=patient)
            p=o.specialist.provider
            binding={'order':o}
            allowed=bool(o.status in ('accepted','completed') and o.consent_at and service_valid(o.specialist) and provider_allowed(p))
        else:return HttpResponseForbidden('Unknown billing source')
        if action=='grant' and not allowed:return HttpResponseForbidden('An authorised care source is required')
        c=MedicalBillingConsent.objects.filter(patient=patient,provider=p,**binding).first()
        if action=='withdraw' and not c:return HttpResponseForbidden('No billing consent exists')
        c,_=MedicalBillingConsent.objects.update_or_create(patient=patient,provider=p,**binding,defaults={'granted':action=='grant'})
        OperationsAudit.objects.create(actor=request.user,provider=p,event='medical_billing_consent_'+action,target=str(c.pk))
    return redirect('medical_patient_billing')

@require_GET
def print_css(request):
    from pathlib import Path
    from django.http import HttpResponse
    return HttpResponse((Path(__file__).resolve().parent.parent/'static/finance-print.css').read_text(),content_type='text/css')
