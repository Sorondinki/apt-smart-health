"""Paid public directory placement: no patient information or tracking."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q

class SponsoredPlacement(models.Model):
    uid=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    provider=models.ForeignKey('onboard.Provider',on_delete=models.PROTECT,related_name='sponsored_placements')
    days=models.PositiveSmallIntegerField(choices=[(7,'7 days'),(30,'30 days'),(90,'90 days')])
    status=models.CharField(max_length=12,choices=[('requested','Quote requested'),('quoted','Quote available'),('accepted','Quote accepted'),('paid','Payment verified'),('paused','Placement stopped'),('cancelled','Request cancelled'),('rejected','Request rejected')],default='requested')
    amount_kobo=models.PositiveBigIntegerField(null=True,blank=True)
    payment_reference=models.CharField(max_length=120,null=True,blank=True,unique=True)
    paid_at=models.DateTimeField(null=True,blank=True)
    paid_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='health_sponsorships_verified')
    begins=models.DateTimeField(null=True,blank=True)
    ends=models.DateTimeField(null=True,blank=True,db_index=True)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=Q(days__in=[7,30,90]),name='health_sponsor_valid_duration'),
            models.CheckConstraint(condition=Q(status__in=['requested','quoted','accepted','paid','paused','cancelled','rejected']),name='health_sponsor_valid_status'),
            models.CheckConstraint(condition=Q(amount_kobo__isnull=True)|Q(amount_kobo__gt=0),name='health_sponsor_positive_fee'),
            models.CheckConstraint(condition=~Q(status__in=['paid','paused'])|(Q(amount_kobo__isnull=False)&Q(payment_reference__isnull=False)&~Q(payment_reference='')&Q(paid_at__isnull=False)&Q(paid_by__isnull=False)&Q(begins__isnull=False)&Q(ends__isnull=False)&Q(ends__gt=models.F('begins'))),name='health_sponsor_confirmed_payment'),
            models.UniqueConstraint(fields=['provider'],condition=Q(status__in=['requested','quoted','accepted']),name='health_sponsor_one_open_quote'),
        ]
