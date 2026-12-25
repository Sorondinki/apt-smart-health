from django.urls import path
from . import views as v
from . import consultation as c
urlpatterns=[path('',v.home,name='home'),path('privacy/',v.privacy),path('register/',v.apply,name='register'),path('verify/',v.verify),path('login/',v.signin,name='login'),path('workspace/',v.workspace,name='workspace'),path('office/login/',v.office_login,name='office_login'),path('office/mfa/',v.office_mfa,name='office_mfa'),path('office/',v.office,name='office'),path('office/review/<int:pk>/',v.review),path('logout/',v.signout),path('forgot/',v.forgot),path('reset/',v.reset),path('healthz',v.health),path('health.css',v.css)]

urlpatterns += [path('patient/',c.patient,name='patient'),path('consultation/pilot/',c.join,name='consult_join'),path('consultation/room/',c.room,name='consult_room'),path('consultation/events/',c.events,name='consult_events'),path('consultation/signal/',c.signal,name='consult_signal'),path('office/consultation/create/',c.create,name='consult_create'),path('consultation.js',c.js)]
