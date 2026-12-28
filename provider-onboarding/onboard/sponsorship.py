"""Explicitly labelled contextual ads for approved providers; no patient targeting."""
from datetime import timedelta
from decimal import Decimal

from django import forms
from django.conf import settings
from django.db import transaction,IntegrityError
from django.db.models import Sum
from django.core.paginator import Paginator
from django.contrib.auth.decorators import login_required
from django.shortcuts import render,redirect,get_object_or_404
from django.http import HttpResponseForbidden
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods

from .models import Provider,HealthQuote,OperationsAudit,SponsoredPlacement
from .views import office_allowed,rate
from .verification import valid
from .identity import profile_complete
from .care import doctor_ready

ELIGIBLE_ROLES=('hospital','clinic','doctor')
CENT=Decimal(100)
MAX=Decimal('1000000000.00')

def eligible(p):
    from .provider_directory import eligible as listing_eligible
    if not listing_eligible(p):return False
    if not (p.role in ELIGIBLE_ROLES and p.user.is_active and p.profile_verified and profile_complete(p) and valid(p)):return False
    if p.role=='doctor':
        # Individual paid promotion stays disabled until written clearance.
        if not getattr(settings,'HEALTH_SPONSOR_DOCTORS_ALLOWED',False):return False
        c=getattr(p,'clinicalcredential',None)
        return doctor_ready(c)
    return True

def eligible_listings():
    # Same ordering for every visitor. No analytics, cookies or user data.
    now=timezone.now()
    qs=SponsoredPlacement.objects.filter(status='paid',begins__lte=now,ends__gt=now,paid_at__isnull=False,paid_by__isnull=False,payment_reference__isnull=False,amount_kobo__gt=0,provider__status='approved',provider__profile_verified=True,provider__role__in=ELIGIBLE_ROLES,provider__user__is_active=True).select_related('provider__user','provider__clinicalcredential').order_by('begins','pk')
    result=[]
    for placement in qs.iterator(chunk_size=100):
        if eligible(placement.provider):result.append(placement)
    return result

def public_listings():
    listings=eligible_listings()
    if len(listings)<=6:return listings
    # Rotate a deterministic block every hour; no visitor-specific tracking.
    offset=(int(timezone.now().timestamp())//3600*6)%len(listings)
    return (listings[offset:]+listings[:offset])[:6]

@require_GET
def public_directory(request):
    page=Paginator(eligible_listings(),18).get_page(request.GET.get('page',1))
    return render(request,'sponsorship_public.html',ctx(request,page=page,sponsored_listings=page.object_list))

def money(amount):
    return 'Quote on request' if amount is None else f'₦{Decimal(amount)/CENT:,.2f}'

def ctx(request,**kw):
    from django.conf import settings
    return dict(office_link=office_allowed(request),public=settings.PUBLIC,**kw)

def audit(request,placement,event):
    OperationsAudit.objects.create(actor=request.user,provider=placement.provider,event='sponsorship_'+event,target=str(placement.uid))

def open_or_live(p):
    now=timezone.now()
    return SponsoredPlacement.objects.filter(provider=p,status__in=['requested','quoted','accepted']).exists() or SponsoredPlacement.objects.filter(provider=p,status='paid',ends__gt=now).exists()

def provider_for(request):
    return Provider.objects.filter(user=request.user,role__in=ELIGIBLE_ROLES).exclude(status='revoked').first() if request.user.is_authenticated else None

class RequestPlacement(forms.Form):
    days=forms.TypedChoiceField(coerce=int,label='Placement duration',choices=[(7,'7 days'),(30,'30 days'),(90,'90 days')])
    consent=forms.BooleanField(label='I authorise public display of this verified practice name, provider category and service location if approved and paid. I understand paid placement is not a clinical endorsement.')

@login_required
@require_http_methods(['GET','POST'])
def sponsor(request):
    p=provider_for(request)
    if not p:return HttpResponseForbidden('Provider account required')
    allowed=eligible(p)
    if allowed and not request.user.is_verified():
        return redirect('doctor_mfa' if p.role=='doctor' else 'operations_mfa')
    form=RequestPlacement(request.POST or None)
    notice=None
    if request.method=='POST':
        if not allowed or not request.user.is_verified():return HttpResponseForbidden('Current verified provider account and Authenticator required')
        if not rate(request,'sponsor-request',request.user.email):return HttpResponseForbidden('Try later')
        if form.is_valid():
            try:
                with transaction.atomic():
                    p=Provider.objects.select_for_update().get(pk=p.pk)
                    if not eligible(p):return HttpResponseForbidden('Verification changed')
                    if open_or_live(p):notice='Complete or cancel the existing quote, or wait for the advertised term to end.'
                    else:
                        item=SponsoredPlacement.objects.create(provider=p,days=form.cleaned_data['days'])
                        audit(request,item,'requested')
                        return redirect('health_sponsorship')
            except IntegrityError:notice='An existing placement request is still open. Refresh and review it.'
    qs=SponsoredPlacement.objects.filter(provider=p).order_by('-created')
    page=Paginator(qs,20).get_page(request.GET.get('page',1))
    for item in page:item.amount_display=money(item.amount_kobo)
    return render(request,'sponsorship_provider.html',ctx(request,provider=p,eligible=allowed,form=form,notice=notice,page=page))

@login_required
@require_POST
def provider_action(request,uid):
    p=provider_for(request)
    if not p:return HttpResponseForbidden('Provider account required')
    if not request.user.is_verified():return redirect('doctor_mfa' if p.role=='doctor' else 'operations_mfa')
    with transaction.atomic():
        item=get_object_or_404(SponsoredPlacement.objects.select_for_update(),uid=uid,provider=p)
        action=request.POST.get('action')
        if action=='accept' and item.status=='quoted' and item.amount_kobo and eligible(p) and request.POST.get('confirmed')=='yes':
            item.status='accepted'
        elif action=='cancel' and item.status in ('requested','quoted','accepted'):
            item.status='cancelled'
        elif action=='stop' and item.status=='paid' and item.ends and item.ends>timezone.now():
            item.status='paused'
        else:return HttpResponseForbidden('Action unavailable')
        item.save(update_fields=['status'])
        audit(request,item,action)
    return redirect('health_sponsorship')

@require_GET
def office(request):
    if not office_allowed(request):return HttpResponseForbidden('Super Admin Authenticator required')
    qs=SponsoredPlacement.objects.select_related('provider').order_by('-created')
    page=Paginator(qs,20).get_page(request.GET.get('page',1))
    for item in page:item.amount_display=money(item.amount_kobo)
    now=timezone.now()
    revenue=qs.filter(paid_at__isnull=False).aggregate(v=Sum('amount_kobo'))['v'] or 0
    live_count=sum(1 for item in qs.filter(status='paid',begins__lte=now,ends__gt=now).select_related('provider__user') if eligible(item.provider))
    return render(request,'sponsorship_office.html',ctx(request,page=page,revenue=money(revenue),live_count=live_count))

class Quote(forms.Form):
    advertising_confirmed=forms.BooleanField(label='I independently checked applicable healthcare advertising permissions and confirmed this specific factual listing is allowed before requesting payment.')
    amount=forms.DecimalField(label='Approved total sponsorship fee (NGN)',min_value=Decimal('0.01'),max_value=MAX,decimal_places=2)

class VerifyPayment(forms.Form):
    amount=forms.DecimalField(label='Actual verified payment (NGN)',min_value=Decimal('0.01'),max_value=MAX,decimal_places=2)
    reference=forms.CharField(max_length=120,label='Unique confirmed bank/service-payment reference (not account number)')
    confirmed=forms.BooleanField(label='I independently verified the exact payment in the company account, confirmed the provider consent and checked that this factual listing is permitted by applicable healthcare advertising requirements.')
    def clean_reference(self):
        return self.cleaned_data['reference'].strip().casefold()

@require_http_methods(['GET','POST'])
def review(request,uid):
    if not office_allowed(request):return HttpResponseForbidden('Super Admin Authenticator required')
    item=get_object_or_404(SponsoredPlacement.objects.select_related('provider__user'),uid=uid)
    notice=None
    form=Quote(request.POST or None) if item.status=='requested' else VerifyPayment(request.POST or None) if item.status=='accepted' else None
    if request.method=='POST':
        action=request.POST.get('action')
        try:
            with transaction.atomic():
                item=SponsoredPlacement.objects.select_for_update().select_related('provider__user').get(pk=item.pk)
                if action=='reject' and item.status in ('requested','quoted','accepted'):
                    item.status='rejected';item.save(update_fields=['status']);audit(request,item,'rejected')
                    return redirect('health_sponsorship_office')
                if action=='stop' and item.status=='paid':
                    item.status='paused';item.save(update_fields=['status']);audit(request,item,'stopped')
                    return redirect('health_sponsorship_office')
                if action=='quote' and item.status=='requested' and isinstance(form,Quote):
                    if form.is_valid():
                        if not eligible(item.provider):form.add_error(None,'Current provider verification required.')
                        else:
                            item.amount_kobo=int(form.cleaned_data['amount']*CENT)
                            item.status='quoted';item.save(update_fields=['amount_kobo','status']);audit(request,item,'quoted')
                            return redirect('health_sponsorship_office')
                elif action=='verify_payment' and item.status=='accepted' and isinstance(form,VerifyPayment):
                    if form.is_valid():
                        amount=int(form.cleaned_data['amount']*CENT);ref=form.cleaned_data['reference']
                        if not eligible(item.provider):form.add_error(None,'Current provider verification required.')
                        elif amount!=item.amount_kobo:form.add_error('amount','Amount must match the accepted quotation exactly.')
                        elif SponsoredPlacement.objects.filter(payment_reference=ref).exists() or HealthQuote.objects.filter(payment_reference__iexact=ref).exists():form.add_error('reference','This payment reference is already recorded.')
                        else:
                            now=timezone.now()
                            item.status='paid';item.payment_reference=ref;item.paid_at=now;item.paid_by=request.user;item.begins=now;item.ends=now+timedelta(days=item.days)
                            item.save(update_fields=['status','payment_reference','paid_at','paid_by','begins','ends']);audit(request,item,'payment_verified')
                            return redirect('health_sponsorship_office')
                else:return HttpResponseForbidden('Placement state changed; refresh.')
        except IntegrityError:
            notice='The placement could not be changed. Check whether the payment reference is already recorded.'
    item.amount_display=money(item.amount_kobo)
    return render(request,'sponsorship_review.html',ctx(request,item=item,form=form,notice=notice))
