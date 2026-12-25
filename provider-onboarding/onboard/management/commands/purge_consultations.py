from django.core.management.base import BaseCommand
from onboard.consultation import cleanup
class Command(BaseCommand):
    help='Remove expired private connectivity rehearsal rooms and ephemeral signalling records.'
    def handle(self,*args,**kwargs):
        cleanup()
        self.stdout.write('Expired private consultation rooms purged.')
