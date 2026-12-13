from django.contrib import admin
from .models import Alert, ContactUs, Reservation

# Register your models here.


@admin.register(Reservation)
class ReservationAdmin(admin.ModelAdmin):
    list_display = (
        "name_of_reserver",
        "phone",
        "propriete_reserve",
        "visit_date",
        "lead_status",
        "created_at",
    )
    list_filter = ("lead_status",)

    date_hierarchy = "created_at"
    list_per_page = 10


@admin.register(ContactUs)
class ContactUsAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "subject",
        "email",
    )

    date_hierarchy = "created_at"
    list_per_page = 10


@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):
    list_display = ("phone", "localite", "type_propriete", "budget_max", "created_at")
    list_filter = ("localite",)
