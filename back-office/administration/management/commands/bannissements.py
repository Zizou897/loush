"""Adresses IP bannies du back-office.

    python manage.py bannissements                 liste des bannissements en cours
    python manage.py bannissements --lever 1.2.3.4 lève le bannissement d'une IP
    python manage.py bannissements --lever-tout    lève tous les bannissements
"""

from django.core.management.base import BaseCommand
from django.utils import timezone

from administration.models import IpBlock


class Command(BaseCommand):
    help = "Liste ou lève les bannissements d'adresses IP du back-office."

    def add_arguments(self, parser):
        parser.add_argument("--lever", metavar="IP")
        parser.add_argument("--lever-tout", action="store_true")

    def handle(self, *args, **options):
        if options["lever_tout"]:
            count = IpBlock.objects.all().delete()[0]
            self.stdout.write(f"{count} adresse(s) libérée(s).")
            return
        if options["lever"]:
            count = IpBlock.objects.filter(ip=options["lever"]).delete()[0]
            self.stdout.write("Bannissement levé." if count else "Cette adresse n’était pas bannie.")
            return
        active = IpBlock.objects.filter(banned_until__gt=timezone.now()).order_by("-banned_until")
        if not active:
            self.stdout.write("Aucune adresse bannie.")
        for block in active:
            until = timezone.localtime(block.banned_until).strftime("%d/%m/%Y %H:%M")
            self.stdout.write(
                f"{block.ip:<40} jusqu’au {until}  {block.reason}  "
                f"[{block.last_email or '-'}]  {block.hits} requête(s) bloquée(s)"
            )
