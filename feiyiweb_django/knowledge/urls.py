from django.urls import path

from . import views

urlpatterns = [
    path('search', views.search, name='kg-search'),
    path('link', views.link, name='kg-link'),
    path('related', views.related, name='kg-related'),
    path('subgraph', views.subgraph, name='kg-subgraph'),
    path('item', views.item, name='kg-item'),
]
