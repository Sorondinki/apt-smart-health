from django.urls import path
from . import views as v
from . import consultation as c
from . import care as h
urlpatterns=[path('',v.home,name='home'),path('privacy/',v.privacy),path('register/',v.apply,name='register'),path('verify/',v.verify),path('login/',v.signin,name='login'),path('workspace/',v.workspace,name='workspace'),path('office/login/',v.office_login,name='office_login'),path('office/mfa/',v.office_mfa,name='office_mfa'),path('office/',v.office,name='office'),path('office/review/<int:pk>/',v.review),path('logout/',v.signout),path('forgot/',v.forgot),path('reset/',v.reset),path('healthz',v.health),path('health.css',v.css)]

urlpatterns += [path('patient/',h.patient,name='patient'),path('consultation/pilot/',c.join,name='consult_join'),path('consultation/room/',c.room,name='consult_room'),path('consultation/events/',c.events,name='consult_events'),path('consultation/signal/',c.signal,name='consult_signal'),path('office/consultation/create/',c.create,name='consult_create'),path('consultation.js',c.js)]

urlpatterns += [path('patient/register/',h.register,name='patient_register'),path('patient/verify/',h.verify,name='patient_verify'),path('patient/dashboard/',h.dashboard,name='patient_dashboard'),path('doctor/dashboard/',h.doctor_dashboard,name='doctor_dashboard'),path('doctor/mfa/',h.doctor_mfa,name='doctor_mfa'),path('doctor/credentials/',h.credential,name='doctor_credentials'),path('appointment/request/<int:pk>/',h.booking,name='book'),path('appointment/<uuid:uid>/decision/',h.decide,name='appointment_decision'),path('appointment/<uuid:uid>/join/',h.join_visit,name='appointment_join'),path('office/healthcare/',h.office_controls,name='care_office'),path('office/credential/<int:pk>/',h.licence_review,name='licence_review')]

from . import verification as k
urlpatterns += [path("provider/verification/",k.overview,name="provider_verification"),path("provider/evidence/<str:kind>/",k.upload,name="provider_evidence"),path("office/evidence/<int:pk>/",k.download,name="office_evidence")]
