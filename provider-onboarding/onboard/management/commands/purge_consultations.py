from django.core.management.base import BaseCommand
from onboard.consultation import cleanup
class Command(BaseCommand):
    help='Remove expired private connectivity rehearsal rooms and ephemeral signalling records.'
    def handle(self,*args,**kwargs):
        cleanup()
        from onboard.verification import purge_evidence
        purge_evidence()
        from onboard.conferencing import purge
        purge()
        self.stdout.write('Expired private consultation rooms purged.')
