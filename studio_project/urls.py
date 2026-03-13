from django.contrib import admin
from django.urls import path, include

admin.site.site_header = "Studio Booking Admin"
admin.site.site_title = "Studio Booking"
admin.site.index_title = "Manage Consultations"

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', include('calendly_app.urls')),
]
