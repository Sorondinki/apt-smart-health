from getpass import getpass
from urllib.parse import urlparse,parse_qs
from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth import get_user_model
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice
class Command(BaseCommand):
    help='Rotate the office TOTP key from a trusted interactive console; keep existing account and password.'
    def add_arguments(self,p): p.add_argument('email')
    def handle(self,*a,**o):
        U=get_user_model(); email=o['email'].strip().lower()
        user=U.objects.filter(username=email,is_staff=True,is_active=True).first()
        if not user or not user.check_password(getpass('Existing office password: ')): raise CommandError('Office authentication failed; no change made')
        with transaction.atomic():
            user=U.objects.select_for_update().get(pk=user.pk,is_staff=True,is_active=True)
            old=TOTPDevice.objects.filter(user=user)
            if not old.filter(confirmed=True).exists(): raise CommandError('No confirmed device; no change made')
            device=TOTPDevice.objects.create(user=user,name='Office Authenticator replacement',confirmed=False)
            self.stdout.write('New key (private; do not send or copy into chat):')
            self.stdout.write(parse_qs(urlparse(device.config_url).query)['secret'][0])
            if not device.verify_token(getpass('Enter new six-digit Authenticator code: ')): raise CommandError('New code invalid; old device remains unchanged')
            device.confirmed=True; device.save(update_fields=['confirmed']); old.exclude(pk=device.pk).delete()
        self.stdout.write('OFFICE MFA ROTATED')
