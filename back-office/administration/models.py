from django.conf import settings
from django.db import models

from core.utils import initials

from .permissions import ROLES


class StaffProfile(models.Model):
    """Accès d'un membre de l'équipe LouhSira au back-office."""

    # db_constraint=False : le site public ignore ce modèle et ne doit pas être
    # bloqué s'il supprime un utilisateur.
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="staff_profile",
        db_constraint=False,
    )
    role = models.CharField("rôle", max_length=12, choices=ROLES, default="moderateur")
    phone = models.CharField("WhatsApp", max_length=30, blank=True)
    totp_secret = models.CharField(max_length=64, blank=True)
    totp_confirmed = models.BooleanField(default=False)
    totp_last_step = models.BigIntegerField(default=0)
    backup_codes = models.JSONField(default=list, blank=True)
    failed_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Membre de l’équipe"

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.user.get_full_name() or self.user.get_username()

    @property
    def initials(self):
        return initials(self.display_name)


class AuditEntry(models.Model):
    """Journal des décisions. Une entrée écrite ne se modifie pas."""

    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="audit_entries",
        db_constraint=False,
    )
    actor_name = models.CharField(max_length=150)
    action = models.CharField(max_length=300)
    reference = models.CharField(max_length=60, blank=True, db_index=True)
    url = models.CharField(max_length=200, blank=True)
    icon = models.CharField(max_length=30, default="check")
    ip = models.GenericIPAddressField(blank=True, null=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        verbose_name = "Entrée du journal"

    def __str__(self):
        return f"{self.actor_name} {self.action}"

    def save(self, *args, **kwargs):
        if self.pk and not self._state.adding:
            raise ValueError("Le journal d’audit ne se modifie pas.")
        super().save(*args, **kwargs)


class IpBlock(models.Model):
    """Adresse IP surveillée : échecs de connexion récents et bannissement éventuel."""

    ip = models.GenericIPAddressField(unique=True)
    failures = models.PositiveSmallIntegerField(default=0)
    window_start = models.DateTimeField(blank=True, null=True)
    banned_until = models.DateTimeField(blank=True, null=True, db_index=True)
    reason = models.CharField(max_length=120, blank=True)
    last_email = models.CharField(max_length=254, blank=True)
    hits = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Adresse IP surveillée"

    def __str__(self):
        return self.ip
