"""Provider-only acquisition attribution. No patient or payment data leaves Health."""
import hashlib,hmac,json,re,uuid,time
from datetime import timedelta
from pathlib import Path
from urllib import request,error
from django.conf import settings
from django.core import signing
from django.db import transaction
from django.db.models import Exists,OuterRef,Q
from django.http import JsonResponse,HttpResponse
from django.utils import timezone
from django.views.decorators.http import require_POST
from .models import ProviderReferral,ProviderReferralEvent

PRODUCT='smart-health'
ENDPOINT='https://global.apnprotocol.ng/api/referrals/product'
SOURCES=[('direct','Direct / I found Smart Health myself'),('partner','Referral partner'),('social_media','Social media'),('other','Other')]
TOKEN_RE=re.compile(r'[A-Za-z0-9_-]{16,500}\Z')
class NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

def key():
    secret=settings.HEALTH_REFERRAL_SECRET
    if len(secret.encode())<32 or secret==settings.SECRET_KEY:raise ValueError('Referral unavailable')
    return secret

def query_valid(value):
    return isinstance(value,str) and 3<=len(value.strip())<=60 and all(c.isalnum() or c in " -'’._" for c in value.strip()) and not re.search(r'\d{7,}',value)

def seal(token):
    if not isinstance(token,str) or not TOKEN_RE.fullmatch(token):raise ValueError('Invalid selection')
    return signing.dumps({'token':token,'product':PRODUCT},key=key(),salt='health-referral-selection-v1')

def open_proof(proof,allow_expired=False):
    if not isinstance(proof,str) or not 16<=len(proof)<=4096:raise ValueError('Invalid selection')
    try:
        data=signing.loads(proof,key=key(),salt='health-referral-selection-v1',max_age=None if allow_expired else 23*3600,fallback_keys=[])
        if data.get('product')!=PRODUCT or not TOKEN_RE.fullmatch(data.get('token','')):raise ValueError()
        return data['token']
    except (signing.BadSignature,ValueError,TypeError,AttributeError):raise ValueError('Referral selection expired or invalid. Search again or select another source.') from None

def global_call(body):
    # Explicit fixed URL, fixed product, fresh nonce: no client-supplied destination.
    raw=json.dumps(body,separators=(',',':'),ensure_ascii=False).encode()
    ts=str(int(time.time()));nonce=str(uuid.uuid4())
    signature=hmac.new(key().encode(),b'\n'.join([PRODUCT.encode(),ts.encode(),nonce.encode(),raw]),hashlib.sha256).hexdigest()
    req=request.Request(ENDPOINT,data=raw,headers={'Content-Type':'application/json','X-APT-Product':PRODUCT,'X-APT-Timestamp':ts,'X-APT-Nonce':nonce,'X-APT-Signature':signature},method='POST')
    try:
        with request.build_opener(NoRedirect).open(req,timeout=5) as response:
            status=response.status;payload=response.read(16001)
    except error.HTTPError as exc:
        status=exc.code;payload=exc.read(16001);exc.close()
    if len(payload)>16000:raise ValueError('Referral response too large')
    data=json.loads(payload)
    if not isinstance(data,dict):raise ValueError('Referral unavailable')
    return status,data

@require_POST
def lookup(r):
    from .care import provider_intake
    from .views import rate
    if not settings.HEALTH_REFERRAL_ENABLED or not provider_intake():return JsonResponse({'error':'Referral lookup unavailable'},status=403)
    # Same-origin, CSRF-protected endpoint. Always rate-limit before remote call.
    if not rate(r,'provider-referral-lookup'):return JsonResponse({'error':'Try again later'},status=429)
    if r.content_type!='application/json' or len(r.body)>1024:return JsonResponse({'error':'Invalid search'},status=400)
    try:
        body=json.loads(r.body)
        if not isinstance(body,dict) or set(body)-{'query','mode'} or not query_valid(body.get('query')) or body.get('mode') not in (None,'exact_code'):raise ValueError()
    except (ValueError,TypeError):return JsonResponse({'error':'Invalid search'},status=400)
    try:
        status,data=global_call({'action':'lookup','query':body['query'].strip(),**({'mode':'exact_code'} if body.get('mode') else {})})
        if status!=200 or not isinstance(data.get('matches'),list):raise ValueError()
        matches=[]
        for row in data['matches'][:5]:
            if not isinstance(row,dict):continue
            alias=row.get('alias')
            if not isinstance(alias,str) or not 1<=len(alias)<=100 or any(ord(c)<32 or ord(c)==127 or c=='@' for c in alias) or re.search(r'\d{7,}',alias):continue
            try:matches.append({'alias':alias,'selectionProof':seal(row.get('selectionToken'))})
            except ValueError:continue
        return JsonResponse({'matches':matches})
    except (ValueError,TypeError,KeyError,AttributeError,OSError):return JsonResponse({'error':'Referral search unavailable. Try again or choose another source.'},status=503)

def js(r):
    return HttpResponse((Path(__file__).resolve().parent.parent/'static/health-referral.js').read_text(),content_type='application/javascript')

def save_draft(app,data):
    # An unclaimed application can request a fresh verification link. Claiming
    # atomically fixes the one source; old provider rows are never backfilled.
    if not settings.HEALTH_REFERRAL_ENABLED:
        ProviderReferral.objects.filter(application=app,provider=None).delete()
        return
    ProviderReferral.objects.update_or_create(application=app,provider=None,defaults={'source':data['referral_source'],'selection_proof':data.get('referral_proof','')})

def attach_provider(app,p):
    entry=ProviderReferral.objects.filter(application=app,provider=None).first()
    if entry:
        entry.provider=p;entry.save(update_fields=['provider'])
        ProviderReferralEvent.objects.get_or_create(referral=entry,sequence=0,defaults={'action':'register'})

def queue_approval(p):
    entry=ProviderReferral.objects.filter(provider=p).first()
    if entry:
        ProviderReferralEvent.objects.get_or_create(referral=entry,sequence=1,defaults={'action':'approved'})
        ProviderReferralEvent.objects.get_or_create(referral=entry,sequence=2,defaults={'action':'active'})

def claim():
    now=timezone.now()
    prior=ProviderReferralEvent.objects.filter(referral_id=OuterRef('referral_id'),sequence__lt=OuterRef('sequence')).exclude(state='sent')
    with transaction.atomic():
        event=ProviderReferralEvent.objects.filter(state='pending',available_at__lte=now,referral__provider__isnull=False).filter(Q(lease_until__isnull=True)|Q(lease_until__lt=now)).annotate(blocked=Exists(prior)).filter(blocked=False).order_by('created','id').first()
        if not event:return None
        event.lease=uuid.uuid4();event.lease_until=now+timedelta(seconds=60);event.attempts+=1
        event.save(update_fields=['lease','lease_until','attempts'])
        return event

def complete(event,outcome):
    now=timezone.now()
    with transaction.atomic():
        row=ProviderReferralEvent.objects.filter(pk=event.pk,lease=event.lease,state='pending').first()
        if row is None:return False
        row.state=outcome;row.lease=None;row.lease_until=None
        row.available_at=now+timedelta(seconds=min(3600,60*2**min(row.attempts,6)))
        row.save(update_fields=['state','lease','lease_until','available_at'])
        # Receipt/review is permanent until an authorised remediation; remove
        # proof on successful attribution, never expose it in reports or logs.
        if outcome=='sent' and row.action=='register':
            ProviderReferral.objects.filter(pk=row.referral_id).update(selection_proof='')
        return True

def deliver_one(event):
    entry=event.referral;rid=str(entry.registration_id)
    body={'action':'register','customerId':rid,'registrationId':rid,'source':entry.source}
    if event.action!='register':
        if entry.provider.status!='approved' or not entry.provider.profile_verified:return 'pending'
        body={'action':'status','registrationId':rid,'customerId':rid,'eventId':str(event.event_id),'status':event.action}
    elif entry.source=='partner':
        try:body['selectionToken']=open_proof(entry.selection_proof,allow_expired=True)
        except ValueError:return 'review'
    try:
        status,data=global_call(body)
        if status==200 and data.get('ok') is True:
            if event.action=='register' and data.get('status')==('attributed' if entry.source=='partner' else 'unattributed'):return 'sent'
            if event.action!='register' and (data.get('status')==event.action or event.action=='approved' and data.get('replayed') is True and data.get('status')=='active'):return 'sent'
        if status==409 and data.get('error') in ('nonce_replay','registration_missing'):return 'pending'
        if status in (400,404,409,410,422):return 'review'
    except (ValueError,OSError,TypeError):pass
    return 'pending'

def drain(limit=10):
    # The worker is independent of intake, so queued registrations can drain
    # after disabling new attribution. No network under SQLite transaction.
    key()
    outcomes={'sent':0,'pending':0,'review':0}
    for _ in range(min(20,max(1,limit))):
        event=claim()
        if not event:break
        result=deliver_one(event)
        if complete(event,result):outcomes[result]+=1
    return outcomes
