from django.urls import path
from . import views
urlpatterns=[path('',views.home,name='home'),path('register/',views.register,name='register'),path('login/',views.signin,name='login'),path('workspace/',views.workspace,name='workspace'),path('logout/',views.signout,name='logout'),path('healthz',views.health),path('health.css',views.css)]
