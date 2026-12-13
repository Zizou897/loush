"""Données de DÉMONSTRATION du back-office (après `seed_demo` dans ../src).

    python manage.py seed_backoffice_demo --password <mot de passe>

Ajoute des comptes d'équipe, des dossiers de partenariat, des annonces à valider
et quelques commissions. La double authentification reste à activer à la
première connexion.
"""

import secrets
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from administration.models import AuditEntry, StaffProfile
from gestion.models import Agency, Commission
from gestion.services import commission_amount
from partenariat.models import AgencyRealEstate
from propriete.models import Photo, Proprietes

STAFF = [
    ("ibrahim@demo.louhsira", "Ibrahim", "Zongo", "super_admin"),
    ("aicha@demo.louhsira", "Aïcha", "Kaboré", "moderateur"),
    ("moussa@demo.louhsira", "Moussa", "Sawadogo", "conseiller"),
    ("fatim@demo.louhsira", "Fatim", "Compaoré", "finance"),
]


class Command(BaseCommand):
    help = "Crée les données de démonstration du back-office."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="mot de passe des comptes d'équipe")

    @transaction.atomic
    def handle(self, *args, **options):
        if settings.PRODUCTION or "sqlite" not in settings.DATABASES["default"]["ENGINE"]:
            raise CommandError("Réservé à une base SQLite de démonstration.")
        if StaffProfile.objects.exists():
            raise CommandError("Le back-office a déjà des comptes : rien n’a été modifié.")
        main = Agency.objects.filter(name="Immo Faso Conseil").first()
        if not main:
            raise CommandError("Lancez d’abord `seed_demo` dans ../src.")

        password = options["password"] or secrets.token_urlsafe(9)
        now = timezone.now()
        today = timezone.localdate()

        team = {}
        for email, first, last, role in STAFF:
            user = User.objects.create_user(email, email=email, password=password,
                                            first_name=first, last_name=last)
            StaffProfile.objects.create(user=user, role=role)
            team[role] = user

        # Dossiers de partenariat à différentes étapes
        for name, city, person, phone, stage, rccm in (
            ("Lumière Bâtisseurs", "Bobo-Dioulasso", "Idrissa Traoré", "+226 00 00 03 01", "recue", ""),
            ("Nafa Immobilier", "Ouagadougou", "Rasmané Ilboudo", "+226 00 00 03 02", "documents", ""),
            ("Zogona Résidences", "Ouagadougou", "Awa Compaoré", "+226 00 00 03 03", "formation", "BF-OUA-DEMO-0099"),
        ):
            AgencyRealEstate.objects.create(
                name_agency=name,
                city=city,
                name_representative=person,
                phone=phone,
                email=f"contact@{name.split()[0].lower().replace('è', 'e')}.demo",
                function="Directeur ou directrice",
                portfolio="20 à 100",
                stage=stage,
                rccm=rccm,
                advisor=team["conseiller"] if stage != "recue" else None,
                training_at=now + timedelta(days=3) if stage == "formation" else None,
            )

        # Annonces à valider, avec pièces jointes factices
        pdf = b"%PDF-1.4\n% document de demonstration\n%%EOF\n"

        def photos_of(names):
            found = []
            for name in names:
                item = Photo.objects.filter(picture__contains=f"demo-{name}").first()
                if item:
                    found.append(item)
                    continue
                source = settings.SRC_DIR / "data" / "demo_photos" / f"{name}.jpg"
                item = Photo(title=name.replace("-", " ").capitalize(), publish=True)
                item.picture.save(f"demo-{name}.jpg", ContentFile(source.read_bytes()), save=True)
                found.append(item)
            return found

        template = Proprietes.objects.filter(titre_annonce__startswith="Villa 3 chambres").first()

        def pending(title, price, hours, names, reviewer=None, complete=True, **extra):
            item = Proprietes.objects.create(
                titre_annonce=title,
                type_propriete=template.type_propriete,
                localite=template.localite,
                agency=main,
                agent=main.members.first(),
                prix_propriete=price,
                status="à louer",
                moderation="validation",
                submitted_at=now - timedelta(hours=hours),
                reviewer=reviewer,
                nbre_chambre=3,
                nbre_salle_bain=2,
                surface_parcelle=400,
                zone="zone C",
                repere="À 200 m du rond-point",
                caution_mois=2,
                avance_mois=3,
                commission_mois=1,
                description=f"<p>Annonce de démonstration. {title}.</p>",
                **extra,
            )
            item.pictures.set(photos_of(names))
            item.mandat.save("mandat.pdf", ContentFile(pdf), save=False)
            item.mandat_debut = today - timedelta(days=60)
            item.mandat_fin = today + timedelta(days=300)
            if complete:
                item.doc_propriete.save("propriete.pdf", ContentFile(pdf), save=False)
            item.save()
            return item

        full = ["facade", "salon", "chambre", "cour", "cuisine", "duplex"]
        pending("Villa 3 chambres climatisées avec jardin", 390000, 5, full, team["moderateur"])
        pending("Villa moderne 4 chambres avec étage", 600000, 30, full[:3], complete=False)
        # Contrôles déjà cochés : prête pour la publication groupée
        pending("Appartement 2 pièces meublé", 220000, 26, full[::-1], team["moderateur"],
                controls={k: True for k in ("photos_nettes", "prix", "localisation", "mandat", "propriete")})

        # Commissions sur les transactions passées
        rented = list(Proprietes.objects.filter(agency=main, disponibilite="loue").order_by("pk"))
        states = ["encaissee", "encaissee", "facturee", "facturee", "a_facturer", "a_facturer"]
        number = 0
        for index, (listing, status) in enumerate(zip(rented, states)):
            concluded = today - timedelta(days=[40, 25, 30, 6, 1, 0][index])
            item = Commission(
                agency=main,
                listing=listing,
                listing_label=listing.titre_annonce,
                reference=listing.reference,
                kind="location",
                amount=listing.prix_propriete,
                rate=Decimal("10"),
                commission=commission_amount(listing.prix_propriete, 10),
                concluded_on=concluded,
                status=status,
            )
            if status != "a_facturer":
                number += 1
                item.invoice_number = f"F-{today.year}-{number:04d}"
                item.invoiced_on = concluded
                item.due_on = concluded + timedelta(days=15)
                if status == "encaissee":
                    item.paid_on = concluded + timedelta(days=5)
            item.save()

        for user, action, icon in (
            (team["moderateur"], "a publié « Local commercial de 80 m² sur l’avenue »", "check"),
            (team["conseiller"], "a passé Zogona Résidences à l’étape « Formation planifiée »", "building_2"),
        ):
            AuditEntry.objects.create(actor=user, actor_name=user.get_full_name(), action=action, icon=icon)

        self.stdout.write(self.style.SUCCESS("Back-office de démonstration prêt."))
        self.stdout.write("Comptes : " + ", ".join(email for email, *_ in STAFF))
        self.stdout.write(f"Mot de passe : {password}")
