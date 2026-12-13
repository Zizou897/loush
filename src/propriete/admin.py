from django.contrib import admin
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html

# Register your models here.
from propriete.models import (
    Proprietes,
    Photo,
    TypePropriete,
    Localite,
    CaracteristiqueMaison,
)


@admin.register(TypePropriete)
class TypeProprieteAdmin(admin.ModelAdmin):
    list_display = ("libele", "created_at", "publish")
    date_hierarchy = "created_at"
    list_per_page = 10
    list_editable = ["publish"]


@admin.register(Localite)
class LocaliteAdmin(admin.ModelAdmin):
    list_display = ("name", "longitude", "laltitude", "created_at", "publish")
    date_hierarchy = "created_at"
    list_per_page = 10
    list_editable = ["publish"]


@admin.register(Proprietes)
class ProprietesAdmin(admin.ModelAdmin):
    list_display = (
        "titre_annonce",
        "reference",
        "agency",
        "type_propriete",
        "prix_propriete",
        "status",
        "moderation",
        "verified_at",
        "publish",
    )
    list_filter = ("publish", "moderation", "status", "agency")
    search_fields = ("titre_annonce", "reference")
    date_hierarchy = "created_at"
    list_per_page = 20
    exclude = ("mandat",)
    readonly_fields = ("mandat_document", "vues")
    actions = ["publish_verified", "refuse", "unpublish"]

    @admin.display(description="Mandat du propriétaire")
    def mandat_document(self, obj):
        if not obj.pk or not obj.mandat:
            return "Aucun mandat joint"
        url = reverse("agence-bien-mandat", args=[obj.pk])
        return format_html('<a href="{}">Télécharger le mandat</a>', url)

    @admin.action(description="Publier après visite de vérification")
    def publish_verified(self, request, queryset):
        count = queryset.update(
            publish=True,
            published_at=timezone.now(),
            moderation_note="",
            verified_at=timezone.localdate(),
            verified_by=request.user.get_full_name() or "l’équipe LouhSira",
        )
        self.message_user(request, f"{count} annonce(s) publiée(s) et vérifiée(s).")

    @admin.action(description="Refuser (préciser ensuite le motif sur la fiche)")
    def refuse(self, request, queryset):
        count = queryset.update(publish=False, moderation="refusee", verified_at=None)
        self.message_user(request, f"{count} annonce(s) refusée(s).")

    @admin.action(description="Retirer de la marketplace")
    def unpublish(self, request, queryset):
        count = queryset.update(publish=False, moderation="retiree")
        self.message_user(request, f"{count} annonce(s) retirée(s).")


@admin.register(Photo)
class PhotoAdmin(admin.ModelAdmin):
    list_display = ("title",)
    date_hierarchy = "created_at"
    list_per_page = 10


@admin.register(CaracteristiqueMaison)
class CaracteristiqueMaisonAdmin(admin.ModelAdmin):
    list_display = ("libele", "created_at", "publish")
    date_hierarchy = "created_at"
    list_per_page = 10
    list_editable = ["publish"]
