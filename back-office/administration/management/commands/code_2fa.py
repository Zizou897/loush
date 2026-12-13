"""Développement uniquement : affiche le code à 6 chiffres d'un compte de test.

Utile pour essayer le back-office sans téléphone. Refusé en production.
"""

import time

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from administration import security
from administration.models import StaffProfile


class Command(BaseCommand):
    help = "Affiche le code de double authentification d'un compte (démonstration)."

    def add_arguments(self, parser):
        parser.add_argument("email")

    def handle(self, *args, **options):
        if settings.PRODUCTION or not settings.DEBUG:
            raise CommandError("Commande réservée au développement local.")
        profile = StaffProfile.objects.filter(user__username__iexact=options["email"]).first()
        if not profile or not profile.totp_secret:
            raise CommandError("Connectez-vous d’abord avec ce compte pour initialiser la clé.")
        step = security.current_step()
        left = security.PERIOD - int(time.time()) % security.PERIOD
        self.stdout.write(f"{security.code_at(profile.totp_secret, step)} (encore {left} s)")
