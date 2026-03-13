from django.db import models
from django.contrib.auth.models import User


class Studio(models.Model):
    """Represents a physical studio location."""
    city_id = models.CharField(max_length=50, unique=True)  # e.g. 'mumbai'
    name = models.CharField(max_length=100)
    address = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Executive(models.Model):
    """
    A studio executive who has connected their Calendly account via OAuth.
    Each executive belongs to one studio city and has their own Calendly credentials.
    """
    STATUS_CHOICES = [
        ('pending', 'Pending Calendly Connection'),
        ('active', 'Active'),
        ('inactive', 'Inactive'),
    ]

    # Basic info
    name = models.CharField(max_length=200)
    email = models.EmailField(unique=True)
    phone = models.CharField(max_length=20, blank=True)

    # Studio assignment
    studio = models.ForeignKey(Studio, on_delete=models.SET_NULL, null=True, related_name='executives')

    # Calendly OAuth tokens (per executive)
    calendly_access_token = models.TextField(blank=True)
    calendly_refresh_token = models.TextField(blank=True)
    calendly_token_expiry = models.DateTimeField(null=True, blank=True)
    calendly_user_uri = models.CharField(max_length=500, blank=True)
    calendly_org_uri = models.CharField(max_length=500, blank=True)
    calendly_event_type_uri = models.CharField(max_length=500, blank=True)  # their event type

    # Round robin tracking
    booking_count = models.IntegerField(default=0)  # total bookings assigned

    # Status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')

    # Timestamps
    registered_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['booking_count', 'name']

    def __str__(self):
        return f"{self.name} ({self.studio})"

    @property
    def is_calendly_connected(self):
        return bool(self.calendly_access_token and self.status == 'active')


class Booking(models.Model):
    """Stores every consultation booking."""

    STATUS_CHOICES = [
        ('active', 'Active'),
        ('canceled', 'Canceled'),
    ]

    # References
    studio = models.ForeignKey(Studio, on_delete=models.SET_NULL, null=True, blank=True)
    executive = models.ForeignKey(Executive, on_delete=models.SET_NULL, null=True, blank=True)

    # Invitee details
    invitee_name = models.CharField(max_length=200)
    invitee_email = models.EmailField()
    invitee_phone = models.CharField(max_length=20, blank=True)
    invitee_pin_code = models.CharField(max_length=10, blank=True)

    # Slot details
    start_time = models.DateTimeField()
    end_time = models.DateTimeField(null=True, blank=True)
    timezone = models.CharField(max_length=100, default='Asia/Kolkata')

    # Calendly references
    calendly_event_uri = models.CharField(max_length=500, unique=True)
    calendly_invitee_uri = models.CharField(max_length=500, blank=True)
    cancel_url = models.URLField(max_length=800, blank=True)
    reschedule_url = models.URLField(max_length=800, blank=True)

    # Status
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='active')

    # Timestamps
    booked_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    synced_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-start_time']

    def __str__(self):
        return f"{self.invitee_name} @ {self.studio} — {self.start_time.strftime('%d %b %Y %I:%M %p')}"
