"""Role-specific B2B service plans; manual, independently verified payment ledger."""
from datetime import timedelta
from decimal import Decimal
import uuid
from django import forms
from django.db import transaction,IntegrityError
from django.db.models import Sum
from django.contrib.auth.decorators import login_required
from django.shortcuts import render,redirect,get_object_or_404
from django.http import HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .models import SponsoredPlacement,Provider,HealthPlan,HealthQuote,HealthSubscription,OperationsAudit,TeamMember,TeamInvitation,FacilityClinicianLink,Appointment,ClinicalOrder,ROLES,PLAN_SEGMENTS
from .views import office_allowed,rate
from .verification import valid
from .identity import ProfileForm,identity_kwargs,profile_complete,title,kind,plan_segment
CENT=Decimal(100)
MONEY_MAX=Decimal('1000000000.00')
def money(k):
    return 'Quote on request' if k is None else f'₦{Decimal(k)/CENT:,.2f}'
def ctx(request,**kw):
    from django.conf import settings
    return dict(public=settings.PUBLIC,office_link=office_allowed(request),**kw)
def provider_for(request):
    if not request.user.is_authenticated:return None
    return Provider.objects.filter(user=request.user).exclude(status='revoked').first()
def active_subscription(p):
    return HealthSubscription.objects.filter(provider=p,begins__lte=timezone.now(),ends__gt=timezone.now()).select_related('quote','plan').order_by('-begins').first()
def trial_end(p):
    return p.trial_started+timedelta(days=14) if p.trial_started else None
def trial_active(p,now=None):
    now=now or timezone.now()
    return bool(p.trial_started and p.trial_started<=now<trial_end(p) and valid(p) and p.profile_verified and profile_complete(p) and p.user.is_active)
def commercial_limits(p,dimension):
    """No limits before commercial activation; never restrict existing care."""
    if trial_active(p) and not active_subscription(p):
        plan=HealthPlan.objects.filter(segment=plan_segment(p),level='starter').first()
        return (plan.staff_limit if dimension=='staff' else plan.clinician_limit) if plan else 0
    if p.trial_started and not active_subscription(p):return 0
    if not HealthSubscription.objects.filter(provider=p).exists():
        return 0 if HealthPlan.objects.filter(segment=plan_segment(p),published=True).exists() else None
    sub=active_subscription(p)
    if not sub:return 0
    return sub.quote.staff_limit if dimension=='staff' else sub.quote.clinician_limit
def staff_available(p,exclude_email=None):
    limit=commercial_limits(p,'staff')
    if limit is None:return True
    members=TeamMember.objects.filter(provider=p,status='active').count()
    invite=TeamInvitation.objects.filter(provider=p,state='pending',expires__gt=timezone.now())
    if exclude_email:invite=invite.exclude(email=exclude_email)
    return members+invite.count()<limit
def clinician_available(p):
    limit=commercial_limits(p,'clinician')
    if limit is None:return True
    return FacilityClinicianLink.objects.filter(provider=p,status__in=['active','invited']).count()<limit
def audit(request,p,event,target):
    OperationsAudit.objects.create(actor=request.user,provider=p,event=event,target=str(target))
def cards(role=None):
    qs=HealthPlan.objects.all()
    if role in dict(PLAN_SEGMENTS):qs=qs.filter(segment=role)
    out=[]
    levels={'starter':0,'professional':1,'enterprise':2}
    for p in sorted(qs,key=lambda p:(list(dict(PLAN_SEGMENTS)).index(p.segment),levels[p.level])):
        p.price_display=money(p.price_kobo if p.published else None)
        out.append(p)
    return out
@require_GET
def public_plans(request):
    role=request.GET.get('role','hospital')
    if role not in dict(PLAN_SEGMENTS):role='hospital'
    return render(request,'health_plans.html',ctx(request,plans=cards(role),role=role,roles=PLAN_SEGMENTS,role_label=dict(PLAN_SEGMENTS)[role]))
@login_required
@require_http_methods(['GET','POST'])
def profile(request):
    p=provider_for(request)
    if not p:return HttpResponseForbidden('Provider account required')
    f=ProfileForm(p,request.POST or None)
    if request.method=='POST':
        if p.profile_verified:
            return render(request,'provider_profile.html',ctx(request,provider=p,form=None,notice='The verified profile cannot be changed here. Contact Office for a fresh independent review.',designation=title(p),category=kind(p)))
        if f.is_valid():
            with transaction.atomic():
                if Provider.objects.filter(pk=p.pk,profile_verified=False).exclude(status='revoked').update(**identity_kwargs(f.cleaned_data))!=1:return HttpResponseForbidden('Profile changed; refresh.')
                audit(request,p,'provider_profile_updated',p.pk)
            return redirect('workspace')
    return render(request,'provider_profile.html',ctx(request,provider=p,form=f if not p.profile_verified else None,designation=title(p),category=kind(p)))
class RequestForm(forms.Form):
    plan=forms.ChoiceField(label='Subscription package')
    months=forms.ChoiceField(choices=[('1','30 days'),('3','90 days'),('12','360 days')],label='Subscription term')
    def __init__(self,p,*args,**kw):
        super().__init__(*args,**kw);self.plans={str(x.pk):x for x in cards(plan_segment(p))}
        self.fields['plan'].choices=[(str(x.pk),f'{x.name} · {x.price_display} / 30 days' if x.price_kobo and x.published else f'{x.name} · Quote on request') for x in self.plans.values()]
    def clean_plan(self):return self.plans[self.cleaned_data['plan']]
@login_required
@require_http_methods(['GET','POST'])
def billing(request):
    p=provider_for(request)
    if not p:return HttpResponseForbidden('Provider account required')
    form=RequestForm(p,request.POST or None,initial={'plan':request.GET.get('plan','')})
    notice=None
    if request.method=='POST':
        if not valid(p) or not profile_complete(p) or not p.profile_verified:return HttpResponseForbidden('Verified representative and provider profile required')
        if not rate(request,'health-quote',request.user.email):return HttpResponseForbidden('Try later')
        if form.is_valid():
            with transaction.atomic():
                plan=HealthPlan.objects.select_for_update().get(pk=form.cleaned_data['plan'].pk,segment=plan_segment(p))
                months=int(form.cleaned_data['months'])
                if HealthQuote.objects.filter(provider=p,status__in=['requested','quoted','accepted']).exists():notice='Finish or cancel the previous quote first.'
                else:
                    price=plan.price_kobo*months if plan.published and plan.price_kobo is not None else None
                    q=HealthQuote.objects.create(uid=uuid.uuid4(),provider=p,plan=plan,plan_label=plan.name,staff_limit=plan.staff_limit,clinician_limit=plan.clinician_limit,workload_guideline=plan.workload_guideline,months=months,amount_kobo=price,status='quoted' if price else 'requested')
                    audit(request,p,'subscription_quote_requested',q.pk)
                    return redirect('health_billing')
    qs=HealthQuote.objects.filter(provider=p).order_by('-created')[:50]
    for q in qs:q.amount_display=money(q.amount_kobo)
    sub=active_subscription(p)
    since=timezone.now()-timedelta(days=30)
    recent=0
    if p.role=='doctor':recent=Appointment.objects.filter(doctor__provider=p,created__gte=since).count()
    elif p.role in ('hospital','clinic'):recent=Appointment.objects.filter(facility=p,created__gte=since).count()
    elif p.role in ('lab','pharmacy'):recent=ClinicalOrder.objects.filter(specialist__provider=p,consent_at__isnull=False,created__gte=since).count()
    usage={'staff':TeamMember.objects.filter(provider=p,status='active').count(),'clinicians':FacilityClinicianLink.objects.filter(provider=p,status='active').count(),'activity':recent}
    return render(request,'health_billing.html',ctx(request,provider=p,plans=cards(plan_segment(p)),form=form,quotes=qs,subscription=sub,trial_end=trial_end(p),trial_active=trial_active(p),usage=usage,verified=valid(p) and profile_complete(p) and p.profile_verified,notice=notice))
@require_POST
@login_required
def quote_action(request,uid):
    p=provider_for(request)
    if not p:return HttpResponseForbidden('Provider account required')
    with transaction.atomic():
        q=get_object_or_404(HealthQuote.objects.select_for_update(),uid=uid,provider=p)
        action=request.POST.get('action')
        if action=='accept' and q.status=='quoted' and q.amount_kobo and valid(p) and profile_complete(p) and p.profile_verified and request.POST.get('confirmed')=='yes':
            q.status='accepted'
        elif action=='cancel' and q.status in ('requested','quoted','accepted'):
            q.status='cancelled'
        else:return HttpResponseForbidden('Action unavailable')
        q.save(update_fields=['status']);audit(request,p,'subscription_quote_'+action,q.pk)
    return redirect('health_billing')
class PriceForm(forms.Form):
    price=forms.DecimalField(label='NGN fee per 30 days',min_value=Decimal('0.01'),max_value=MONEY_MAX,decimal_places=2,required=False)
    staff_limit=forms.IntegerField(min_value=0,max_value=10000,label='Additional staff account limit')
    clinician_limit=forms.IntegerField(min_value=0,max_value=10000,label='Facility clinician affiliation limit')
    workload_guideline=forms.IntegerField(min_value=0,max_value=1000000,label='Monthly planning workload (not clinical access limit)')
    published=forms.BooleanField(label='Publish rate and require a paid subscription after any free trial for new administrative team and clinician-affiliation capacity in this category',required=False)
    def clean(self):
        data=super().clean()
        if data.get('published') and not data.get('price'):self.add_error('price','Enter an approved price before publishing.')
        return data
@require_GET
def office(request):
    if not office_allowed(request):return HttpResponseForbidden('MD Office MFA required')
    role=request.GET.get('role','hospital')
    if role not in dict(PLAN_SEGMENTS):role='hospital'
    quotes=HealthQuote.objects.filter(plan__segment=role).select_related('provider','plan').order_by('-created')[:100]
    for q in quotes:q.amount_display=money(q.amount_kobo)
    m=timezone.localtime().replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    revenue=HealthQuote.objects.filter(status='paid',paid_at__gte=m).aggregate(v=Sum('amount_kobo'))['v'] or 0
    return render(request,'health_commercial_office.html',ctx(request,plans=cards(role),quotes=quotes,role=role,roles=PLAN_SEGMENTS,revenue=money(revenue),active_count=HealthSubscription.objects.filter(begins__lte=timezone.now(),ends__gt=timezone.now()).count()))
@require_http_methods(['GET','POST'])
def price(request,pk):
    if not office_allowed(request):return HttpResponseForbidden('MD Office MFA required')
    p=get_object_or_404(HealthPlan,pk=pk)
    if request.method=='POST':
        f=PriceForm(request.POST)
        if f.is_valid():
            data=f.cleaned_data
            with transaction.atomic():
                HealthPlan.objects.filter(pk=pk).update(price_kobo=int(data['price']*CENT) if data['price'] is not None else None,staff_limit=data['staff_limit'],clinician_limit=data['clinician_limit'],workload_guideline=data['workload_guideline'],published=data['published'],updated=timezone.now())
                audit(request,None,'health_plan_configured',p.pk)
            return redirect('health_commercial_office')
    else:f=PriceForm(initial={'price':Decimal(p.price_kobo)/CENT if p.price_kobo is not None else None,'staff_limit':p.staff_limit,'clinician_limit':p.clinician_limit,'workload_guideline':p.workload_guideline,'published':p.published})
    return render(request,'care_form.html',ctx(request,title='Set plan rate · '+p.name,form=f,button='Save approved plan configuration',notice='No payment is collected automatically. Existing accepted quotations keep their original price and capacity.'))
class QuotePrice(forms.Form):
    amount=forms.DecimalField(label='Approved total quotation (NGN)',min_value=Decimal('0.01'),max_value=MONEY_MAX*12,decimal_places=2)
class VerifiedPayment(forms.Form):
    amount=forms.DecimalField(label='Actual verified payment amount (NGN)',min_value=Decimal('0.01'),max_value=MONEY_MAX*12,decimal_places=2)
    reference=forms.CharField(label='Unique confirmed bank or service-payment reference',max_length=120)
    confirmed=forms.BooleanField(label='I independently verified this exact service payment in the company account. I understand this activates the subscribed plan.')
    def clean_reference(self):return self.cleaned_data['reference'].strip().casefold()
@require_http_methods(['GET','POST'])
def review_quote(request,uid):
    if not office_allowed(request):return HttpResponseForbidden('MD Office MFA required')
    q=get_object_or_404(HealthQuote.objects.select_related('provider','plan'),uid=uid)
    form=QuotePrice(request.POST or None) if q.status=='requested' else VerifiedPayment(request.POST or None) if q.status=='accepted' else None
    notice=None
    if request.method=='POST':
        action=request.POST.get('action')
        if action=='reject' and q.status in ('requested','quoted','accepted'):
            HealthQuote.objects.filter(pk=q.pk,status=q.status).update(status='rejected');audit(request,q.provider,'subscription_quote_rejected',q.pk)
            return redirect('health_commercial_office')
        if not form:return HttpResponseForbidden('Action unavailable')
        if form.is_valid():
            with transaction.atomic():
                q=HealthQuote.objects.select_for_update().select_related('provider','plan').get(pk=q.pk)
                if action=='quote' and q.status=='requested':
                    q.amount_kobo=int(form.cleaned_data['amount']*CENT);q.status='quoted';q.save(update_fields=['amount_kobo','status']);audit(request,q.provider,'subscription_quote_issued',q.pk)
                    return redirect('health_commercial_office')
                if action=='verify_payment' and q.status=='accepted':
                    amount=int(form.cleaned_data['amount']*CENT);reference=form.cleaned_data['reference']
                    if not valid(q.provider) or not profile_complete(q.provider) or not q.provider.profile_verified:form.add_error(None,'Current provider verification required.')
                    elif amount!=q.amount_kobo:form.add_error('amount','Amount must match the accepted quotation exactly.')
                    elif HealthQuote.objects.filter(payment_reference__iexact=reference).exists() or SponsoredPlacement.objects.filter(payment_reference__iexact=reference).exists():form.add_error('reference','This payment reference is already recorded.')
                    else:
                        now=timezone.now()
                        latest=HealthSubscription.objects.filter(provider=q.provider,ends__gt=now).order_by('-ends').first()
                        if latest and latest.plan_id!=q.plan_id:form.add_error(None,'An existing subscription has a different plan. Resolve or wait for the current term to end before changing plans.')
                        else:
                            start=latest.ends if latest else now
                            HealthSubscription.objects.create(quote=q,provider=q.provider,plan=q.plan,begins=start,ends=start+timedelta(days=30*q.months))
                            q.status='paid';q.payment_reference=reference;q.paid_at=now;q.verified_by=request.user;q.save(update_fields=['status','payment_reference','paid_at','verified_by']);audit(request,q.provider,'subscription_payment_verified',q.pk)
                            return redirect('health_commercial_office')
                else:return HttpResponseForbidden('Quote state changed; refresh.')
    q.amount_display=money(q.amount_kobo)
    return render(request,'health_quote_review.html',ctx(request,quote=q,form=form,notice=notice))
