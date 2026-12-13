"""Corbeille des biens : suppression définitive après TRASH_DAYS jours."""

from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from reserves.models import Reservation

from .models import TRASH_DAYS, Photo, Proprietes

FILE_FIELDS = ("mandat", "doc_propriete", "doc_identite")


def purge_expired(now=None):
    """Supprime pour de bon les biens en corbeille depuis plus de 30 jours.

    Un bien qui a un bail (historique de loyers) n'est jamais supprimé : il reste
    en corbeille et la fonction le signale. Retourne (supprimés, conservés).
    """
    now = now or timezone.now()
    expired = Proprietes.with_trash.filter(deleted_at__lt=now - timedelta(days=TRASH_DAYS))
    removed, kept = 0, []
    for item in expired:
        if item.leases.exists():
            kept.append(item)
            continue
        with transaction.atomic():
            photos = list(item.pictures.all())
            files = [getattr(item, name) for name in FILE_FIELDS]
            Reservation.objects.filter(propriete_reserve=item).delete()
            item.delete()
            for photo in photos:
                if not photo.proprietes_set.exists():
                    photo.picture.delete(save=False)
                    photo.delete()
        for stored in files:
            if stored:
                stored.delete(save=False)
        removed += 1
    return removed, kept
