from django.contrib import admin
from django.utils.html import format_html
from django.utils import timezone
from django.http import HttpResponseRedirect
from django.urls import reverse, path
from django.contrib import messages
from django import forms
from django.shortcuts import render
from datetime import datetime, timedelta
import pytz

from .models import Studio, Executive, Booking
from . import calendly_client as calendly


# ── Studio Admin ──────────────────────────────────────────────────────────────
@admin.register(Studio)
class StudioAdmin(admin.ModelAdmin):
    list_display = ['name', 'city_id', 'address', 'is_active', 'executive_count']
    list_filter = ['is_active']
    search_fields = ['name', 'city_id']

    def executive_count(self, obj):
        count = obj.executives.filter(status='active').count()
        return f'{count} active executives'
    executive_count.short_description = 'Executives'


# ── Executive Admin ───────────────────────────────────────────────────────────
@admin.register(Executive)
class ExecutiveAdmin(admin.ModelAdmin):
    list_display = [
        'name', 'email', 'studio', 'status_badge',
        'calendly_connected', 'booking_count', 'registered_at', 'book_button'
    ]
    list_filter = ['status', 'studio']
    search_fields = ['name', 'email']
    readonly_fields = [
        'calendly_user_uri', 'calendly_org_uri', 'calendly_event_type_uri',
        'calendly_token_expiry', 'booking_count', 'registered_at', 'updated_at'
    ]

    fieldsets = (
        ('Basic Info', {
            'fields': ('name', 'email', 'phone', 'studio', 'status')
        }),
        ('Calendly Connection', {
            'fields': (
                'calendly_user_uri', 'calendly_org_uri',
                'calendly_event_type_uri', 'calendly_token_expiry'
            ),
            'classes': ('collapse',)
        }),
        ('Stats', {
            'fields': ('booking_count', 'registered_at', 'updated_at'),
            'classes': ('collapse',)
        }),
    )

    actions = ['reset_booking_count', 'deactivate_executives']

    def get_urls(self):
        """Add custom URL for booking slots."""
        urls = super().get_urls()
        custom_urls = [
            path('book_slots/<int:executive_id>/', self.admin_site.admin_view(self.book_slots_view),
                 name='calendly_app_executive_book_slots'),
        ]
        return custom_urls + urls

    def book_button(self, obj):
        """Add a button to book slots for this executive."""
        if obj.is_calendly_connected:
            url = reverse('admin:calendly_app_executive_book_slots', args=[obj.id])
            return format_html(
                '<a class="button" href="{}" style="background:#417690;color:white;'
                'padding:5px 10px;border-radius:4px;text-decoration:none;">📅 Book Slot</a>',
                url
            )
        return format_html('<span style="color:#999;">Not connected</span>')
    book_button.short_description = 'Action'

    def book_slots_view(self, request, executive_id):
        """Show available slots and allow booking."""
        from django.shortcuts import get_object_or_404
        executive = get_object_or_404(Executive, id=executive_id)

        if not executive.is_calendly_connected:
            messages.error(request, 'Executive is not connected to Calendly.')
            return HttpResponseRedirect(
                reverse('admin:calendly_app_executive_change', args=[executive_id]))

        if request.method == 'POST':
            return self.handle_booking(request, executive)

        # Fetch available slots
        try:
            token = calendly.get_fresh_token(executive)
            slots = calendly.get_available_slots_range(
                executive.calendly_event_type_uri,
                days=14,
                access_token=token
            )
        except Exception as e:
            messages.error(request, f'Failed to fetch slots: {str(e)}')
            slots = []

        return render(request, 'admin/book_slots.html', {
            'executive': executive,
            'slots': slots,
            'site_header': self.admin_site.site_header,
            'title': f'Book Consultation - {executive.name} ({executive.studio.name})'
        })

    def handle_booking(self, request, executive):
        """Process the booking form."""
        name = request.POST.get('invitee_name', '').strip()
        email = request.POST.get('invitee_email', '').strip()
        phone = request.POST.get('invitee_phone', '').strip()
        pin_code = request.POST.get('invitee_pin_code', '').strip()
        start_time = request.POST.get('start_time', '').strip()

        if not name or not email or not start_time:
            messages.error(request, 'Name, email, and time slot are required.')
            return HttpResponseRedirect(
                request.path)

        try:
            token = calendly.get_fresh_token(executive)
            et = calendly.get_event_type(executive.calendly_event_type_uri,
                                         access_token=token)
            location = None
            if et.get('locations'):
                l = et['locations'][0]
                location = {'kind': l['kind'], 'location': l['location']}

            booking_data = calendly.book_slot(
                event_type_uri=executive.calendly_event_type_uri,
                start_time_utc=start_time,
                name=name,
                email=email,
                access_token=token,
                location=location,
            )

            # Parse start_time for DB storage
            from datetime import datetime as dt
            dt_utc = dt.fromisoformat(start_time.replace('Z', '+00:00'))
            from django.conf import settings
            if not getattr(settings, 'USE_TZ', False) and dt_utc.tzinfo is not None:
                dt_utc = dt_utc.replace(tzinfo=None)

            # Save booking
            booking = Booking.objects.create(
                studio=executive.studio,
                executive=executive,
                invitee_name=name,
                invitee_email=email,
                invitee_phone=phone,
                invitee_pin_code=pin_code,
                start_time=dt_utc,
                calendly_event_uri=booking_data.get('event', ''),
                calendly_invitee_uri=booking_data.get('uri', ''),
                cancel_url=booking_data.get('cancel_url', ''),
                reschedule_url=booking_data.get('reschedule_url', ''),
                status='active',
                synced_at=timezone.now(),
            )

            # Increment booking count
            executive.booking_count += 1
            executive.save()

            messages.success(request, f'Booking created for {name}!')
            return HttpResponseRedirect(
                reverse('admin:calendly_app_booking_change', args=[booking.id]))

        except Exception as e:
            messages.error(request, f'Booking failed: {str(e)}')
            return HttpResponseRedirect(request.path)

    def status_badge(self, obj):
        colors = {
            'active': '#4caf50',
            'pending': '#ff9800',
            'inactive': '#e53935',
        }
        color = colors.get(obj.status, '#999')
        return format_html(
            '<span style="background:{};color:white;padding:3px 10px;'
            'border-radius:12px;font-size:12px;">{}</span>',
            color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'

    def calendly_connected(self, obj):
        if obj.is_calendly_connected:
            return format_html('<span style="color:#4caf50;">✅ Connected</span>')
        return format_html('<span style="color:#e53935;">❌ Not Connected</span>')
    calendly_connected.short_description = 'Calendly'

    @admin.action(description='Reset booking count to 0')
    def reset_booking_count(self, request, queryset):
        queryset.update(booking_count=0)
        self.message_user(request, 'Booking counts reset.', messages.SUCCESS)

    @admin.action(description='Deactivate selected executives')
    def deactivate_executives(self, request, queryset):
        queryset.update(status='inactive')
        self.message_user(request, 'Executives deactivated.', messages.SUCCESS)


# ── Booking Admin ─────────────────────────────────────────────────────────────

@admin.register(Booking)
class BookingAdmin(admin.ModelAdmin):
    list_display = [
        'invitee_name', 'invitee_email', 'studio', 'executive',
        'start_time_ist', 'status_badge', 'cancel_link', 'reschedule_link'
    ]
    list_filter = ['status', 'studio', 'executive', 'start_time']
    search_fields = ['invitee_name', 'invitee_email']
    readonly_fields = [
        'invitee_name', 'invitee_email', 'invitee_phone', 'invitee_pin_code',
        'start_time', 'timezone', 'studio', 'executive',
        'calendly_event_uri', 'calendly_invitee_uri',
        'cancel_url', 'reschedule_url', 'synced_at',
        'booked_at', 'updated_at', 'status'
    ]
    ordering = ['-start_time']
    date_hierarchy = 'start_time'

    def has_add_permission(self, request):
        """Disable manual booking creation - use Executive booking interface instead."""
        return False

    def start_time_ist(self, obj):
        ist = pytz.timezone('Asia/Kolkata')
        local = obj.start_time.astimezone(ist)
        return local.strftime('%d %b %Y, %I:%M %p IST')
    start_time_ist.short_description = 'Appointment (IST)'
    start_time_ist.admin_order_field = 'start_time'

    def status_badge(self, obj):
        color = '#4caf50' if obj.status == 'active' else '#e53935'
        return format_html(
            '<span style="background:{};color:white;padding:3px 10px;'
            'border-radius:12px;font-size:12px;">{}</span>',
            color, obj.get_status_display()
        )
    status_badge.short_description = 'Status'

    def cancel_link(self, obj):
        if obj.cancel_url:
            return format_html('<a href="{}" target="_blank">❌ Cancel</a>', obj.cancel_url)
        return '—'
    cancel_link.short_description = 'Cancel'

    def reschedule_link(self, obj):
        if obj.reschedule_url:
            return format_html('<a href="{}" target="_blank">🔄 Reschedule</a>', obj.reschedule_url)
        return '—'
    reschedule_link.short_description = 'Reschedule'
