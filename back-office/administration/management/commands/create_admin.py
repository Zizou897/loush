"""Crée le premier super admin et affiche son lien d'activation.

    python manage.py create_admin --email prenom.nom@louhsira.com --name "Prénom Nom"
"""

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from administration.models import StaffProfile
from administration.views.system import activation_path


class Command(BaseCommand):
    help = "Crée un super admin du back-office."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)
        parser.add_argument("--name", default="")
        parser.add_argument("--url", default="http://127.0.0.1:8003", help="adresse du back-office")

    @transaction.atomic
    def handle(self, *args, **options):
        email = options["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists():
            raise CommandError("Un compte utilise déjà cette adresse.")
        first, _, last = options["name"].strip().partition(" ")
        user = User(username=email, email=email, first_name=first, last_name=last)
        user.set_unusable_password()
        user.save()
        StaffProfile.objects.create(user=user, role="super_admin")
        self.stdout.write("Compte créé. Lien d’activation (3 jours, une seule fois) :")
        self.stdout.write(options["url"].rstrip("/") + activation_path(user))
