"""Operational inpatient tracking; not medical records or clinical decision support."""
from django.db import models
from django.conf import settings

class WardStaffAssignment(models.Model):
    department=models.ForeignKey('FacilityDepartment',on_delete=models.PROTECT)
    member=models.ForeignKey('TeamMember',on_delete=models.PROTECT)
    active=models.BooleanField(default=True)
    created=models.DateTimeField(auto_now_add=True)
    updated=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[models.UniqueConstraint(fields=['department','member'],name='health_unique_ward_staff')]

class InpatientPermission(models.Model):
    appointment=models.OneToOneField('Appointment',on_delete=models.PROTECT,related_name='inpatient_permission')
    granted=models.BooleanField(default=False)
    expires=models.DateTimeField()
    updated=models.DateTimeField(auto_now=True)

class FacilityVisit(models.Model):
    appointment=models.OneToOneField('Appointment',on_delete=models.PROTECT,related_name='facility_visit')
    patient=models.ForeignKey('PatientProfile',on_delete=models.PROTECT)
    department=models.ForeignKey('FacilityDepartment',on_delete=models.PROTECT,null=True,blank=True)
    bed=models.PositiveIntegerField(null=True,blank=True)
    nurse=models.ForeignKey('TeamMember',on_delete=models.PROTECT,null=True,blank=True)
    status=models.CharField(max_length=12,choices=[('checked_in','Checked in'),('admitted','Admitted'),('discharged','Discharged'),('released','Bed released after documented care-team decision')],default='checked_in')
    checked_in=models.DateTimeField(auto_now_add=True)
    admitted=models.DateTimeField(null=True,blank=True)
    discharged=models.DateTimeField(null=True,blank=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['department','bed'],condition=models.Q(status='admitted'),name='health_unique_occupied_bed'),
            models.UniqueConstraint(fields=['patient'],condition=models.Q(status='admitted'),name='health_unique_active_inpatient'),
            models.CheckConstraint(condition=(models.Q(status='checked_in',department__isnull=True,bed__isnull=True,nurse__isnull=True,admitted__isnull=True,discharged__isnull=True)|models.Q(status='admitted',department__isnull=False,bed__isnull=False,bed__gte=1,nurse__isnull=False,admitted__isnull=False,discharged__isnull=True)|models.Q(status__in=('discharged','released'),department__isnull=False,bed__isnull=False,bed__gte=1,nurse__isnull=False,admitted__isnull=False,discharged__isnull=False)),name='health_visit_state_valid'),
        ]
