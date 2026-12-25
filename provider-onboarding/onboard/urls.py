from django.urls import path
from . import views as v
urlpatterns=[path('',v.home,name='home'),path('privacy/',v.privacy),path('register/',v.apply,name='register'),path('verify/',v.verify),path('login/',v.signin,name='login'),path('workspace/',v.workspace,name='workspace'),path('office/login/',v.office_login,name='office_login'),path('office/mfa/',v.office_mfa,name='office_mfa'),path('office/',v.office,name='office'),path('office/review/<int:pk>/',v.review),path('logout/',v.signout),path('forgot/',v.forgot),path('reset/',v.reset),path('healthz',v.health),path('health.css',v.css)]
