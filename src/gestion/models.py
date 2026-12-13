from datetime import date, timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone

from app.models import Convention
from core.utils import initials, whatsapp_digits

# Délai après l'échéance au-delà duquel un loyer est considéré impayé.
GRACE_DAYS = 5

ROLE_CHOICES = (
    ("responsable", "Responsable d’agence"),
    ("agent", "Agent immobilier"),
)

METHOD_CHOICES = (
    ("orange", "Orange Money"),
    ("moov", "Moov Money"),
    ("especes", "Espèces"),
    ("virement", "Virement"),
)


class Agency(Convention):
    """Agence partenaire disposant d'un espace de gestion."""

    name = models.CharField("nom", max_length=150)
    city = models.CharField("ville", max_length=80, default="Ouagadougou")
    district = models.CharField("quartier", max_length=80, blank=True)
    phone = models.CharField("téléphone", max_length=40, blank=True)
    whatsapp = models.CharField(max_length=40, blank=True)
    email = models.EmailField(blank=True)
    rccm = models.CharField("RCCM", max_length=60, blank=True)
    rccm_verified = models.BooleanField("RCCM vérifié", default=False)
    partner_since = models.DateField("partenaire depuis", null=True, blank=True)
    response_time = models.CharField("délai de réponse", max_length=30, blank=True)
    advisor_name = models.CharField("conseiller LouhSira", max_length=120, blank=True)
    advisor_phone = models.CharField("téléphone du conseiller", max_length=40, blank=True)
    suspended_reason = models.CharField("motif de suspension", max_length=220, blank=True)

    class Meta:
        verbose_name = "Agence partenaire"
        verbose_name_plural = "Agences partenaires"
        ordering = ["name"]

    def __str__(self):
        return self.name

    @property
    def initials(self):
        return initials(self.name)

    @property
    def whatsapp_number(self):
        return whatsapp_digits(self.whatsapp or self.phone)


class AgencyMember(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="compte",
        on_delete=models.CASCADE,
        related_name="agency_member",
    )
    agency = models.ForeignKey(Agency, on_delete=models.CASCADE, related_name="members")
    role = models.CharField("rôle", max_length=15, choices=ROLE_CHOICES, default="agent")
    phone = models.CharField("téléphone", max_length=40, blank=True)

    class Meta:
        verbose_name = "Membre d’agence"
        verbose_name_plural = "Membres d’agence"

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.get_username()

    @property
    def initials(self):
        return initials(self.display_name)


class Lease(models.Model):
    """Bail : un locataire dans un bien géré par une agence."""

    bien = models.ForeignKey(
        "propriete.Proprietes",
        verbose_name="bien",
        on_delete=models.PROTECT,
        related_name="leases",
    )
    tenant_name = models.CharField("locataire", max_length=150)
    tenant_phone = models.CharField("téléphone WhatsApp", max_length=40, blank=True)
    monthly_rent = models.PositiveIntegerField("loyer mensuel")
    due_day = models.PositiveSmallIntegerField("jour d’échéance", default=1)
    start_date = models.DateField("début")
    end_date = models.DateField("fin", null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Bail"
        verbose_name_plural = "Baux"
        ordering = ["tenant_name"]

    def __str__(self):
        return f"{self.tenant_name} - {self.bien}"

    @property
    def tenant_whatsapp(self):
        return whatsapp_digits(self.tenant_phone)

    def due_date(self, period):
        return date(period.year, period.month, min(max(self.due_day, 1), 28))

    def is_late(self, period, today=None):
        today = today or timezone.localdate()
        return today > self.due_date(period) + timedelta(days=GRACE_DAYS)


class RentPayment(models.Model):
    lease = models.ForeignKey(
        Lease, verbose_name="bail", on_delete=models.PROTECT, related_name="payments"
    )
    period = models.DateField("mois concerné")
    amount_due = models.PositiveIntegerField("montant dû")
    amount_paid = models.PositiveIntegerField("montant reçu", default=0)
    method = models.CharField("moyen", max_length=10, choices=METHOD_CHOICES, blank=True)
    paid_on = models.DateField("reçu le", null=True, blank=True)
    sent_at = models.DateTimeField("quittance envoyée le", null=True, blank=True)

    class Meta:
        verbose_name = "Paiement de loyer"
        verbose_name_plural = "Paiements de loyers"
        ordering = ["-period"]
        constraints = [
            models.UniqueConstraint(fields=["lease", "period"], name="unique_lease_period")
        ]

    def __str__(self):
        return f"{self.lease.tenant_name} {self.period:%m/%Y}"

    @property
    def remaining(self):
        return max(self.amount_due - self.amount_paid, 0)

    @property
    def is_settled(self):
        return self.amount_paid >= self.amount_due

    @property
    def receipt_number(self):
        return f"Q-{self.period:%Y-%m}-{self.pk:04d}"


KIND_CHOICES = (("location", "Location"), ("vente", "Vente"))

COMMISSION_STATUS = (
    ("a_facturer", "À facturer"),
    ("facturee", "Facturée"),
    ("encaissee", "Encaissée"),
    ("annulee", "Annulée"),
)


class CommissionRate(models.Model):
    """Barème appliqué à toutes les agences (une seule ligne)."""

    location_pct = models.DecimalField(
        "location (% du premier loyer)", max_digits=5, decimal_places=2, default=10
    )
    vente_pct = models.DecimalField(
        "vente (% du prix)", max_digits=5, decimal_places=2, default=2
    )
    invoice_days = models.PositiveSmallIntegerField("délai de paiement (jours)", default=15)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Barème de commission"
        verbose_name_plural = "Barème de commission"

    def __str__(self):
        return f"Location {self.location_pct} %, vente {self.vente_pct} %"

    @classmethod
    def current(cls):
        return cls.objects.order_by("pk").first() or cls.objects.create()


class Commission(models.Model):
    """Commission due à LouhSira pour une location ou une vente conclue."""

    agency = models.ForeignKey(Agency, on_delete=models.PROTECT, related_name="commissions")
    listing = models.ForeignKey(
        "propriete.Proprietes",
        verbose_name="bien",
        on_delete=models.SET_NULL,
        related_name="commissions",
        blank=True,
        null=True,
    )
    listing_label = models.CharField("intitulé du bien", max_length=220)
    reference = models.CharField("référence", max_length=30, blank=True)
    kind = models.CharField("type", max_length=10, choices=KIND_CHOICES)
    amount = models.PositiveBigIntegerField("loyer ou prix")
    rate = models.DecimalField("taux (%)", max_digits=5, decimal_places=2)
    commission = models.PositiveBigIntegerField("commission")
    concluded_on = models.DateField("conclue le")
    status = models.CharField(
        "statut", max_length=12, choices=COMMISSION_STATUS, default="a_facturer"
    )
    invoice_number = models.CharField("facture", max_length=20, blank=True)
    invoiced_on = models.DateField("facturée le", blank=True, null=True)
    due_on = models.DateField("échéance", blank=True, null=True)
    paid_on = models.DateField("encaissée le", blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Commission"
        ordering = ["-concluded_on", "-pk"]

    def __str__(self):
        return f"{self.agency} - {self.listing_label}"

    @property
    def is_late(self):
        return (
            self.status == "facturee"
            and self.due_on is not None
            and self.due_on < timezone.localdate()
        )
