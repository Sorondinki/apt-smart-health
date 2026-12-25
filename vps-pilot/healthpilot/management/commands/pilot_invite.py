import hashlib, secrets
from django.core.management.base import BaseCommand, CommandError
from django.core.validators import validate_email
from django.core.exceptions import ValidationError
from django.contrib.auth import get_user_model
from django.utils import timezone
from datetime import timedelta
from healthpilot.models import Invite, ROLES
class Command(BaseCommand):
    help='Issue a one-time fictional provider invitation. Never use real email addresses.'
    def add_arguments(self,p): p.add_argument('email'); p.add_argument('role',choices=dict(ROLES))
    def handle(self,*a,**o):
        email=o['email'].lower().strip()
        try: validate_email(email)
        except ValidationError: raise CommandError('Invalid test email')
        if not email.endswith('@example.invalid') or len(email)>150: raise CommandError('Only @example.invalid test accounts accepted')
        if get_user_model().objects.filter(username=email).exists(): raise CommandError('Account already exists')
        token=secrets.token_urlsafe(32)
        Invite.objects.update_or_create(email=email,defaults={'role':o['role'],'digest':hashlib.sha256(token.encode()).hexdigest(),'expires':timezone.now()+timedelta(minutes=30),'used':False})
        self.stdout.write(token)
