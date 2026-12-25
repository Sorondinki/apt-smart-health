from io import StringIO
from django.test import TestCase,Client
from django.core.management import call_command
from django.core.management.base import CommandError
from django.contrib.auth import get_user_model
from django.utils import timezone
from .models import Invite, Provider, ReviewEvent, ROLES
class PilotTests(TestCase):
    def invite(self,email,role):
        out=StringIO(); call_command('pilot_invite',email,role,stdout=out); return out.getvalue().strip()
    def register(self,client,email,code,**extra):
        return client.post('/register/',{'username':email,'code':code,'label':'Test facility','password1':'Test-only-Long-secret-817!','password2':'Test-only-Long-secret-817!',**extra})
    def test_each_role_and_review_isolation(self):
        clients=[]
        for role,_ in ROLES:
            client=Client(); email=role+'@example.invalid'; token=self.invite(email,role)
            response=self.register(client,email,token,role='admin',is_staff=True,is_superuser=True)
            self.assertEqual(response.status_code,302); provider=Provider.objects.get(user__username=email)
            self.assertEqual(provider.role,role); self.assertFalse(provider.user.is_staff); self.assertFalse(provider.user.is_superuser); self.assertEqual(provider.status,'pending')
            self.assertContains(client.get('/workspace/'),'Pending review'); clients.append((client,email))
        owner,email=clients[0]; call_command('pilot_review',email,'approved'); self.assertContains(owner.get('/workspace/'),'Approved for pilot')
        self.assertContains(clients[1][0].get('/workspace/'),'Pending review'); self.assertEqual(ReviewEvent.objects.count(),7)
        call_command('pilot_review',email,'revoked'); self.assertEqual(owner.get('/workspace/').status_code,403)
        self.assertEqual(owner.post('/login/',{'username':email,'password':'Test-only-Long-secret-817!'}).status_code,200)
    def test_invite_limits_and_hash(self):
        c=Client(); token=self.invite('doctor@example.invalid','doctor'); self.assertNotEqual(Invite.objects.get().digest,token)
        self.assertEqual(self.register(c,'another@example.invalid',token).status_code,200); self.assertEqual(Provider.objects.count(),0)
        self.assertEqual(self.register(c,'doctor@example.invalid','wrong').status_code,200); self.assertEqual(Provider.objects.count(),0)
        self.assertEqual(self.register(c,'real@example.com',token).status_code,200); self.assertEqual(Provider.objects.count(),0)
        self.assertEqual(self.register(c,'doctor@example.invalid',token).status_code,302); self.assertTrue(Invite.objects.get().used)
        self.assertEqual(self.register(Client(),'doctor@example.invalid',token).status_code,200)
        self.assertEqual(Provider.objects.count(),1)
        with self.assertRaises(CommandError): self.invite('real@example.com','doctor')
    def test_expiry_and_password_and_csrf(self):
        c=Client(); token=self.invite('test@example.invalid','doctor'); Invite.objects.update(expires=timezone.now()); self.assertEqual(self.register(c,'test@example.invalid',token).status_code,200)
        self.assertEqual(Provider.objects.count(),0)
        token=self.invite('test@example.invalid','doctor'); self.assertEqual(self.register(c,'test@example.invalid',token,password1='123',password2='123').status_code,200)
        self.assertEqual(self.register(Client(enforce_csrf_checks=True),'test@example.invalid',token).status_code,403)
        self.assertEqual(c.get('/workspace/').status_code,302); self.assertEqual(c.get('/logout/').status_code,405)
    def test_loopback_and_headers(self):
        c=Client(); self.assertEqual(c.get('/healthz',REMOTE_ADDR='203.0.113.2').status_code,403)
        self.assertEqual(c.get('/healthz',HTTP_X_FORWARDED_FOR='203.0.113.2').status_code,403)
        self.assertEqual(c.get('/healthz',HTTP_HOST='hospital.bjsub.com.ng').status_code,400)
        response=c.get('/healthz',HTTP_HOST='localhost'); self.assertContains(response,'APT HEALTH PILOT OK'); self.assertEqual(response['Cache-Control'],'no-store')
