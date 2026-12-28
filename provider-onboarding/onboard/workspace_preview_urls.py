from django.urls import path
from .workspace_preview import preview
urlpatterns=[
    path('office/workspace-preview/',preview,name='workspace_preview'),
    path('office/workspace-preview/<slug:slug>/',preview,name='workspace_preview_detail'),
]
