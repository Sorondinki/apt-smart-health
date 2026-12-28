"""Tenant medical invoice and receipt ledger, separate from software subscriptions."""
import uuid
from django.conf import settings
from django.db import models
from django.db.models import Q

SERVICE_CATEGORIES=[
 ('appointment','Appointment services'),('consultation','Consultation services'),
 ('ward','Inpatient ward / accommodation'),
 ('facility_lab','Facility-provided laboratory services'),('facility_pharmacy','Facility-provided pharmacy services'),
 ('laboratory','Laboratory services'),('pharmacy','Pharmacy services'),
 ('administration','Administrative services'),
]
PAYMENT_METHODS=[('cash','Cash'),('transfer','Bank transfer'),('card','Card / POS'),('other','Other verified method')]

class MedicalInvoice(models.Model):
    uid=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    provider=models.ForeignKey('onboard.Provider',on_delete=models.PROTECT,related_name='medical_invoices')
    patient=models.ForeignKey('onboard.PatientProfile',on_delete=models.PROTECT,related_name='medical_invoices')
    appointment=models.ForeignKey('onboard.Appointment',null=True,blank=True,on_delete=models.PROTECT,related_name='medical_invoices')
    order=models.ForeignKey('onboard.ClinicalOrder',null=True,blank=True,on_delete=models.PROTECT,related_name='medical_invoices')
    total_kobo=models.PositiveBigIntegerField()
    status=models.CharField(max_length=8,choices=[('issued','Issued'),('void','Void')],default='issued')
    issued_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='medical_invoices_issued')
    created=models.DateTimeField(auto_now_add=True)
    void_at=models.DateTimeField(null=True,blank=True)
    void_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,null=True,blank=True,related_name='medical_invoices_voided')
    class Meta:
        constraints=[
            models.CheckConstraint(condition=(Q(appointment__isnull=False,order__isnull=True)|Q(appointment__isnull=True,order__isnull=False)),name='medical_invoice_exactly_one_source'),
            models.CheckConstraint(condition=Q(total_kobo__gt=0),name='medical_invoice_positive_total'),
            models.CheckConstraint(condition=Q(status='issued',void_at__isnull=True,void_by__isnull=True)|Q(status='void',void_at__isnull=False,void_by__isnull=False),name='medical_invoice_void_record'),
            models.UniqueConstraint(fields=['provider','appointment'],condition=Q(status='issued',appointment__isnull=False),name='medical_invoice_unique_appointment'),
            models.UniqueConstraint(fields=['provider','order'],condition=Q(status='issued',order__isnull=False),name='medical_invoice_unique_order'),
        ]

class MedicalInvoiceLine(models.Model):
    invoice=models.ForeignKey(MedicalInvoice,on_delete=models.PROTECT,related_name='lines')
    category=models.CharField(max_length=20,choices=SERVICE_CATEGORIES)
    quantity=models.PositiveSmallIntegerField(default=1)
    unit_kobo=models.PositiveBigIntegerField()
    class Meta:
        constraints=[models.CheckConstraint(condition=Q(quantity__gte=1,quantity__lte=100,unit_kobo__gt=0),name='medical_invoice_line_positive'),models.CheckConstraint(condition=Q(category__in=[v for v,_ in SERVICE_CATEGORIES]),name='medical_invoice_valid_category')]
    @property
    def total_kobo(self): return self.quantity*self.unit_kobo

class MedicalReceipt(models.Model):
    uid=models.UUIDField(default=uuid.uuid4,unique=True,editable=False)
    provider=models.ForeignKey('onboard.Provider',on_delete=models.PROTECT,related_name='medical_receipts')
    invoice=models.ForeignKey(MedicalInvoice,on_delete=models.PROTECT,related_name='receipts')
    amount_kobo=models.PositiveBigIntegerField()
    reference=models.CharField(max_length=80)
    method=models.CharField(max_length=8,choices=PAYMENT_METHODS)
    recorded_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT,related_name='medical_receipts_recorded')
    recorded_at=models.DateTimeField(auto_now_add=True)
    class Meta:
        constraints=[
            models.UniqueConstraint(fields=['provider','reference'],name='medical_receipt_unique_tenant_ref'),
            models.CheckConstraint(condition=Q(amount_kobo__gt=0),name='medical_receipt_positive'),
            models.CheckConstraint(condition=Q(method__in=[v for v,_ in PAYMENT_METHODS]),name='medical_receipt_valid_method'),
        ]

class MedicalBillingConsent(models.Model):
    provider=models.ForeignKey('onboard.Provider',on_delete=models.PROTECT,related_name='medical_billing_consents')
    patient=models.ForeignKey('onboard.PatientProfile',on_delete=models.PROTECT,related_name='medical_billing_consents')
    appointment=models.ForeignKey('onboard.Appointment',null=True,blank=True,on_delete=models.PROTECT,related_name='medical_billing_consents')
    order=models.ForeignKey('onboard.ClinicalOrder',null=True,blank=True,on_delete=models.PROTECT,related_name='medical_billing_consents')
    granted=models.BooleanField(default=False)
    changed=models.DateTimeField(auto_now=True)
    class Meta:
        constraints=[
            models.CheckConstraint(condition=(Q(appointment__isnull=False,order__isnull=True)|Q(appointment__isnull=True,order__isnull=False)),name='medical_consent_exactly_one_source'),
            models.UniqueConstraint(fields=['provider','appointment'],condition=Q(appointment__isnull=False),name='medical_consent_unique_appointment'),
            models.UniqueConstraint(fields=['provider','order'],condition=Q(order__isnull=False),name='medical_consent_unique_order'),
        ]
