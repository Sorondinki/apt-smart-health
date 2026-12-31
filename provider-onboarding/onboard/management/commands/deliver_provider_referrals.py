from django.core.management.base import BaseCommand,CommandError
from onboard.referral import drain
class Command(BaseCommand):
    help='Deliver bounded provider-only referral outbox; prints only aggregate counts.'
    def handle(self,*args,**kwargs):
        try:result=drain()
        except ValueError:raise CommandError('Health referral delivery not configured') from None
        self.stdout.write(' '.join(f'{k}={v}' for k,v in result.items()))
