from django.urls import path
from . import inpatient as i
urlpatterns=[
    path('facility/ward-management/',i.leadership,name='inpatient_leadership'),
    path('facility/ward-management/assignment/<int:pk>/remove/',i.remove_staff,name='inpatient_remove_staff'),
    path('facility/ward-management/reconciliation/',i.reconciliation,name='inpatient_reconciliation'),
    path('facility/ward-management/reconciliation/<int:pk>/',i.release_bed,name='inpatient_release_bed'),
    path('facility/reception/',i.reception,name='inpatient_reception'),
    path('facility/reception/<uuid:uid>/check-in/',i.checkin,name='inpatient_checkin'),
    path('patient/inpatient-consent/<uuid:uid>/',i.consent,name='inpatient_consent'),
    path('doctor/inpatient/',i.doctor_visits,name='inpatient_doctor'),
    path('doctor/inpatient/<int:pk>/admit/',i.admission,name='inpatient_admit'),
    path('doctor/inpatient/<int:pk>/discharge/',i.discharge,name='inpatient_discharge'),
    path('doctor/inpatient/<int:pk>/reassign/',i.reassign,name='inpatient_reassign'),
    path('facility/nurse-station/',i.nursing,name='inpatient_nursing'),
]
