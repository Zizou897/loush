"""Ouverture des comptes agences, déclenchée uniquement par le back-office."""

from django.contrib.auth.models import User
from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from core.utils import whatsapp_digits

from .models import Agency, AgencyMember


class OnboardingError(Exception):
    pass


def create_member(agency, identifier, full_name, role="agent", phone=""):
    """Compte sans mot de passe : la personne le choisit via son lien d'activation."""
    identifier = (identifier or "").strip().lower()
    if not identifier:
        raise OnboardingError("Indiquez un e-mail ou un téléphone pour créer le compte.")
    if User.objects.filter(username__iexact=identifier).exists():
        raise OnboardingError(f"Un compte « {identifier} » existe déjà.")
    first, _, last = (full_name or "").strip().partition(" ")
    user = User(
        username=identifier,
        email=identifier if "@" in identifier else "",
        first_name=first[:150],
        last_name=last[:150],
    )
    user.set_unusable_password()
    user.save()
    return AgencyMember.objects.create(user=user, agency=agency, role=role, phone=phone)


@transaction.atomic
def activate_application(application, staff_user):
    """Valide une demande de partenariat : crée l'agence et son responsable."""
    if application.stage in ("activee", "refusee"):
        raise OnboardingError("Cette demande est déjà clôturée.")
    if not application.rccm.strip():
        raise OnboardingError("Renseignez le RCCM vérifié avant d’activer le compte.")
    advisor = application.advisor or staff_user
    agency = Agency.objects.create(
        name=application.name_agency or "Agence sans nom",
        city=application.city or "Ouagadougou",
        phone=application.phone or "",
        whatsapp=application.phone or "",
        email=application.email or "",
        rccm=application.rccm.strip(),
        rccm_verified=True,
        partner_since=timezone.localdate(),
        advisor_name=advisor.get_full_name() if advisor else "",
        publish=True,
    )
    identifier = application.email or whatsapp_digits(application.phone)
    member = create_member(
        agency,
        identifier,
        application.name_representative or "",
        role="responsable",
        phone=application.phone or "",
    )
    application.stage = "activee"
    application.agency = agency
    application.publish = True
    application.save()
    return agency, member


def activation_path(user):
    """Chemin (sur le site public) du lien à usage unique, valable 3 jours."""
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    return f"/espace-agence/activer/{uid}/{token}/"
