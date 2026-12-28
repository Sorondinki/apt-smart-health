"""Private facility organisation directory, never a clinical permission or licence."""
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, Sum
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_POST
from .models import FacilityBranch, FacilityDepartment, DEPARTMENT_KINDS, OperationsAudit, FacilityVisit
from .operations import member_for, facility_for, ctx
from .views import rate

def access(request,write=False):
    u=request.user
    if not u.is_authenticated or not u.is_verified(): return None
    p=facility_for(u)
    if p and p.role in ('hospital','clinic'): return p
    m=member_for(u)
    if not m or not m.provider_id or m.provider.role not in ('hospital','clinic'): return None
    if m.role=='facility_admin' or (not write and m.role in ('reception','nurse','doctor_staff','finance','laboratory','pharmacy')): return m.provider
    return None

class BranchForm(forms.Form):
    name=forms.CharField(label='Branch name',max_length=80)
    address=forms.CharField(label='Official branch address',max_length=180)
    def clean_name(self): return ' '.join(self.cleaned_data['name'].split())

class DepartmentForm(forms.Form):
    name=forms.CharField(label='Department / ward name',max_length=80)
    kind=forms.ChoiceField(label='Department type',choices=DEPARTMENT_KINDS)
    installed_beds=forms.IntegerField(label='Installed physical beds (inpatient ward only)',min_value=0,max_value=10000,initial=0)
    def clean_name(self): return ' '.join(self.cleaned_data['name'].split())
    def clean(self):
        fields=super().clean()
        if fields.get('kind')!='ward' and fields.get('installed_beds',0):
            self.add_error('installed_beds','Only an inpatient ward can have an installed bed count.')
        return fields

def audit(request,p,action,target):
    OperationsAudit.objects.create(actor=request.user,provider=p,event=action,target=str(target.pk))

def page(request,p,**kw):
    return render(request,'facility_directory.html',ctx(request,provider=p,can_manage=bool(access(request,True)),**kw))

@login_required
@require_http_methods(['GET','POST'])
def directory(request):
    p=access(request)
    if not p:
        from .navigation import access_required
        return access_required(request,'facility')
    form=BranchForm(request.POST or None)
    if request.method=='POST':
        if not access(request,True):return HttpResponseForbidden('Facility administrator required')
        if not rate(request,'facility-branch-create',request.user.email):return HttpResponseForbidden('Try later')
        if form.is_valid():
            try:
                with transaction.atomic():
                    if not access(request,True):return HttpResponseForbidden('Facility administrator required')
                    branch=FacilityBranch.objects.create(provider=p,name_key=form.cleaned_data['name'].casefold(),**form.cleaned_data)
                    audit(request,p,'facility_branch_created',branch)
            except IntegrityError:form.add_error('name','That branch name is already registered. Open the existing branch.')
            else:return redirect('facility_branch',pk=branch.pk)
    query=FacilityBranch.objects.filter(provider=p)
    active=query.filter(active=True)
    units=FacilityDepartment.objects.filter(branch__provider=p,branch__active=True,active=True)
    stats={'branches':active.count(),'departments':units.count(),'installed_beds':units.filter(kind='ward').aggregate(total=Sum('installed_beds'))['total'] or 0}
    status=request.GET.get('status','active')
    if status=='archived':query=query.filter(active=False)
    else:status='active';query=active
    entries=Paginator(query,25).get_page(request.GET.get('page'))
    return page(request,p,form=form,entries=entries,stats=stats,status=status)

@login_required
@require_http_methods(['GET','POST'])
def branch_detail(request,pk):
    p=access(request)
    if not p:
        from .navigation import access_required
        return access_required(request,'facility')
    branch=get_object_or_404(FacilityBranch,provider=p,pk=pk)
    branch_form=BranchForm(initial={'name':branch.name,'address':branch.address})
    department_form=DepartmentForm()
    edit=None
    if request.method=='POST':
        if not access(request,True):return HttpResponseForbidden('Facility administrator required')
        action=request.POST.get('action')
        if action not in ('edit_branch','add_department','edit_department'):return HttpResponseForbidden('Unknown action')
        if not rate(request,'facility-directory-edit',request.user.email):return HttpResponseForbidden('Try later')
        if action=='edit_branch':
            branch_form=BranchForm(request.POST)
            if branch_form.is_valid():
                try:
                    with transaction.atomic():
                        if not access(request,True):return HttpResponseForbidden('Facility administrator required')
                        locked=get_object_or_404(FacilityBranch.objects.select_for_update(),provider=p,pk=pk)
                        if not locked.active:return HttpResponseForbidden('Restore branch before editing')
                        locked.name=branch_form.cleaned_data['name']; locked.name_key=locked.name.casefold(); locked.address=branch_form.cleaned_data['address']; locked.save()
                        audit(request,p,'facility_branch_updated',locked)
                except IntegrityError:branch_form.add_error('name','That name is already registered.')
                else:return redirect('facility_branch',pk=pk)
        else:
            department_form=DepartmentForm(request.POST)
            if action=='edit_department':
                edit=get_object_or_404(FacilityDepartment,branch=branch,pk=request.POST.get('department') if str(request.POST.get('department','')).isdigit() else 0)
            if department_form.is_valid():
                try:
                    with transaction.atomic():
                        if not access(request,True):return HttpResponseForbidden('Facility administrator required')
                        locked=get_object_or_404(FacilityBranch.objects.select_for_update(),provider=p,pk=pk)
                        if not locked.active:return HttpResponseForbidden('Restore branch before editing')
                        values=dict(department_form.cleaned_data);values['name_key']=values['name'].casefold()
                        if edit:
                            dep=get_object_or_404(FacilityDepartment.objects.select_for_update(),branch=locked,pk=edit.pk,active=True)
                            occupied=FacilityVisit.objects.filter(department=dep,status='admitted')
                            if occupied.exists() and (values['kind']!='ward' or occupied.filter(bed__gt=values['installed_beds']).exists()):return HttpResponseForbidden('Discharge or reallocate active admissions before reducing installed-bed capacity or changing ward type.')
                            for key,value in values.items():setattr(dep,key,value)
                            dep.save()
                            audit(request,p,'facility_department_updated',dep)
                        else:
                            dep=FacilityDepartment.objects.create(branch=locked,**values)
                            audit(request,p,'facility_department_created',dep)
                except IntegrityError:department_form.add_error('name','That name is already registered within this branch.')
                else:return redirect('facility_branch',pk=pk)
    elif str(request.GET.get('edit','')).isdigit() and access(request,True) and branch.active:
        edit=get_object_or_404(FacilityDepartment,branch=branch,pk=request.GET['edit'],active=True)
        department_form=DepartmentForm(initial={'name':edit.name,'kind':edit.kind,'installed_beds':edit.installed_beds})
    entries=Paginator(branch.departments.all(),30).get_page(request.GET.get('page'))
    return page(request,p,branch=branch,branch_form=branch_form,department_form=department_form,entries=entries,edit=edit)

@login_required
@require_POST
def state(request,pk):
    p=access(request,True)
    if not p:return HttpResponseForbidden('Verified facility administrator required')
    action=request.POST.get('action')
    if action not in ('archive','restore'):return HttpResponseForbidden('Unknown action')
    if not rate(request,'facility-directory-state',request.user.email):return HttpResponseForbidden('Try later')
    with transaction.atomic():
        if not access(request,True):return HttpResponseForbidden('Facility administrator required')
        branch=get_object_or_404(FacilityBranch.objects.select_for_update(),provider=p,pk=pk)
        department=request.POST.get('department')
        if department:
            if not str(department).isdigit():return HttpResponseForbidden('Invalid department')
            entity=get_object_or_404(FacilityDepartment.objects.select_for_update(),branch=branch,pk=department)
            if not branch.active:return HttpResponseForbidden('Restore the branch before changing department status')
            if action=='archive' and FacilityVisit.objects.filter(department=entity,status='admitted').exists():return HttpResponseForbidden('Discharge active admissions before archiving this ward.')
            label='facility_department_'
        else:
            entity=branch;label='facility_branch_'
            if action=='archive' and FacilityVisit.objects.filter(department__branch=branch,status='admitted').exists():return HttpResponseForbidden('Discharge active admissions before archiving this branch.')
            if action=='archive' and branch.departments.filter(active=True).exists():
                return HttpResponseForbidden('Archive the active departments first. No information was removed.')
        new=action=='restore'
        if entity.active!=new:
            entity.active=new;entity.save(update_fields=['active','updated'])
            audit(request,p,label+action,entity)
    return redirect('facility_branch',pk=pk)
