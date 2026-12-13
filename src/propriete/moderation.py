"""Circuit de publication : soumission par l'agence, décision de l'équipe LouhSira.

Partagé par le site public et le back-office : une annonce n'est visible sur la
marketplace qu'après `publish_listing`.
"""

from dataclasses import dataclass

from django.utils import timezone

from .models import Proprietes

MIN_PHOTOS = 6

# Contrôles cochés par le modérateur
MANUAL_CONTROLS = ("photos_nettes", "prix", "localisation", "mandat", "propriete")

CORRECTION_REASONS = (
    "Photos à reprendre",
    "Localisation à préciser",
    "Prix à confirmer",
    "Mandat à compléter",
    "Pièce de propriété manquante",
    "Description à revoir",
    "Autre",
)


class ModerationError(Exception):
    pass


@dataclass
class Control:
    key: str
    label: str
    ok: bool
    manual: bool
    detail: str
    available: bool = True


def duplicates(listing):
    return (
        Proprietes.objects.filter(
            titre_annonce__iexact=listing.titre_annonce or "",
            localite_id=listing.localite_id,
            prix_propriete=listing.prix_propriete,
            publish=True,
        ).exclude(pk=listing.pk)
    )


def controls_for(listing):
    """Les sept contrôles exigés avant publication."""
    ticked = listing.controls or {}
    count = len(listing.photos)
    mandate_expired = bool(listing.mandat_fin and listing.mandat_fin < timezone.localdate())
    if not listing.mandat:
        mandate_detail = "Aucun mandat joint"
    elif mandate_expired:
        mandate_detail = "Mandat expiré"
    else:
        mandate_detail = "PDF joint, à lire"
    twin = duplicates(listing).first()

    def manual(key, label, detail, available=True):
        return Control(key, label, bool(ticked.get(key)) and available, True, detail, available)

    return [
        Control("photos_min", f"{MIN_PHOTOS} photos minimum", count >= MIN_PHOTOS, False,
                f"{count} reçue{'s' if count > 1 else ''}"),
        manual("photos_nettes", "Photos nettes et sans logo tiers", "À regarder", count > 0),
        manual("prix", "Prix et conditions cohérents", "À comparer au quartier",
               bool(listing.prix_propriete)),
        manual("localisation", "Localisation confirmée", listing.lieu),
        manual("mandat", "Mandat de gestion valide", mandate_detail,
               bool(listing.mandat) and not mandate_expired),
        manual("propriete", "Pièce de propriété",
               "Document joint, à lire" if listing.doc_propriete else "Aucune pièce jointe",
               bool(listing.doc_propriete)),
        Control("doublon", "Aucun doublon détecté", twin is None, False,
                f"Ressemble à {twin.reference}" if twin else "Contrôle automatique"),
    ]


def progress(listing):
    controls = controls_for(listing)
    return sum(c.ok for c in controls), len(controls)


def is_ready(listing):
    done, total = progress(listing)
    return done == total and bool(listing.description and listing.description.strip())


def submit_listing(listing):
    listing.publish = False
    listing.moderation = "validation"
    listing.moderation_reason = ""
    listing.moderation_note = ""
    listing.controls = {}
    listing.submitted_at = timezone.now()
    listing.verified_at = None
    listing.verified_by = ""
    listing.save()


def _reviewer_name(user):
    return (user.get_full_name() or user.get_username()) if user else "l’équipe LouhSira"


def publish_listing(listing, user):
    if listing.moderation != "validation" or listing.publish:
        raise ModerationError("Cette annonce n’est pas en attente de validation.")
    missing = [c.label for c in controls_for(listing) if not c.ok]
    if missing:
        raise ModerationError("Contrôles manquants : " + ", ".join(missing) + ".")
    if not (listing.description or "").strip():
        raise ModerationError("Rédigez la description publique avant de publier.")
    if listing.agency and not listing.agency.publish:
        raise ModerationError("L’agence de ce bien est suspendue.")
    now = timezone.now()
    listing.publish = True
    listing.published_at = now
    listing.reviewed_at = now
    listing.verified_at = timezone.localdate()
    listing.verified_by = _reviewer_name(user)
    listing.reviewer = user
    listing.moderation_reason = ""
    listing.moderation_note = ""
    listing.save()


def _reject(listing, user, state, reason, message):
    listing.publish = False
    listing.moderation = state
    listing.moderation_reason = reason[:80]
    listing.moderation_note = message
    listing.verified_at = None
    listing.verified_by = ""
    listing.reviewed_at = timezone.now()
    listing.reviewer = user


def request_corrections(listing, user, reason, message):
    if listing.moderation != "validation" or listing.publish:
        raise ModerationError("Cette annonce n’est pas en attente de validation.")
    if not message.strip():
        raise ModerationError("Écrivez à l’agence ce qu’elle doit corriger.")
    _reject(listing, user, "corrections", reason, message.strip())
    listing.corrections_count += 1
    listing.save()


def refuse_listing(listing, user, message):
    if listing.moderation != "validation" or listing.publish:
        raise ModerationError("Cette annonce n’est pas en attente de validation.")
    if not message.strip():
        raise ModerationError("Indiquez le motif du refus.")
    _reject(listing, user, "refusee", "Refus", message.strip())
    listing.save()


def withdraw_listing(listing, user, message):
    if not listing.publish:
        raise ModerationError("Cette annonce n’est pas en ligne.")
    if not message.strip():
        raise ModerationError("Indiquez le motif du retrait.")
    _reject(listing, user, "retiree", "Retrait par LouhSira", message.strip())
    listing.save()
