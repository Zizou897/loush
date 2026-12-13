from django.contrib import admin

from .models import Agency, AgencyMember, Lease, RentPayment


class MemberInline(admin.TabularInline):
    model = AgencyMember
    extra = 0
    autocomplete_fields = ["user"]


@admin.register(Agency)
class AgencyAdmin(admin.ModelAdmin):
    list_display = ("name", "city", "phone", "rccm_verified", "publish")
    list_editable = ["publish"]
    search_fields = ("name", "rccm")
    inlines = [MemberInline]


@admin.register(Lease)
class LeaseAdmin(admin.ModelAdmin):
    list_display = ("tenant_name", "bien", "monthly_rent", "start_date", "end_date")
    search_fields = ("tenant_name",)
    list_filter = ("bien__agency",)


@admin.register(RentPayment)
class RentPaymentAdmin(admin.ModelAdmin):
    list_display = ("lease", "period", "amount_due", "amount_paid", "method", "paid_on")
    list_filter = ("lease__bien__agency", "period")
