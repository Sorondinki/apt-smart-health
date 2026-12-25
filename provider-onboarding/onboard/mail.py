import json, urllib.request
from html import escape
from django.conf import settings
from django.core.mail import send_mail

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None

def send_secure_link(email, purpose, link):
    subject='APT Smart Health | '+({'verify':'Verify your provider email','patient_verify':'Verify your patient account','team_invite':'Your secure official team invitation'}.get(purpose,'Secure password reset'))
    plain=f'Alpha Proficiencies Technology\nAPT Smart Health\n\nUse this private link within 30 minutes: {link}\n\nIf you did not request this, ignore this message. Never share this link. Do not send patient data or passwords by email.'
    html=f'<div style="font-family:Arial,sans-serif;max-width:560px;margin:auto;padding:25px;color:#173b39"><h2>APT Smart Health</h2><p>Alpha Proficiencies Technology</p><p>{escape(subject)}</p><p><a style="background:#126b67;color:white;padding:14px;border-radius:6px;text-decoration:none" href="{escape(link,quote=True)}">Continue securely</a></p><p>This private link expires in 30 minutes. If you did not request this, ignore the message. Never share the link or patient data.</p></div>'
    if not settings.PUBLIC:
        if not email.endswith('@example.invalid'): raise ValueError('Local test mail only')
        if send_mail(subject,plain,'health@example.invalid',[email],html_message=html)!=1: raise RuntimeError('Test email failure')
        return
    req=urllib.request.Request('https://api.resend.com/emails',data=json.dumps({'from':'APT Smart Health <health@notify.bjsub.com.ng>','to':[email],'subject':subject,'text':plain,'html':html}).encode(),headers={'Authorization':'Bearer '+settings.RESEND_KEY,'Content-Type':'application/json','User-Agent':'APT-Smart-Health/1.0'},method='POST')
    # No access token, email address, link or response body is logged.
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=8) as r:
        if r.status not in (200,201) or not json.loads(r.read(4096)).get('id'): raise RuntimeError('Email request not accepted')

