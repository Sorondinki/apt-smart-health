from getpass import getpass
from django.core.management.base import BaseCommand,CommandError
from django.contrib.auth import get_user_model,password_validation
from django.core.validators import validate_email
from django.db import transaction
from django_otp.plugins.otp_totp.models import TOTPDevice
class Command(BaseCommand):
    help='Create one office reviewer from an interactive trusted server console. Never share the displayed enrollment secret.'
    def add_arguments(self,p): p.add_argument('email')
    def handle(self,*a,**o):
        email=o['email'].strip().lower(); validate_email(email)
        U=get_user_model()
        if U.objects.filter(username=email).exists(): raise CommandError('Account already exists')
        p=getpass('Choose office password (12+ characters): ')
        if p!=getpass('Repeat password: '): raise CommandError('Password mismatch')
        user=U(username=email,email=email,is_staff=True,is_superuser=False); password_validation.validate_password(p,user); user.set_password(p)
        with transaction.atomic():
            user.save(); d=TOTPDevice.objects.create(user=user,name='Office Authenticator',confirmed=False)
            self.stdout.write('Private enrollment URI (enter in your Authenticator; do not copy to chat): '+d.config_url)
            if not d.verify_token(getpass('Authenticator code: ')): raise CommandError('Invalid code; reviewer not created')
            d.confirmed=True; d.save(update_fields=['confirmed'])
        self.stdout.write('OFFICE MFA READY')
