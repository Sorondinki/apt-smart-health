"""Bounded three-person operational conference, pairwise encrypted WebRTC."""
import base64,hashlib,hmac,json,uuid
from datetime import timedelta
from pathlib import Path
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.http import HttpResponse,HttpResponseForbidden,JsonResponse
from django.shortcuts import get_object_or_404,redirect,render
from django.utils import timezone
from django.views.decorators.http import require_GET,require_POST,require_http_methods
from .models import OperationsConference,ConferenceParticipant,ConferenceSignal,ConsultationRoom
from .operations import verified,allowed_user,counterparties,ctx,audit,require_mfa_redirect
from .views import office_allowed,rate

def active_conferences():
    return OperationsConference.objects.filter(ended=False,expires__gt=timezone.now())
def participant(request,uid):
    if not verified(request):return None
    p=ConferenceParticipant.objects.select_related('conference__owner','user').filter(conference__uid=uid,user=request.user,conference__ended=False,conference__expires__gt=timezone.now()).first()
    if p and allowed_user(p.conference.owner):return p
    return None
def listed(request,uid):return participant(request,uid)
def current(request,uid):
    p=participant(request,uid)
    if p and p.ready and p.status=='accepted' and request.session.get('conference_epoch:'+str(uid))==p.epoch and request.headers.get('X-Conference-Epoch')==str(p.epoch):return p
    return None
def playable(p):
    return p.status=='accepted' and p.ready and allowed_user(p.user)
@login_required
@require_http_methods(['GET','POST'])
def index(request):
    if not verified(request):return require_mfa_redirect(request)
    targets=counterparties(request.user) if office_allowed(request) else []
    notice=None
    if request.method=='POST':
        if not office_allowed(request):return HttpResponseForbidden('MD office required')
        chosen=set(request.POST.getlist('guests'));users=[u for u,label in targets if str(u.pk) in chosen]
        if len(chosen)!=2 or len(users)!=2:notice='Choose exactly two eligible guests for the three-person conference.'
        elif not settings.HEALTH_TURN_SECRET or not rate(request,'conference-create',request.user.email):notice='Conference relay unavailable or invitation limit reached.'
        else:
            with transaction.atomic():
                if active_conferences().exists() or ConsultationRoom.objects.filter(ended=False,expires__gt=timezone.now()).exists():
                    notice='A video room is currently open. Finish it before starting a conference on this server.'
                else:
                    c=OperationsConference.objects.create(uid=uuid.uuid4(),owner=request.user,expires=timezone.now()+timedelta(minutes=30))
                    ConferenceParticipant.objects.create(conference=c,user=request.user,status='accepted')
                    ConferenceParticipant.objects.bulk_create([ConferenceParticipant(conference=c,user=u) for u in users])
                    audit(request.user,'conference_created',c.pk)
                    return redirect('operations_conferences')
    entries=ConferenceParticipant.objects.filter(user=request.user,conference__expires__gt=timezone.now()).select_related('conference__owner').prefetch_related('conference__conferenceparticipant_set__user').order_by('-conference__created')[:12]
    return render(request,'operations_conferences.html',ctx(request,entries=entries,targets=targets,notice=notice,relay=bool(settings.HEALTH_TURN_SECRET)))
@login_required
@require_POST
def decision(request,uid):
    p=participant(request,uid)
    if not p:return HttpResponseForbidden('Conference unavailable')
    action=request.POST.get('action')
    with transaction.atomic():
        p=ConferenceParticipant.objects.select_for_update().select_related('conference').get(pk=p.pk)
        if action=='accept' and p.status=='invited':
            if request.POST.get('consent')!='yes':return HttpResponseForbidden('Participant consent required')
            p.status='accepted';p.save(update_fields=['status'])
        elif action=='decline' and p.status=='invited':
            p.status='declined';p.save(update_fields=['status'])
        elif action=='leave' and p.status=='accepted':
            p.status='left';p.ready=False;p.save(update_fields=['status','ready'])
        elif action=='end' and p.conference.owner_id==request.user.pk:
            p.conference.ended=True;p.conference.save(update_fields=['ended']);ConferenceSignal.objects.filter(conference=p.conference).delete()
        else:return HttpResponseForbidden('Action unavailable')
        audit(request.user,'conference_'+action,p.conference_id)
    return redirect('operations_conferences')
@login_required
@require_GET
def room(request,uid):
    p=participant(request,uid)
    if not p or p.status!='accepted' or not settings.HEALTH_TURN_SECRET:return HttpResponseForbidden('Accepted invitation and MFA required')
    request.consultation_media=True
    return render(request,'conference_room.html',ctx(request,conference=p.conference,participant=p))
@login_required
@require_POST
def start(request,uid):
    p=participant(request,uid)
    if not p or p.status!='accepted' or not settings.HEALTH_TURN_SECRET or request.POST.get('consent')!='yes':return JsonResponse({'error':'Consent and accepted invitation required'},status=403)
    if ConsultationRoom.objects.filter(appointment__isnull=False,ended=False,expires__gt=timezone.now()).exists():return JsonResponse({'error':'Clinical consultation takes priority'},status=409)
    if not rate(request,'conference-start',request.user.email):return JsonResponse({'error':'Try later'},status=429)
    with transaction.atomic():
        p=ConferenceParticipant.objects.select_for_update().get(pk=p.pk)
        if p.status!='accepted' or p.conference.ended or p.conference.expires<=timezone.now():return JsonResponse({'error':'Ended'},status=403)
        p.epoch+=1;p.ready=True;p.save(update_fields=['epoch','ready'])
        ConferenceSignal.objects.filter(Q(sender=p)|Q(receiver=p)).delete()
    request.session['conference_epoch:'+str(uid)]=p.epoch
    username=f'{int(p.conference.expires.timestamp())}:conference:{p.pk}:{p.epoch}'
    password=base64.b64encode(hmac.new(settings.HEALTH_TURN_SECRET.encode(),username.encode(),hashlib.sha1).digest()).decode()
    return JsonResponse({'id':p.pk,'epoch':p.epoch,'rtc':{'iceServers':[{'urls':[f'turn:{settings.HEALTH_TURN_HOST}:3478?transport=udp',f'turn:{settings.HEALTH_TURN_HOST}:3478?transport=tcp'],'username':username,'credential':password}],'iceTransportPolicy':'relay'}})
@login_required
@require_GET
def events(request,uid):
    p=current(request,uid)
    if not p:return JsonResponse({'error':'Conference unavailable'},status=403)
    try:
        after=int(request.GET.get('after','0'))
        if not 0<=after<2**63:raise ValueError()
    except (ValueError,TypeError):return JsonResponse({'error':'Invalid cursor'},status=400)
    peers=[q for q in ConferenceParticipant.objects.filter(conference=p.conference).exclude(pk=p.pk).select_related('user') if playable(q)]
    eligible={q.pk:q.epoch for q in peers}
    rows=ConferenceSignal.objects.filter(conference=p.conference,receiver=p,receiver_epoch=p.epoch,id__gt=after).order_by('id')[:100]
    signals=[{'id':r.pk,'from':r.sender_id,'epoch':r.sender_epoch,'kind':r.kind,'payload':r.payload} for r in rows if eligible.get(r.sender_id)==r.sender_epoch]
    # Advance past obsolete rows as well, preventing an endless replay.
    cursor=max([after]+[r.pk for r in rows])
    return JsonResponse({'peers':[{'id':q.pk,'epoch':q.epoch,'label':q.user.email} for q in peers],'signals':signals,'cursor':cursor})
@login_required
@require_POST
def signal(request,uid):
    p=current(request,uid)
    if not p:return JsonResponse({'error':'Conference unavailable'},status=403)
    try:
        if request.content_type!='application/json' or len(request.body)>14000:raise ValueError()
        b=json.loads(request.body)
        if not isinstance(b,dict) or set(b)!={'to','epoch','kind','payload'}:raise ValueError()
        if type(b['to']) is not int or type(b['epoch']) is not int:raise ValueError()
        q=ConferenceParticipant.objects.select_related('user').filter(pk=b['to'],conference=p.conference,status='accepted',ready=True,epoch=b['epoch']).exclude(pk=p.pk).first()
        if not q or not playable(q):return JsonResponse({'error':'Participant unavailable'},status=409)
        kind=b['kind'];data=b['payload']
        if kind not in ('offer','answer','ice') or not isinstance(data,dict):raise ValueError()
        if kind in ('offer','answer'):
            if (kind=='offer')!=(p.pk<q.pk) or set(data)!={'type','sdp'} or data['type']!=kind or not isinstance(data['sdp'],str) or not data['sdp'].startswith('v=0') or len(data['sdp'])>11000:raise ValueError()
        elif set(data)-{'candidate','sdpMid','sdpMLineIndex','usernameFragment'} or not isinstance(data.get('candidate'),str) or len(data['candidate'])>1800:raise ValueError()
    except (ValueError,TypeError):return JsonResponse({'error':'Invalid signal'},status=400)
    with transaction.atomic():
        if ConferenceSignal.objects.filter(conference=p.conference).count()>=600:return JsonResponse({'error':'Conference signal limit'},status=429)
        if kind in ('offer','answer') and ConferenceSignal.objects.filter(conference=p.conference,sender=p,receiver=q,sender_epoch=p.epoch,receiver_epoch=q.epoch,kind=kind).exists():return JsonResponse({'error':'Already sent'},status=409)
        ConferenceSignal.objects.create(conference=p.conference,sender=p,receiver=q,sender_epoch=p.epoch,receiver_epoch=q.epoch,kind=kind,payload=data)
    return JsonResponse({'ok':True})
@login_required
@require_POST
def stop(request,uid):
    p=current(request,uid)
    if p:
        ConferenceParticipant.objects.filter(pk=p.pk,epoch=p.epoch).update(ready=False)
        ConferenceSignal.objects.filter(Q(sender=p)|Q(receiver=p)).delete()
        request.session.pop('conference_epoch:'+str(uid),None)
    return JsonResponse({'ok':True})
@require_GET
def js(request):return HttpResponse((Path(__file__).resolve().parent.parent/'static/conference.js').read_text(),content_type='application/javascript')
def purge():
    ConferenceSignal.objects.filter(conference__expires__lte=timezone.now()).delete()
    OperationsConference.objects.filter(expires__lte=timezone.now(),ended=False).update(ended=True)
