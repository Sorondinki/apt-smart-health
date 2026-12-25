from django.db import models
from django.conf import settings
ROLES=[('doctor','Private / independent doctor'),('hospital','Hospital / medical centre'),('clinic','Clinic / outpatient care'),('lab','Laboratory / diagnostics'),('pharmacy','Pharmacy'),('partner','Healthcare technology partner')]
class Application(models.Model):
    email=models.EmailField(unique=True,max_length=150)
    role=models.CharField(max_length=20,choices=ROLES)
    label=models.CharField(max_length=80)
    digest=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField()
    claimed=models.BooleanField(default=False)
class Provider(models.Model):
    user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    role=models.CharField(max_length=20,choices=ROLES)
    label=models.CharField(max_length=80)
    status=models.CharField(max_length=16,choices=[('pending','Pending office review'),('approved','Onboarding accepted'),('revoked','Revoked')],default='pending')
    created=models.DateTimeField(auto_now_add=True)
class ReviewEvent(models.Model):
    provider=models.ForeignKey(Provider,on_delete=models.PROTECT)
    reviewer=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True)
    action=models.CharField(max_length=16)
    timestamp=models.DateTimeField(auto_now_add=True)
class RateBucket(models.Model):
    key=models.CharField(max_length=64,unique=True)
    expires=models.DateTimeField(db_index=True)
    count=models.PositiveIntegerField(default=0)

class ConsultationRoom(models.Model):
    # Fictional rehearsal only. No patient/provider identity, diagnosis or recordings.
    room_id=models.UUIDField(unique=True,editable=False)
    owner=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
    patient_code=models.CharField(max_length=64,unique=True)
    doctor_code=models.CharField(max_length=64,unique=True)
    patient_claimed=models.BooleanField(default=False)
    doctor_claimed=models.BooleanField(default=False)
    created=models.DateTimeField(auto_now_add=True)
    expires=models.DateTimeField(db_index=True)
    ended=models.BooleanField(default=False)

class ConsultationSignal(models.Model):
    room=models.ForeignKey(ConsultationRoom,on_delete=models.CASCADE)
    sender=models.CharField(max_length=8,choices=[('patient','Patient'),('doctor','Doctor')])
    kind=models.CharField(max_length=8)
    payload=models.JSONField(default=dict)
    created=models.DateTimeField(auto_now_add=True)
    class Meta:
        indexes=[models.Index(fields=['room','id'])]
