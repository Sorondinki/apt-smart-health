"""Public provider pages and explicit patient preference; no clinical permissions."""
from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.utils.text import slugify
from django.views.decorators.http import require_GET,require_http_methods
from .models import Provider,ClinicalCredential,FacilityClinicianLink,OperationsAudit,ROLES
from .views import office_allowed,rate
from .verification import valid
from .identity import profile_complete

CARE_ROLES=('hospital','clinic','doctor')
def slug(p):
    return f'{slugify(p.label)[:42].strip("-") or "provider"}-{p.pk}'
def portal_path(p):
    return reverse('provider_portal',kwargs={'slug':slug(p)})
def public_url(p):
    if settings.PUBLIC and (settings.BASE_DIR / '.provider-wildcard-ready').is_file():
        return f'https://{slug(p)}.hospital.bjsub.com.ng/'
    return portal_path(p)
def eligible(p):
    if not (p and p.public_listing and p.profile_verified and p.user.is_active and profile_complete(p) and valid(p)):
        return False
    if p.role=='doctor':
        from .care import doctor_ready
        return doctor_ready(ClinicalCredential.objects.filter(provider=p).first())
    return True
def candidates(roles=None):
    qs=Provider.objects.select_related('user').filter(public_listing=True,profile_verified=True,status='approved',user__is_active=True)
    if roles:qs=qs.filter(role__in=roles)
    return qs.order_by('label','pk')
def selectable():
    return [p for p in candidates(CARE_ROLES) if eligible(p)]
def ctx(request,**kw):
    return dict(public=settings.PUBLIC,office_link=office_allowed(request),**kw)
@require_GET
def directory(request):
    q=request.GET.get('q','').strip()[:100];role=request.GET.get('role','')
    qs=candidates()
    if role in dict(ROLES):qs=qs.filter(role=role)
    if q:
        from django.db.models import Q
        qs=qs.filter(Q(label__icontains=q)|Q(location__icontains=q))
    providers=[{'provider':p,'path':public_url(p)} for p in qs if eligible(p)]
    page=Paginator(providers,24).get_page(request.GET.get('page'))
    return render(request,'public_provider_directory.html',ctx(request,page=page,q=q,role=role,roles=ROLES))
@require_GET
def by_id(request,provider_id):
    p=get_object_or_404(Provider.objects.select_related('user'),pk=provider_id)
    if not eligible(p):raise Http404
    return redirect(public_url(p))
@require_GET
def profile(request,slug):
    from .care import doctor_ready,clinical_open,patient_intake
    from .facility import active_link
    try: pk=int(slug.rsplit('-',1)[1])
    except (ValueError,IndexError):raise Http404
    p=get_object_or_404(Provider.objects.select_related('user'),pk=pk)
    if slug!=globals()['slug'](p) or not eligible(p):raise Http404
    clinicians=[]
    if p.role=='doctor':
        c=ClinicalCredential.objects.filter(provider=p).first()
        if doctor_ready(c):clinicians=[{'doctor':c,'available':clinical_open()}]
    elif p.role in ('hospital','clinic'):
        clinicians=[{'doctor':l.doctor,'address':l.visit_address,'link_id':l.pk,'available':True} for l in FacilityClinicianLink.objects.select_related('provider__user','doctor__provider__user').filter(provider=p,status='active') if active_link(l)]
    return render(request,'public_provider_profile.html',ctx(request,provider=p,clinicians=clinicians,care_provider=p.role in CARE_ROLES,intake=patient_intake(),portal_path=portal_path(p)))
class ListingForm(forms.Form):
    public_listing=forms.BooleanField(required=False,label='Publish my verified practice name, provider category and service location in the public directory.',help_text='Publication creates a public practice page. It never publishes certificate documents, private email or patient records.')
@login_required
@require_http_methods(['GET','POST'])
def manage(request):
    p=get_object_or_404(Provider.objects.select_related('user'),user=request.user)
    if not (p.profile_verified and profile_complete(p) and valid(p)):
        return render(request,'provider_portal_settings.html',ctx(request,provider=p,form=None,path=portal_path(p),listed=False))
    if not request.user.is_verified():
        return redirect('doctor_mfa' if p.role=='doctor' else 'operations_mfa')
    f=ListingForm(request.POST or None,initial={'public_listing':p.public_listing})
    if request.method=='POST' and f.is_valid():
        if not rate(request,'public-provider-listing',request.user.email):
            f.add_error(None,'Please try later.')
        else:
            with transaction.atomic():
                p=Provider.objects.select_for_update().select_related('user').get(pk=p.pk,user=request.user)
                wanted=f.cleaned_data['public_listing']
                p.public_listing=wanted
                if wanted and not eligible(p):
                    f.add_error(None,'Complete independent credential and profile verification before publishing.')
                else:
                    p.save(update_fields=['public_listing'])
                    OperationsAudit.objects.create(actor=request.user,provider=p,event='public_portal_publish' if wanted else 'public_portal_hide',target=str(p.pk))
                    return redirect('provider_public_portal')
    return render(request,'provider_portal_settings.html',ctx(request,provider=p,form=f,path=portal_path(p),listed=eligible(p),slug=slug(p),public_url=public_url(p)))

@login_required
@require_http_methods(['GET','POST'])
def preference(request):
    from .care import patient_for
    p=patient_for(request)
    if not p:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied
    providers={str(x.pk):x for x in selectable()}
    class Preference(forms.Form):
        provider=forms.ChoiceField(required=False,label='Preferred registered healthcare provider',choices=[('', 'No provider selected')]+[(k,f'{v.label} · {v.location}') for k,v in providers.items()])
    f=Preference(request.POST or None,initial={'provider':str(p.preferred_provider_id or '')})
    if request.method=='POST' and f.is_valid():
        selected=providers.get(f.cleaned_data['provider'])
        p.preferred_provider=selected;p.save(update_fields=['preferred_provider'])
        return redirect('patient_dashboard')
    return render(request,'care_form.html',ctx(request,title='Choose your healthcare provider',form=f,button='Save preference',notice='This is your private preference. It does not share account or medical records with any provider.'))
