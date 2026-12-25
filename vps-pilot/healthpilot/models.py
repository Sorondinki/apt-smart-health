from django.db import models
from django.conf import settings
ROLES=[('doctor','Private / independent doctor'),('hospital','Hospital / medical centre'),('clinic','Clinic / outpatient care'),('lab','Laboratory / diagnostics'),('pharmacy','Pharmacy'),('partner','Healthcare technology partner')]
class Invite(models.Model):
    email=models.EmailField(unique=True)
    role=models.CharField(max_length=20,choices=ROLES)
    digest=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField()
    used=models.BooleanField(default=False)
class Provider(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    role=models.CharField(max_length=20,choices=ROLES)
    label=models.CharField(max_length=80)
    status=models.CharField(max_length=16,choices=[('pending','Pending review'),('approved','Approved for pilot'),('revoked','Revoked')],default='pending')
    created=models.DateTimeField(auto_now_add=True)
class ReviewEvent(models.Model):
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT)
    action=models.CharField(max_length=16)
    timestamp=models.DateTimeField(auto_now_add=True)
