"""Separate APT employee MD office: no clinical or owner-only privileges."""
from django.http import HttpResponseForbidden
from django.shortcuts import redirect,render
from django.views.decorators.http import require_GET
from .views import office_allowed
from .operations import member_for,ctx
from .models import Provider,TeamMember

@require_GET
def super_admin(request):
    if office_allowed(request):return redirect('office')
    if not request.user.is_authenticated:return redirect('login')
    return HttpResponseForbidden('Founder Super Admin MFA required')

@require_GET
def management(request):
    member=member_for(request.user)
    if not member or member.provider_id or member.role!='apt_md':
        return HttpResponseForbidden('APT Managing Director account required')
    if not request.user.is_verified():return redirect('operations_mfa')
    # Scope intentionally excludes patient records, provider evidence, billing and changes to user privileges.
    staff=TeamMember.objects.filter(provider__isnull=True,status='active',user__is_active=True).exclude(pk=member.pk)
    providers=Provider.objects.all()
    counts={'active_staff':staff.count(),'active_agents':staff.filter(role='field_agent').count(),
            'pending_providers':providers.filter(status='pending').count(),
            'approved_providers':providers.filter(status='approved').count()}
    return render(request,'apt_management.html',ctx(request,member=member,counts=counts,
                 staff=staff.order_by('name').values('name','role','location')[:100]))
