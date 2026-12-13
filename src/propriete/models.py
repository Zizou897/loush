import math
from datetime import timedelta

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.db import models
from django.urls import reverse
from django.utils import timezone
from tinymce.models import HTMLField

# Create your models here.
from app.models import Convention
from core.constants import (
    PICTURE_PATH,
)


STATUS_CHOICES = (
    ("à vendre", "à vendre"),
    ("à louer", "à louer"),
)


class Photo(Convention):
    title = models.CharField(max_length=220, blank=True, null=True)
    picture = models.FileField(
        upload_to=PICTURE_PATH, max_length=200, blank=True, null=True
    )

    class Meta:
        verbose_name = "Photo des Proprietes"
        verbose_name_plural = "Photo des Proprietes"

    def __str__(self):
        return self.title


class TypePropriete(Convention):
    libele = models.CharField(max_length=200, blank=True, null=True)
    description = models.TextField(blank=True, null=True)

    class Meta:
        verbose_name = "Type de Propriété"
        verbose_name_plural = "Type de Propriétés"

    def __str__(self):
        return self.libele


class Localite(Convention):
    name = models.CharField(max_length=150, blank=True, null=True)
    longitude = models.CharField(max_length=150, blank=True, null=True)
    laltitude = models.CharField(max_length=150, blank=True, null=True)

    class Meta:
        verbose_name = "Localité"
        verbose_name_plural = "Localités"

    def __str__(self):
        return self.name


class CaracteristiqueMaison(Convention):
    libele = models.CharField(max_length=220, blank=True, null=True)

    class Meta:
        verbose_name = "Caratéristiques des Maisons"
        verbose_name_plural = "Caratéristiques des Maisons"

    def __str__(self):
        return self.libele


ETAT_CHOICES = (
    ("neuf", "Neuf"),
    ("bon", "Bon état"),
    ("renover", "À rénover"),
)

DISPONIBILITE_CHOICES = (
    ("disponible", "Disponible"),
    ("offre", "Offre en cours"),
    ("loue", "Loué"),
    ("vendu", "Vendu"),
)

# Suivi de l'annonce tant qu'elle n'est pas en ligne (en ligne = publish).
MODERATION_CHOICES = (
    ("brouillon", "Non publiée"),
    ("validation", "En validation"),
    ("corrections", "Corrections demandées"),
    ("refusee", "Refusée"),
    ("retiree", "Retirée"),
)


def private_storage():
    return FileSystemStorage(location=settings.PRIVATE_MEDIA_ROOT)


TRASH_DAYS = 30


class ProprietesQuerySet(models.QuerySet):
    def public(self):
        """Annonces visibles sur la marketplace (agences suspendues exclues)."""
        return (
            self.filter(publish=True)
            .exclude(agency__publish=False)
            .exclude(disponibilite__in=["loue", "vendu"])
        )


class ProprietesManager(models.Manager.from_queryset(ProprietesQuerySet)):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Proprietaire(Convention):
    nom = models.CharField(max_length=220, blank=True, null=True)
    agency = models.ForeignKey(
        "gestion.Agency",
        on_delete=models.PROTECT,
        related_name="proprietaires",
        null=True,
        blank=True,
    )
    phone = models.CharField("téléphone", max_length=40, blank=True)

    email = models.EmailField(max_length=254, blank=True, null=True)

    class Meta:
        verbose_name = "Propriétaire"
        verbose_name_plural = "Propriétaires"

    def __str__(self):
        return self.nom


class Proprietes(Convention):
    titre_annonce = models.CharField(max_length=220, blank=True, null=True)
    proprietaire = models.ForeignKey(
        Proprietaire,
        on_delete=models.PROTECT,
        related_name="proprietes",
        null=True,
        blank=True,
    )
    type_propriete = models.ForeignKey(
        TypePropriete, on_delete=models.PROTECT, related_name="type_propriete_related"
    )
    prix_propriete = models.PositiveIntegerField(blank=True, null=True)
    adresse_propriete = models.CharField(max_length=220, blank=True, null=True)
    localite = models.ForeignKey(
        Localite, on_delete=models.PROTECT, related_name="localite_propriete"
    )
    annee_construction = models.DateField(blank=True, null=True)
    nbre_chambre = models.PositiveIntegerField("chambres", default=0)
    nbre_salle_bain = models.PositiveIntegerField("douches", default=0)
    description = HTMLField(blank=True)
    status = models.CharField(max_length=15, choices=STATUS_CHOICES)
    caracteristique_speciale = models.ManyToManyField(CaracteristiqueMaison)
    pictures = models.ManyToManyField(Photo, blank=True)

    agency = models.ForeignKey(
        "gestion.Agency",
        verbose_name="agence",
        on_delete=models.PROTECT,
        related_name="proprietes",
        null=True,
        blank=True,
    )
    agent = models.ForeignKey(
        "gestion.AgencyMember",
        on_delete=models.SET_NULL,
        related_name="proprietes",
        null=True,
        blank=True,
    )
    reference = models.CharField("référence", max_length=30, blank=True)
    zone = models.CharField("zone ou secteur", max_length=80, blank=True)
    surface_parcelle = models.PositiveIntegerField("parcelle (m²)", blank=True, null=True)
    surface_habitable = models.PositiveIntegerField("habitable (m²)", blank=True, null=True)
    etat = models.CharField("état du bien", max_length=10, choices=ETAT_CHOICES, blank=True)
    caution_mois = models.PositiveSmallIntegerField("caution (mois)", blank=True, null=True)
    avance_mois = models.PositiveSmallIntegerField("avance (mois)", blank=True, null=True)
    commission_mois = models.PositiveSmallIntegerField(
        "commission (mois de loyer)", blank=True, null=True
    )
    disponibilite = models.CharField(
        "disponibilité", max_length=12, choices=DISPONIBILITE_CHOICES, default="disponible"
    )
    moderation = models.CharField(
        "suivi avant publication",
        max_length=12,
        choices=MODERATION_CHOICES,
        default="brouillon",
    )
    moderation_reason = models.CharField("motif", max_length=80, blank=True)
    moderation_note = models.TextField("message à l’agence", blank=True)
    controls = models.JSONField("contrôles manuels", default=dict, blank=True)
    corrections_count = models.PositiveSmallIntegerField(default=0, editable=False)
    submitted_at = models.DateTimeField("soumis le", blank=True, null=True)
    reviewed_at = models.DateTimeField("traité le", blank=True, null=True)
    published_at = models.DateTimeField("publié le", blank=True, null=True)
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="assigné à",
        on_delete=models.SET_NULL,
        related_name="reviewed_listings",
        blank=True,
        null=True,
    )
    doc_propriete = models.FileField(
        "pièce de propriété", upload_to="propriete", storage=private_storage, blank=True
    )
    doc_identite = models.FileField(
        "pièce d’identité du propriétaire",
        upload_to="identite",
        storage=private_storage,
        blank=True,
    )
    verified_at = models.DateField("vérifié le", blank=True, null=True)
    verified_by = models.CharField("vérifié par", max_length=120, blank=True)
    repere = models.CharField("repère pour la visite (privé)", max_length=220, blank=True)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    video_url = models.URLField("lien vidéo", blank=True)
    mandat = models.FileField(
        "mandat (PDF)", upload_to="mandats", storage=private_storage, blank=True
    )
    mandat_debut = models.DateField("début du mandat", blank=True, null=True)
    mandat_fin = models.DateField("fin du mandat", blank=True, null=True)
    vues = models.PositiveIntegerField(default=0, editable=False)
    deleted_at = models.DateTimeField("mis à la corbeille le", blank=True, null=True, editable=False)
    deleted_was_online = models.BooleanField(default=False, editable=False)

    # `objects` ignore la corbeille : le site, l'espace agence et le back-office
    # ne voient jamais un bien supprimé. `with_trash` donne accès à tout.
    objects = ProprietesManager()
    with_trash = ProprietesQuerySet.as_manager()

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        if not self.reference:
            self.reference = f"LS-{self.pk:05d}"
            type(self).objects.filter(pk=self.pk).update(reference=self.reference)

    def get_absolute_url(self):
        return reverse("home-detail-index", args=[self.pk])

    def trash(self):
        """Corbeille : le bien quitte la marketplace, supprimé pour de bon après 30 jours."""
        self.deleted_was_online = self.publish
        self.deleted_at = timezone.now()
        self.publish = False
        self.save(update_fields=["deleted_at", "deleted_was_online", "publish", "update_at"])

    def restore(self):
        """Sort le bien de la corbeille, remis en ligne s'il l'était avant."""
        self.publish = self.deleted_was_online
        self.deleted_at = None
        self.deleted_was_online = False
        self.save(update_fields=["deleted_at", "deleted_was_online", "publish", "update_at"])

    @property
    def trash_expires_at(self):
        return self.deleted_at + timedelta(days=TRASH_DAYS) if self.deleted_at else None

    @property
    def trash_days_left(self):
        if not self.deleted_at:
            return None
        left = self.trash_expires_at - timezone.now()
        return max(0, math.ceil(left.total_seconds() / 86400))

    @property
    def is_rental(self):
        return self.status == "à louer"

    @property
    def is_land(self):
        libele = (self.type_propriete.libele or "").lower()
        return "terrain" in libele or "parcelle" in libele

    @property
    def photos(self):
        """Photos avec fichier, dans l'ordre d'ajout (utilise le prefetch)."""
        return sorted((p for p in self.pictures.all() if p.picture), key=lambda p: p.pk)

    @property
    def cover(self):
        photos = self.photos
        return photos[0] if photos else None

    @property
    def lieu(self):
        return ", ".join(p for p in [str(self.localite), self.zone] if p)

    @property
    def price_short(self):
        """450000 -> « 450 k », pour les repères sur la carte."""
        price = self.prix_propriete
        if not price:
            return "?"
        if price >= 1_000_000:
            return f"{price / 1_000_000:g} M".replace(".", ",")
        return f"{round(price / 1000)} k"

    @property
    def coordinates(self):
        if self.latitude is not None and self.longitude is not None:
            return self.latitude, self.longitude
        try:
            return (
                float(str(self.localite.laltitude).replace(",", ".")),
                float(str(self.localite.longitude).replace(",", ".")),
            )
        except (TypeError, ValueError):
            return None

    @property
    def facts(self):
        """Repères clés affichés sur les cartes : liste de (icône, texte)."""
        facts = []
        if self.is_land:
            facts.append(("fence", "Terrain"))
        else:
            if self.nbre_chambre:
                icon = "bed_double" if self.nbre_chambre > 1 else "bed_single"
                facts.append((icon, f"{self.nbre_chambre} ch."))
            if self.nbre_salle_bain:
                plural = "s" if self.nbre_salle_bain > 1 else ""
                facts.append(("bath", f"{self.nbre_salle_bain} douche{plural}"))
        surface = self.surface_parcelle or self.surface_habitable
        if surface:
            facts.append(("ruler", f"{surface} m²"))
        return facts

    @property
    def is_new(self):
        return self.created_at >= timezone.now() - timedelta(days=7)

    class Meta:
        verbose_name = "Les Propriétés"
        verbose_name_plural = "Les Propriétés"

    def __str__(self):
        return self.titre_annonce or self.reference or f"Bien {self.pk}"
