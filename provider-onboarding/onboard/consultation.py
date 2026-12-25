"""Private, fictional two-party WebRTC rehearsal with one-time role codes."""
import hashlib,hmac,base64,json,secrets,uuid
from datetime import timedelta
from pathlib import Path
from django import forms
from django.conf import settings
from django.db import transaction
from django.http import HttpResponse,JsonResponse,HttpResponseForbidden
from django.shortcuts import render,redirect
from django.utils import timezone
from django.views.decorators.http import require_http_methods,require_POST,require_GET
from .models import ConsultationRoom,ConsultationSignal,PatientEnrollment
from .views import office_allowed,rate
ROLES=('patient','doctor')
def code_hash(value):return hashlib.sha256(value.encode()).hexdigest()
def cleanup():
    ConsultationRoom.objects.filter(expires__lte=timezone.now()).delete()
    PatientEnrollment.objects.filter(expires__lte=timezone.now()).delete()
def current(request):
    room_id=request.session.get('consult_room'); role=request.session.get('consult_role')
    if role not in ROLES or not isinstance(room_id,str): return None,None
    try: room=ConsultationRoom.objects.filter(room_id=uuid.UUID(room_id),expires__gt=timezone.now()).first()
    except (ValueError,TypeError): return None,None
    if not room or not getattr(room,role+'_claimed'):return None,None
    if room.operations_meeting_id:
        from .operations import meeting_scope
        if meeting_scope(request,room.operations_meeting)!=role:return None,None
    if room.appointment_id:
        from .care import clinical_open,doctor_ready,scope
        a=room.appointment
        if not clinical_open() or a.status!='accepted' or not doctor_ready(a.doctor) or scope(request,a)!=role:return None,None
    return room,role
def context(request,**extra):
    return dict(office_link=office_allowed(request),public=settings.PUBLIC,**extra)
@require_GET
def patient(request):
    return render(request,'patient.html',context(request))
class JoinForm(forms.Form):
    code=forms.RegexField(label='Private test code',regex=r'^[A-Za-z0-9_-]{43}$',max_length=43,widget=forms.PasswordInput(attrs={'autocomplete':'off'}))
    consent=forms.BooleanField(label='I understand this is a fictional connectivity rehearsal, not medical care, and I will not share patient information.')
@require_POST
def create(request):
    if not office_allowed(request): return HttpResponseForbidden('Office MFA required')
    cleanup()
    if not rate(request,'consult-create',request.user.email): return HttpResponseForbidden('Try later')
    with transaction.atomic():
        if ConsultationRoom.objects.filter(owner=request.user,ended=False,expires__gt=timezone.now()).count()>=3:
            return render(request,'consultation_codes.html',context(request,notice='Finish or wait for the existing private rehearsals to expire.'))
        patient_code=secrets.token_urlsafe(32); doctor_code=secrets.token_urlsafe(32)
        ConsultationRoom.objects.create(room_id=uuid.uuid4(),owner=request.user,patient_code=code_hash(patient_code),doctor_code=code_hash(doctor_code),expires=timezone.now()+timedelta(minutes=30))
    return render(request,'consultation_codes.html',context(request,patient_code=patient_code,doctor_code=doctor_code))
@require_http_methods(['GET','POST'])
def join(request):
    form=JoinForm(request.POST or None)
    if request.method=='POST':
        if not rate(request,'consult-join'): return HttpResponseForbidden('Try again later')
        cleanup()
        if form.is_valid():
            token=code_hash(form.cleaned_data['code']); now=timezone.now()
            with transaction.atomic():
                for role in ROLES:
                    room=ConsultationRoom.objects.filter(**{role+'_code':token,role+'_claimed':False},appointment__isnull=True,operations_meeting__isnull=True,ended=False,expires__gt=now).first()
                    if room and ConsultationRoom.objects.filter(pk=room.pk,**{role+'_claimed':False},ended=False,expires__gt=now).update(**{role+'_claimed':True})==1:
                        request.session.cycle_key()
                        request.session['consult_room']=str(room.room_id);request.session['consult_role']=role
                        return redirect('consult_room')
            form.add_error('code','Code unavailable, expired or already used.')
    return render(request,'consultation_join.html',context(request,form=form))
@require_GET
def room(request):
    r,role=current(request)
    if not r: return redirect('patient') if request.user.is_authenticated else redirect('consult_join')
    if r.ended and r.operations_meeting_id:return redirect('operations_communications')
    if r.ended and r.appointment_id:return redirect('patient_dashboard' if role=='patient' else 'doctor_dashboard')
    if r.ended: return render(request,'consultation_join.html',context(request,form=JoinForm(),notice='This private rehearsal has ended. Ask the Office for a new code.'))
    request.consultation_media=True
    ice=[{'urls':'stun:stun.l.google.com:19302'}]
    if settings.HEALTH_TURN_SECRET:
        user=f'{int(r.expires.timestamp())}:{r.room_id}:{role}'
        password=base64.b64encode(hmac.new(settings.HEALTH_TURN_SECRET.encode(),user.encode(),hashlib.sha1).digest()).decode()
        ice=[{'urls':[f'turn:{settings.HEALTH_TURN_HOST}:3478?transport=udp',f'turn:{settings.HEALTH_TURN_HOST}:3478?transport=tcp'],'username':user,'credential':password}]
    return render(request,'consultation_room.html',context(request,role=role,expires=r.expires,clinical=bool(r.appointment_id),operations=bool(r.operations_meeting_id),rtc_config={'iceServers':ice,'iceTransportPolicy':'relay' if settings.HEALTH_TURN_SECRET else 'all'}))
@require_GET
def events(request):
    r,role=current(request)
    if not r:return JsonResponse({'error':'Room unavailable'},status=403)
    if r.ended:return JsonResponse({'ended':True,'events':[]})
    try: after=int(request.GET.get('after','0'))
    except ValueError:return JsonResponse({'error':'Invalid cursor'},status=400)
    if after<0 or after>2**63-1:return JsonResponse({'error':'Invalid cursor'},status=400)
    rows=list(ConsultationSignal.objects.filter(room=r,id__gt=after).exclude(sender=role).order_by('id').values('id','kind','payload')[:100])
    return JsonResponse({'ended':False,'events':rows,'peer_joined':getattr(r,('doctor' if role=='patient' else 'patient')+'_claimed')})
@require_POST
def signal(request):
    r,role=current(request)
    if not r or r.ended:return JsonResponse({'error':'Room unavailable'},status=403)
    try:
        if request.content_type!='application/json' or len(request.body)>14000: raise ValueError()
        body=json.loads(request.body)
        if not isinstance(body,dict) or set(body)!={'kind','payload'}:raise ValueError()
        kind=body['kind'];p=body['payload']
        if kind not in ('ready','offer','answer','ice','hangup') or not isinstance(p,dict): raise ValueError()
        if kind in ('ready','hangup') and p:raise ValueError()
        if kind in ('offer','answer'):
            if (kind=='offer' and role!='doctor') or (kind=='answer' and role!='patient'):raise ValueError()
            if set(p)!={'type','sdp'} or p['type']!=kind or not isinstance(p['sdp'],str) or len(p['sdp'])>11000 or not p['sdp'].startswith('v=0'):raise ValueError()
        if kind=='ice':
            if set(p)-{'candidate','sdpMid','sdpMLineIndex','usernameFragment'} or not isinstance(p.get('candidate'),str) or len(p['candidate'])>1800:raise ValueError()
    except (ValueError,TypeError):return JsonResponse({'error':'Invalid signal'},status=400)
    with transaction.atomic():
        room=ConsultationRoom.objects.select_for_update().get(pk=r.pk)
        if room.ended or room.expires<=timezone.now():return JsonResponse({'error':'Room unavailable'},status=403)
        if kind=='hangup':
            room.ended=True;room.save(update_fields=['ended'])
            if room.operations_meeting_id:
                from .models import OperationsMeeting
                OperationsMeeting.objects.filter(pk=room.operations_meeting_id).update(status='ended')
            ConsultationSignal.objects.filter(room=room).delete()
            return JsonResponse({'ended':True})
        if ConsultationSignal.objects.filter(room=room).count()>=300:return JsonResponse({'error':'Signal limit'},status=429)
        if kind in ('ready','offer','answer') and ConsultationSignal.objects.filter(room=room,sender=role,kind=kind).exists():return JsonResponse({'error':'Already sent'},status=409)
        ConsultationSignal.objects.create(room=room,sender=role,kind=kind,payload=p)
    return JsonResponse({'ok':True})
@require_GET
def js(request):
    return HttpResponse((Path(__file__).resolve().parent.parent/'static/consultation.js').read_text(),content_type='application/javascript')
