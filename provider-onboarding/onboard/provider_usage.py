"""Founder software revenue and provider-capacity oversight. No patient identities or medical invoices."""
from datetime import timedelta
from django.core.paginator import Paginator
from django.db.models import Exists, OuterRef, Q, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.http import require_GET
from .models import (Provider, HealthQuote, HealthSubscription, HealthPlan, TeamMember,
                     TeamInvitation, FacilityClinicianLink, Appointment, ClinicalOrder,
                     FacilityBranch, FacilityDepartment, SponsoredPlacement, ROLES)
from .views import office_allowed
from .commercial import active_subscription, ctx, money, trial_active, trial_end
from .identity import kind, title, plan_segment, profile_complete
from .verification import valid

def safe_activity(p,since):
    # Operational workload is coarse for small volumes, never a list of patients or encounters.
    if p.role in ('hospital','clinic'):
        n=Appointment.objects.filter(facility=p,created__gte=since).count()
    elif p.role=='doctor':
        n=Appointment.objects.filter(doctor__provider=p,created__gte=since).count()
    elif p.role in ('lab','pharmacy'):
        n=ClinicalOrder.objects.filter(specialist__provider=p,consent_at__isnull=False,created__gte=since).count()
    else:
        return 'Not applicable'
    return '1–4' if 0<n<5 else str(n)

def snapshot(p,now):
    sub=active_subscription(p)
    latest=HealthSubscription.objects.filter(provider=p).select_related('quote','plan').order_by('-ends').first()
    q=HealthQuote.objects.filter(provider=p)
    accepted=q.filter(status='accepted')
    accepted_total=accepted.aggregate(v=Sum('amount_kobo'))['v'] or 0
    paid_total=q.filter(status='paid',paid_at__isnull=False).aggregate(v=Sum('amount_kobo'))['v'] or 0
    month=timezone.localtime(now).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
    paid_month=q.filter(status='paid',paid_at__gte=month).aggregate(v=Sum('amount_kobo'))['v'] or 0
    sponsorship_total=SponsoredPlacement.objects.filter(provider=p,paid_at__isnull=False,status__in=('paid','paused')).aggregate(v=Sum('amount_kobo'))['v'] or 0
    staff=TeamMember.objects.filter(provider=p,status='active',user__is_active=True).count()
    invited=TeamInvitation.objects.filter(provider=p,state='pending',expires__gt=now).count()
    affiliations=FacilityClinicianLink.objects.filter(provider=p,status='active').count()
    pending_affiliations=FacilityClinicianLink.objects.filter(provider=p,status='invited').count()
    segment=plan_segment(p)
    price_published=HealthPlan.objects.filter(segment=segment,published=True).exists()
    if sub: state='Active paid subscription'
    elif trial_active(p,now):state='Active 14-day free software trial'
    elif latest and latest.ends<=now:state='Expired subscription'
    elif latest and latest.begins>now:state='Scheduled paid subscription'
    elif accepted.exists():state='Awaiting verified payment'
    elif p.trial_started:state='Trial ended / no current paid subscription'
    elif price_published:state='No paid subscription'
    else:state='Rates not published / quotation only'
    return dict(provider=p,category=kind(p),designation=title(p),state=state,sub=sub,latest=latest,trial_end=trial_end(p),
                verified=bool(p.profile_verified and profile_complete(p) and valid(p) and p.user.is_active),
                staff=staff,invited=invited,affiliations=affiliations,pending_affiliations=pending_affiliations,
                branch_count=FacilityBranch.objects.filter(provider=p,active=True).count() if p.role in ('hospital','clinic') else 0,
                department_count=FacilityDepartment.objects.filter(branch__provider=p,branch__active=True,active=True).count() if p.role in ('hospital','clinic') else 0,
                workload=safe_activity(p,now-timedelta(days=30)),
                paid_total=money(paid_total),month=money(paid_month),accepted_total=money(accepted_total),
                sponsorship_total=money(sponsorship_total),pending=accepted.count(),
                latest_quote=q.order_by('-created').first())

@require_GET
def index(request):
    if not office_allowed(request):return HttpResponseForbidden('Founder Super Admin Authenticator required')
    now=timezone.now()
    active=HealthSubscription.objects.filter(provider=OuterRef('pk'),begins__lte=now,ends__gt=now)
    subscriptions=HealthSubscription.objects.filter(provider=OuterRef('pk'))
    expired=HealthSubscription.objects.filter(provider=OuterRef('pk'),ends__lte=now)
    accepted=HealthQuote.objects.filter(provider=OuterRef('pk'),status='accepted')
    qs=Provider.objects.select_related('user').annotate(has_active=Exists(active),has_history=Exists(subscriptions),has_expired=Exists(expired),awaiting=Exists(accepted))
    role=request.GET.get('role','')
    if role not in dict(ROLES):role=''
    if role:qs=qs.filter(role=role)
    query=request.GET.get('q','').strip()[:100]
    if query:qs=qs.filter(label__icontains=query)
    state=request.GET.get('state','')
    filters={'active':Q(has_active=True),'expired':Q(has_active=False,has_expired=True),'awaiting':Q(awaiting=True),'none':Q(has_history=False)}
    if state in filters:qs=qs.filter(filters[state])
    else:state=''
    page=Paginator(qs.order_by('label','pk'),20).get_page(request.GET.get('page'))
    rows=[snapshot(p,now) for p in page]
    return render(request,'provider_usage.html',ctx(request,rows=rows,page=page,roles=ROLES,role=role,query=query,state=state))

@require_GET
def detail(request,pk):
    if not office_allowed(request):return HttpResponseForbidden('Founder Super Admin Authenticator required')
    p=get_object_or_404(Provider.objects.select_related('user'),pk=pk)
    row=snapshot(p,timezone.now())
    quotes=Paginator(HealthQuote.objects.filter(provider=p).select_related('plan').order_by('-created'),30).get_page(request.GET.get('page'))
    for q in quotes:q.amount_display=money(q.amount_kobo)
    return render(request,'provider_usage_detail.html',ctx(request,row=row,quotes=quotes))
