"""Supprime définitivement les biens en corbeille depuis plus de 30 jours.

    python manage.py purge_corbeille

À lancer chaque jour (minuteur systemd ou cron).
"""

from django.core.management.base import BaseCommand

from propriete.corbeille import purge_expired


class Command(BaseCommand):
    help = "Supprime les biens en corbeille depuis plus de 30 jours."

    def handle(self, *args, **options):
        removed, kept = purge_expired()
        self.stdout.write(f"{removed} bien(s) supprimé(s) définitivement.")
        for item in kept:
            self.stdout.write(f"Conservé (a des baux) : {item.reference} {item.titre_annonce}")
