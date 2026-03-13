from django.urls import path
from . import views

urlpatterns = [
    # Frontend
    path('', views.index, name='index'),

    # Public APIs for FE team
    path('api/cities/', views.api_cities, name='api_cities'),
    path('api/slots/', views.api_slots, name='api_slots'),
    path('api/book/', views.api_book, name='api_book'),

    # Executive self-registration
    path('executive/register/', views.executive_register, name='executive_register'),

    # Calendly OAuth callback
    path('oauth/callback/', views.oauth_callback, name='oauth_callback'),
]
