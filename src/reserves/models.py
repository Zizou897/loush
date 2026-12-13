from django.db import models
from app.models import Convention
from propriete.models import Proprietes

LEAD_STATUS_CHOICES = (
    ("nouveau", "Nouveau"),
    ("a_confirmer", "À confirmer"),
    ("rappele", "Rappelé"),
    ("confirmee", "Visite confirmée"),
    ("visite_faite", "Visite faite"),
    ("sans_suite", "Sans suite"),
)


class Reservation(Convention):
    name_of_reserver = models.CharField(max_length=200, blank=True, null=True)
    phone = models.CharField(max_length=200, blank=True, null=True)
    email = models.EmailField(max_length=254, blank=True)
    propriete_reserve = models.ForeignKey(
        Proprietes, on_delete=models.DO_NOTHING, related_name="reserve_propriete"
    )

    visit_date = models.CharField("date souhaitée", max_length=60, blank=True)
    visit_slot = models.CharField("moment", max_length=30, blank=True)
    lead_status = models.CharField(
        "suivi", max_length=12, choices=LEAD_STATUS_CHOICES, default="nouveau"
    )
    assigned_to = models.ForeignKey(
        "gestion.AgencyMember",
        verbose_name="agent",
        on_delete=models.SET_NULL,
        related_name="leads",
        null=True,
        blank=True,
    )

    class Meta:
        verbose_name = "Demande de visite"
        verbose_name_plural = "Demandes de visite"

    def __str__(self):
        return self.name_of_reserver or f"Demande {self.pk}"


class Alert(Convention):
    """Alerte WhatsApp sur les nouvelles annonces."""

    phone = models.CharField("numéro WhatsApp", max_length=40)
    transaction = models.CharField(max_length=12, blank=True)
    localite = models.ForeignKey(
        "propriete.Localite", on_delete=models.SET_NULL, null=True, blank=True
    )
    type_propriete = models.ForeignKey(
        "propriete.TypePropriete", on_delete=models.SET_NULL, null=True, blank=True
    )
    budget_max = models.PositiveIntegerField("budget maximum", null=True, blank=True)
    chambres_min = models.PositiveSmallIntegerField("chambres minimum", null=True, blank=True)

    class Meta:
        verbose_name = "Alerte WhatsApp"
        verbose_name_plural = "Alertes WhatsApp"

    def __str__(self):
        return self.phone


class ContactUs(Convention):
    name = models.CharField(max_length=200, blank=True, null=True)
    email = models.EmailField(max_length=254, blank=True, null=True)
    subject = models.CharField(max_length=200, blank=True, null=True)
    message = models.CharField(max_length=200, blank=True, null=True)

    class Meta:
        verbose_name = "Nous Contacter"
        verbose_name_plural = "Nous Contacter"

    def __str__(self):
        return self.name
