from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from healthpilot.models import Provider, ReviewEvent
class Command(BaseCommand):
    help='Approve or revoke a fictional provider; audit each decision.'
    def add_arguments(self,p): p.add_argument('email'); p.add_argument('decision',choices=['approved','revoked'])
    def handle(self,*a,**o):
        email=o['email'].lower().strip()
        if not email.endswith('@example.invalid'): raise CommandError('Synthetic accounts only')
        with transaction.atomic():
            provider=Provider.objects.filter(user__username=email).first()
            if not provider: raise CommandError('Provider not found')
            if provider.status=='revoked': raise CommandError('Revocation is final in this pilot')
            provider.status=o['decision']; provider.save(update_fields=['status']); ReviewEvent.objects.create(provider=provider,action=o['decision'])
        self.stdout.write('PILOT REVIEW SAVED')
