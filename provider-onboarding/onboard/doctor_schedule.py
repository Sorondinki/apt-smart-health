"""Individual verified clinician availability. A slot is 30 minutes, in WAT."""
from datetime import timedelta
from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_POST
from .models import Appointment, DoctorAppointmentSlot, OperationsAudit
from .care import doctor_for,doctor_valid
from .operations import ctx
from .views import rate
ACTIVE=['requested','accepted']

def future_slots(doctor):
    now=timezone.now()
    busy=Appointment.objects.filter(doctor=doctor,status__in=ACTIVE).values('starts')
    return DoctorAppointmentSlot.objects.filter(doctor=doctor,active=True,starts__gte=now+timedelta(minutes=15),starts__lte=now+timedelta(days=30)).exclude(starts__in=busy)
def scope(request):
    d=doctor_for(request)
    return d if doctor_valid(d) and request.user.is_verified() else None
class Publish(forms.Form):
    start=forms.DateTimeField(label='First slot (WAT)',widget=forms.DateTimeInput(attrs={'type':'datetime-local','step':'1800'},format='%Y-%m-%dT%H:%M'))
    count=forms.IntegerField(label='Number of consecutive 30-minute slots',initial=1,min_value=1,max_value=16)
    def clean(self):
        val=super().clean();start=val.get('start');count=val.get('count')
        if start and count:
            end=start+timedelta(minutes=30*count)
            now=timezone.now()
            if start<now+timedelta(minutes=15) or end>now+timedelta(days=30) or start.minute%30 or start.second or start.microsecond:
                self.add_error('start','Choose a half-hour start at least 15 minutes from now; all slots must finish within 30 days.')
        return val
@login_required
@require_http_methods(['GET','POST'])
def schedule(request):
    d=scope(request)
    if not d:
        from .navigation import access_required
        return access_required(request,'doctor')
    form=Publish(request.POST or None);notice=None
    if request.method=='POST':
        if not rate(request,'doctor-slot-publish',request.user.email):return HttpResponseForbidden('Try later')
        if form.is_valid():
            with transaction.atomic():
                if not scope(request):return HttpResponseForbidden('Verified clinician required')
                n=0
                for i in range(form.cleaned_data['count']):
                    starts=form.cleaned_data['start']+timedelta(minutes=30*i)
                    if Appointment.objects.filter(doctor=d,starts=starts,status__in=ACTIVE).exists():continue
                    slot,created=DoctorAppointmentSlot.objects.update_or_create(doctor=d,starts=starts,defaults={'active':True})
                    n+=1
                OperationsAudit.objects.create(actor=request.user,provider=d.provider,event='doctor_availability_published',target=str(n))
            return redirect('doctor_schedule')
    slots=Paginator(DoctorAppointmentSlot.objects.filter(doctor=d,starts__gte=timezone.now()).order_by('starts'),30).get_page(request.GET.get('page'))
    booked=set(Appointment.objects.filter(doctor=d,status__in=ACTIVE,starts__in=[s.starts for s in slots]).values_list('starts',flat=True))
    for s in slots:s.reserved=s.starts in booked
    return render(request,'doctor_schedule.html',ctx(request,doctor=d,form=form,slots=slots))
@login_required
@require_POST
def close(request,pk):
    d=scope(request)
    if not d:
        from .navigation import access_required
        return access_required(request,'doctor')
    if not rate(request,'doctor-slot-close',request.user.email):return HttpResponseForbidden('Try later')
    with transaction.atomic():
        if not scope(request):return HttpResponseForbidden('Verified clinician required')
        slot=get_object_or_404(DoctorAppointmentSlot.objects.select_for_update(),pk=pk,doctor=d)
        if Appointment.objects.filter(doctor=d,starts=slot.starts,status__in=ACTIVE).exists():return HttpResponseForbidden('Resolve the appointment before closing this slot.')
        if slot.active:
            slot.active=False;slot.save(update_fields=['active'])
            OperationsAudit.objects.create(actor=request.user,provider=d.provider,event='doctor_availability_closed',target=str(slot.pk))
    return redirect('doctor_schedule')
