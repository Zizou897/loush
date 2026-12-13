"""Annonces d'exemple pour ne pas laisser la marketplace vide au lancement.

    python manage.py seed_vitrine            # crée l'agence Djona et ses annonces
    python manage.py seed_vitrine --supprimer  # retire toutes les annonces d'exemple

Sûre en production : elle n'efface rien d'existant, ne touche qu'aux annonces
marquées « vitrine » et peut être relancée sans créer de doublons. Les annonces
d'exemple se retirent aussi une par une depuis l'espace agence (bouton « Retirer »).
"""

from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from gestion.models import Agency, AgencyMember
from app.context_processors import DEFAULT_EMAIL, DEFAULT_PHONE
from gestion.onboarding import activation_path
from propriete.models import (
    CaracteristiqueMaison,
    Localite,
    Photo,
    Proprietes,
    TypePropriete,
)

MARK = "vitrine"
AGENCY_RCCM = "BF-OUA-VITRINE-DJONA"
MEMBER_LOGIN = "djona@louhsira.com"

LOCALITIES = {
    "Ouaga 2000": (12.3076, -1.5030),
    "Patte d’Oie": (12.3350, -1.5100),
    "Zone du Bois": (12.3750, -1.4990),
    "Tampouy": (12.4150, -1.5550),
    "Dassasgho": (12.3800, -1.4780),
    "Gounghin": (12.3650, -1.5420),
    "Bassinko": (12.4500, -1.5800),
}
TYPES = ["Villa", "Mini-villa", "Appartement", "Chambre-salon", "Terrain", "Local commercial"]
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

# titre, type, quartier, prix, transaction, chambres, douches, parcelle, habitable,
# photos (dans src/data/demo_photos), équipements (indices), zone, caution, avance
LISTINGS = [
    ("Villa 4 chambres avec cour et forage", "Villa", "Ouaga 2000", 450000, "à louer", 4, 3, 450, 220, ["facade", "salon", "chambre", "cour", "cuisine"], [0, 1, 2], "zone A", 2, 3),
    ("Appartement 3 pièces meublé, 2e étage", "Appartement", "Zone du Bois", 300000, "à louer", 2, 2, 0, 95, ["appartement", "salon", "cuisine"], [3, 6], "", 2, 3),
    ("Mini-villa 2 chambres, cour clôturée", "Mini-villa", "Tampouy", 125000, "à louer", 2, 1, 200, 70, ["mini-villa", "chambre", "cour"], [5, 1], "", 2, 3),
    ("Chambre-salon autonome, compteur personnel", "Chambre-salon", "Patte d’Oie", 65000, "à louer", 1, 1, 0, 32, ["chambre-salon", "chambre"], [5], "", 2, 2),
    ("Villa duplex 5 chambres à vendre", "Villa", "Ouaga 2000", 85000000, "à vendre", 5, 4, 600, 350, ["duplex", "salon", "chambre", "cuisine"], [2, 7, 4], "zone B", None, None),
    ("Mini-villa 3 chambres à vendre, cour pavée", "Mini-villa", "Dassasgho", 32000000, "à vendre", 3, 2, 300, 130, ["mini-villa", "cour", "salon"], [1, 4], "", None, None),
    ("Parcelle de 300 m² avec PUH", "Terrain", "Bassinko", 9500000, "à vendre", 0, 0, 300, 0, [], [], "", None, None),
    ("Local commercial de 80 m² sur l’avenue", "Local commercial", "Gounghin", 350000, "à louer", 0, 1, 0, 80, ["local"], [], "", 2, 3),
]


class Command(BaseCommand):
    help = "Crée (ou retire avec --supprimer) les annonces d'exemple de l'agence Djona."

    def add_arguments(self, parser):
        parser.add_argument("--supprimer", action="store_true", help="supprime les annonces d'exemple")

    @transaction.atomic
    def handle(self, *args, **options):
        if options["supprimer"]:
            return self.remove()
        return self.create()

    # ------------------------------------------------------------------

    def remove(self):
        items = Proprietes.with_trash.filter(controls__vitrine=True)
        count = items.count()
        photos = list(Photo.objects.filter(proprietes__in=items).distinct())
        items.delete()
        for photo in photos:
            if not photo.proprietes_set.exists():
                photo.picture.delete(save=False)
                photo.delete()
        self.stdout.write(self.style.SUCCESS(f"{count} annonce(s) d’exemple supprimée(s)."))

    def create(self):
        if Proprietes.with_trash.filter(controls__vitrine=True).exists():
            self.stdout.write("Les annonces d’exemple existent déjà : rien à faire.")
            return

        photos_dir = Path(settings.BASE_DIR) / "data" / "demo_photos"
        today = timezone.localdate()
        agency_contact = DEFAULT_PHONE  # les demandes arrivent chez LouhSira

        localities = {}
        for name, (lat, lng) in LOCALITIES.items():
            localities[name] = Localite.objects.filter(name=name).first() or Localite.objects.create(
                name=name, laltitude=str(lat), longitude=str(lng), publish=True
            )
        types = {}
        for label in TYPES:
            types[label] = TypePropriete.objects.filter(libele=label).first() or TypePropriete.objects.create(
                libele=label, publish=True
            )
        equipments = []
        for label in EQUIPMENTS:
            equipments.append(
                CaracteristiqueMaison.objects.filter(libele=label).first()
                or CaracteristiqueMaison.objects.create(libele=label, publish=True)
            )

        agency = Agency.objects.filter(rccm=AGENCY_RCCM).first() or Agency.objects.create(
            name="Djona Immobilier",
            district="Ouaga 2000",
            phone=agency_contact,
            whatsapp=agency_contact,
            email=DEFAULT_EMAIL,
            response_time="1 h",
            rccm=AGENCY_RCCM,
            rccm_verified=True,
            partner_since=today,
            advisor_name="L’équipe LouhSira",
            publish=True,
        )

        member_user = User.objects.filter(username=MEMBER_LOGIN).first()
        if member_user is None:
            member_user = User(
                username=MEMBER_LOGIN, email=MEMBER_LOGIN, first_name="Djona", last_name="Immobilier"
            )
            member_user.set_unusable_password()
            member_user.save()
            AgencyMember.objects.create(user=member_user, agency=agency, role="responsable")
        member = AgencyMember.objects.get(user=member_user)

        cache = {}

        def photo(name):
            if name not in cache:
                item = Photo(title=name.replace("-", " ").capitalize(), publish=True)
                item.picture.save(
                    f"vitrine-{name}.jpg", ContentFile((photos_dir / f"{name}.jpg").read_bytes()), save=True
                )
                cache[name] = item
            return cache[name]

        for index, row in enumerate(LISTINGS):
            title, kind, place, price, tx, rooms, baths, plot, living, names, equip, zone, deposit, advance = row
            rental = tx == "à louer"
            lat, lng = LOCALITIES[place]
            # léger décalage pour que les biens d'un même quartier ne se superposent pas
            lat += (index % 4) * 0.0012
            lng += (index % 3) * 0.0015
            published = timezone.now() - timedelta(days=index + 1)
            item = Proprietes.objects.create(
                titre_annonce=title,
                type_propriete=types[kind],
                localite=localities[place],
                prix_propriete=price,
                status=tx,
                agency=agency,
                agent=member,
                publish=True,
                published_at=published,
                nbre_chambre=rooms,
                nbre_salle_bain=baths,
                surface_parcelle=plot or None,
                surface_habitable=living or None,
                zone=zone,
                etat="bon" if kind != "Terrain" else "",
                caution_mois=deposit if rental else None,
                avance_mois=advance if rental else None,
                latitude=round(lat, 6),
                longitude=round(lng, 6),
                verified_at=today - timedelta(days=index + 1),
                verified_by="l’équipe LouhSira",
                controls={MARK: True},
                description=(
                    f"<p>{title}, quartier {place}, Ouagadougou. "
                    "Contactez l’agence pour organiser une visite.</p>"
                    "<p><em>Annonce d’exemple.</em></p>"
                ),
            )
            item.caracteristique_speciale.set([equipments[i] for i in equip])
            item.pictures.set([photo(n) for n in names])
            # même ordre que l'indice : la première annonce reste la plus récente
            Proprietes.objects.filter(pk=item.pk).update(
                created_at=published, update_at=published
            )

        self.stdout.write(self.style.SUCCESS(f"{len(LISTINGS)} annonces d’exemple créées pour {agency.name}."))
        self.stdout.write("Lien d’activation du compte agence (à usage unique, 3 jours) :")
        self.stdout.write(activation_path(member_user))
