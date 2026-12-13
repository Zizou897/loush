"""Remplit une base de DÉMONSTRATION vide avec les contenus de la maquette.

    python manage.py seed_demo --password <mot de passe>

Les numéros de téléphone sont volontairement factices (+226 00…).
"""

import secrets
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from gestion.models import Agency, AgencyMember, Lease, RentPayment
from gestion.services import month_start, shift_month
from propriete.models import (
    CaracteristiqueMaison,
    Localite,
    Photo,
    Proprietaire,
    Proprietes,
    TypePropriete,
)
from reserves.models import Reservation

LOCALITIES = {
    "Ouaga 2000": (12.3076, -1.5030),
    "Patte d’Oie": (12.3350, -1.5100),
    "Zone du Bois": (12.3750, -1.4990),
    "Koulouba": (12.3720, -1.5180),
    "Gounghin": (12.3650, -1.5420),
    "Tampouy": (12.4150, -1.5550),
    "Dassasgho": (12.3800, -1.4780),
    "Cissin": (12.3350, -1.5450),
    "Pissy": (12.3480, -1.5700),
    "Bassinko": (12.4500, -1.5800),
}
TYPES = [
    "Villa",
    "Mini-villa",
    "Appartement",
    "Chambre-salon",
    "Célibatorium",
    "Terrain",
    "Local commercial",
    "Immeuble",
]
EQUIPMENTS = [
    "Forage et château d’eau",
    "Cour pavée",
    "Garage",
    "Climatisation",
    "Logement de gardien",
    "Compteurs SONABEL et ONEA personnels",
    "Meublé",
    "Jardin",
]
AGENCIES = [
    ("Immo Faso Conseil", "Ouaga 2000", "+226 00 00 00 01", "1 h"),
    ("Kadiogo Habitat", "Patte d’Oie", "+226 00 00 00 02", "3 h"),
    ("Sahel Immobilier", "Zone du Bois", "+226 00 00 00 03", "2 h"),
    ("Wend-Panga Immo", "Gounghin", "+226 00 00 00 04", "4 h"),
]
VILLA = ["facade", "salon", "chambre", "cour", "cuisine", "duplex"]

# titre, type, quartier, prix, transaction, chambres, douches, parcelle, habitable,
# agence, photos, équipements, extra
LISTINGS = [
    ("Villa 4 chambres avec cour et forage", "Villa", "Ouaga 2000", 450000, "à louer", 4, 3, 450, 220, 0, VILLA, [0, 1, 2, 3, 4, 5], {"zone": "zone A", "vues": 1284}),
    ("Chambre-salon autonome, compteur personnel", "Chambre-salon", "Patte d’Oie", 65000, "à louer", 1, 1, 0, 32, 1, ["chambre-salon", "chambre"], [5], {}),
    ("Appartement 3 pièces meublé, 2e étage", "Appartement", "Zone du Bois", 300000, "à louer", 2, 2, 0, 95, 2, ["appartement", "salon", "cuisine"], [3, 6], {}),
    ("Parcelle de 300 m² avec PUH", "Terrain", "Bassinko", 9500000, "à vendre", 0, 0, 300, 0, 3, [], [], {}),
    ("Mini-villa 2 chambres, cour clôturée", "Mini-villa", "Tampouy", 125000, "à louer", 2, 1, 200, 70, 1, ["mini-villa", "chambre"], [1], {}),
    ("Célibatorium neuf avec eau et électricité", "Célibatorium", "Dassasgho", 45000, "à louer", 1, 1, 0, 24, 0, ["celibatorium"], [5], {"unverified": True}),
    ("Villa duplex 5 chambres à vendre", "Villa", "Koulouba", 85000000, "à vendre", 5, 4, 600, 350, 2, ["duplex", "salon", "chambre"], [1, 2, 7], {"vues": 2310}),
    ("Local commercial de 80 m² sur l’avenue", "Local commercial", "Gounghin", 350000, "à louer", 0, 1, 0, 80, 0, ["local"], [5], {"vues": 640}),
    ("Villa 3 chambres climatisées avec garage", "Villa", "Ouaga 2000", 380000, "à louer", 3, 2, 400, 180, 2, ["facade", "salon", "chambre"], [2, 3], {"zone": "zone C"}),
    ("Mini-villa 3 chambres, cour pavée et gardien", "Mini-villa", "Ouaga 2000", 275000, "à louer", 3, 2, 300, 130, 1, ["mini-villa", "cour"], [1, 4], {"zone": "zone B"}),
    ("Villa 5 chambres avec logement de gardien", "Villa", "Ouaga 2000", 500000, "à louer", 5, 4, 600, 300, 3, ["duplex", "salon"], [2, 4, 7], {"zone": "zone A"}),
]

# Biens loués par Immo Faso Conseil : titre, type, quartier, loyer, locataire, historique
# (une lettre par mois, du plus ancien au mois courant : P payé, M partiel, - rien)
RENTALS = [
    ("Appartement 3 pièces", "Appartement", "Zone du Bois", 300000, "Adama Nikiéma", "PPPPPP", "appartement"),
    ("Villa 4 chambres", "Villa", "Ouaga 2000", 450000, "Fatimata Kaboré", "PPPPPM", "facade"),
    ("Chambre-salon", "Chambre-salon", "Tampouy", 65000, "Rasmané Ilboudo", "PPPP--", "chambre-salon"),
    ("Mini-villa avec cour", "Mini-villa", "Cissin", 125000, "Salif Tapsoba", "PPPPPP", "mini-villa"),
    ("Célibatorium", "Célibatorium", "Dassasgho", 45000, "Clarisse Kiemdé", "PPPPPP", "celibatorium"),
    ("Local commercial", "Local commercial", "Gounghin", 350000, "Boubacar Sanou", "PPPMP-", "local"),
    ("Mini-villa 2 chambres", "Mini-villa", "Pissy", 150000, "Hamidou Kiemtoré", "PPPPPP", "mini-villa"),
]

LEADS = [
    ("Moussa Zongo", "nouveau", 0, "Demain", "Matin"),
    ("Aminata Sanou", "a_confirmer", 0, "Samedi", "Matin"),
    ("Paul Bationo", "rappele", 5, "Lundi", "Soir"),
    ("Jean Yaméogo", "confirmee", 7, "Samedi", "Après-midi"),
    ("Mariam Kiendrébéogo", "visite_faite", 0, "Lundi", "Matin"),
]


class Command(BaseCommand):
    help = "Crée des données de démonstration dans une base SQLite vide."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="mot de passe des comptes demo et admin")

    @transaction.atomic
    def handle(self, *args, **options):
        engine = settings.DATABASES["default"]["ENGINE"]
        if "sqlite" not in engine:
            raise CommandError("Réservé à une base SQLite de démonstration.")
        if Proprietes.objects.exists() or User.objects.exists():
            raise CommandError("La base n’est pas vide : rien n’a été modifié.")

        password = options["password"] or secrets.token_urlsafe(9)
        photos_dir = Path(settings.BASE_DIR) / "data" / "demo_photos"
        today = timezone.localdate()

        localities = {
            name: Localite.objects.create(
                name=name, laltitude=str(lat), longitude=str(lng), publish=True
            )
            for name, (lat, lng) in LOCALITIES.items()
        }
        types = {n: TypePropriete.objects.create(libele=n, publish=True) for n in TYPES}
        equipments = [
            CaracteristiqueMaison.objects.create(libele=n, publish=True) for n in EQUIPMENTS
        ]

        agencies = [
            Agency.objects.create(
                name=name,
                district=district,
                phone=phone,
                whatsapp=phone,
                response_time=delay,
                rccm=f"BF-OUA-DEMO-{index + 1:04d}",
                rccm_verified=True,
                partner_since=today - timedelta(days=260),
                publish=True,
            )
            for index, (name, district, phone, delay) in enumerate(AGENCIES)
        ]
        main = agencies[0]
        main.advisor_name = "Ibrahim Zongo"
        main.save(update_fields=["advisor_name"])

        members = []
        for username, first, last, role in (
            ("demo", "Awa", "Ouédraogo", "responsable"),
            ("issouf", "Issouf", "Sawadogo", "agent"),
            ("mariam", "Mariam", "Nikiéma", "agent"),
        ):
            user = User.objects.create_user(
                username,
                password=password if username == "demo" else None,
                first_name=first,
                last_name=last,
            )
            members.append(AgencyMember.objects.create(user=user, agency=main, role=role))
        User.objects.create_superuser("admin", "admin@example.com", password)
        owner = Proprietaire.objects.create(nom="Boukary Tiendrébéogo", agency=main)

        photo_cache = {}

        def photo(name):
            if name not in photo_cache:
                item = Photo(title=name.replace("-", " ").capitalize(), publish=True)
                content = ContentFile((photos_dir / f"{name}.jpg").read_bytes())
                item.picture.save(f"demo-{name}.jpg", content, save=True)
                photo_cache[name] = item
            return photo_cache[name]

        def listing(title, kind, place, price, tx, agency, names, **extra):
            item = Proprietes.objects.create(
                titre_annonce=title,
                type_propriete=types[kind],
                localite=localities[place],
                prix_propriete=price,
                status=tx,
                agency=agency,
                agent=members[len(title) % 3] if agency == main else None,
                proprietaire=owner if agency == main else None,
                **extra,
            )
            item.pictures.set([photo(n) for n in names])
            return item

        public = []
        for index, row in enumerate(LISTINGS):
            title, kind, place, price, tx, rooms, baths, plot, living, ag, names, equip, extra = row
            rental = tx == "à louer"
            verified = not extra.get("unverified")
            item = listing(
                title,
                kind,
                place,
                price,
                tx,
                agencies[ag],
                names,
                publish=True,
                published_at=timezone.now() - timedelta(days=index + 2),
                nbre_chambre=rooms,
                nbre_salle_bain=baths,
                surface_parcelle=plot or None,
                surface_habitable=living or None,
                zone=extra.get("zone", ""),
                etat="bon" if kind != "Terrain" else "",
                caution_mois=2 if rental else None,
                avance_mois=3 if rental else None,
                commission_mois=1 if rental else None,
                verified_at=today - timedelta(days=index + 2) if verified else None,
                verified_by="l’équipe LouhSira" if verified else "",
                vues=extra.get("vues", 0),
                description=(
                    "<p>Annonce de démonstration. "
                    f"{title}, quartier {place}. Contactez l’agence pour organiser une visite.</p>"
                ),
            )
            item.caracteristique_speciale.set([equipments[i] for i in equip])
            public.append(item)
        # La première annonce doit rester la plus récente (mise en avant à l'accueil)
        Proprietes.objects.filter(pk=public[0].pk).update(created_at=timezone.now())

        mandate = ContentFile(b"%PDF-1.4\n% mandat de demonstration\n%%EOF\n")
        public[0].mandat.save("mandat-demo.pdf", mandate, save=True)

        listing("Mini-villa 2 chambres à Tampouy (nouvelle)", "Mini-villa", "Tampouy", 130000, "à louer", main, ["mini-villa"], moderation="validation", submitted_at=timezone.now() - timedelta(hours=3), nbre_chambre=2, nbre_salle_bain=1)
        listing("Studio à Dassasgho", "Célibatorium", "Dassasgho", 40000, "à louer", main, ["celibatorium"], moderation="refusee", moderation_note="Photos floues, à reprendre", nbre_chambre=1)
        listing("Parcelle d’angle à Bassinko", "Terrain", "Bassinko", 7000000, "à vendre", main, [], surface_parcelle=250)

        current = month_start(today)
        for position, (title, kind, place, rent, tenant, history, picture) in enumerate(RENTALS):
            item = listing(title, kind, place, rent, "à louer", main, [picture], publish=False, disponibilite="loue", moderation="retiree")
            lease = Lease.objects.create(
                bien=item,
                tenant_name=tenant,
                tenant_phone=f"+226 00 00 01 {position + 10}",
                monthly_rent=rent,
                due_day=1,
                start_date=shift_month(current, -5),
            )
            for offset, mark in zip(range(-5, 1), history):
                if mark == "-":
                    continue
                period = shift_month(current, offset)
                RentPayment.objects.create(
                    lease=lease,
                    period=period,
                    amount_due=rent,
                    amount_paid=rent if mark == "P" else rent // 2,
                    method=("orange", "moov", "especes", "virement")[position % 4],
                    paid_on=min(period + timedelta(days=position % 4), today),
                )

        mine = [item for item in public if item.agency_id == main.pk]
        for index, (name, status, _, day, slot) in enumerate(LEADS):
            lead = Reservation.objects.create(
                name_of_reserver=name,
                phone=f"+226 00 00 02 {index + 10}",
                propriete_reserve=mine[index % len(mine)],
                visit_date=day,
                visit_slot=slot,
                lead_status=status,
                assigned_to=None if status == "nouveau" else members[index % 3],
            )
            Reservation.objects.filter(pk=lead.pk).update(
                created_at=timezone.now() - timedelta(hours=5 * index)
            )

        self.stdout.write(self.style.SUCCESS("Données de démonstration créées."))
        self.stdout.write(f"Espace agence : demo / {password}")
        self.stdout.write(f"Administration : admin / {password}")
