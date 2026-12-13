from datetime import timedelta
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.html import linebreaks, strip_tags
from django.views.decorators.http import require_POST

from gestion.models import Agency
from propriete import moderation
from propriete.models import Proprietes, TypePropriete

from ..forms import staff_users
from ..models import AuditEntry
from ..services import csv_response, log, page, paginate, staff_required

TABS = (
    ("a-valider", "À valider"),
    ("corrections", "Corrections demandées"),
    ("publiees", "Publiées aujourd’hui"),
    ("refusees", "Refusées"),
)
DOCUMENTS = {
    "mandat": ("mandat", "Mandat de gestion"),
    "propriete": ("doc_propriete", "Pièce de propriété"),
    "identite": ("doc_identite", "Pièce d’identité du propriétaire"),
}


def _base():
    return Proprietes.objects.select_related(
        "agency", "localite", "type_propriete", "reviewer"
    ).prefetch_related("pictures")


def _tab(name):
    if name == "corrections":
        return _base().filter(publish=False, moderation="corrections").order_by("-reviewed_at")
    if name == "publiees":
        return _base().filter(publish=True, published_at__date=timezone.localdate()).order_by(
            "-published_at"
        )
    if name == "refusees":
        return _base().filter(publish=False, moderation="refusee").order_by("-reviewed_at")
    return _base().filter(publish=False, moderation="validation").order_by("submitted_at", "pk")


def _filter(request, queryset):
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(titre_annonce__icontains=query)
            | Q(reference__icontains=query)
            | Q(agency__name__icontains=query)
        )
    kind = request.GET.get("type", "")
    if kind.isdigit():
        queryset = queryset.filter(type_propriete_id=kind)
    agency = request.GET.get("agence", "")
    if agency.isdigit():
        queryset = queryset.filter(agency_id=agency)
    assignee = request.GET.get("assignee", "")
    if assignee == "moi":
        queryset = queryset.filter(reviewer=request.user)
    elif assignee == "personne":
        queryset = queryset.filter(reviewer=None)
    if request.GET.get("age") == "24h":
        queryset = queryset.filter(submitted_at__lt=timezone.now() - timedelta(hours=24))
    return queryset


def _row(listing):
    done, total = moderation.progress(listing)
    ready = moderation.is_ready(listing)
    late = bool(
        listing.moderation == "validation"
        and not listing.publish
        and listing.submitted_at
        and listing.submitted_at < timezone.now() - timedelta(hours=24)
    )
    if listing.publish:
        state = ("Publiée", "pill-green")
    elif listing.moderation == "corrections":
        state = ("En attente de l’agence", "pill-amber")
    elif listing.moderation == "refusee":
        state = ("Refusée", "pill-red")
    elif ready:
        state = ("Prête à publier", "pill-green")
    elif listing.corrections_count:
        state = ("Corrigée", "pill-tint")
    else:
        state = ("Nouvelle", "pill-cta")
    return {
        "listing": listing,
        "done": done,
        "total": total,
        "ready": ready,
        "late": late,
        "state": state,
    }


@staff_required()
def queue(request):
    tab = request.GET.get("onglet", "a-valider")
    if tab not in dict(TABS):
        tab = "a-valider"
    results = paginate(request, _filter(request, _tab(tab)), 10)
    return page(
        request,
        "backoffice/queue.html",
        "validation",
        {
            "tab": tab,
            "tabs": [(value, label, _tab(value).count()) for value, label in TABS],
            "results": results,
            "rows": [_row(listing) for listing in results],
            "types": TypePropriete.objects.order_by("libele"),
            "agencies": Agency.objects.order_by("name"),
            "controls_total": 7,
        },
    )


@staff_required()
def queue_export(request):
    rows = []
    for listing in _filter(request, _tab("a-valider")):
        done, total = moderation.progress(listing)
        rows.append(
            [
                listing.reference,
                listing.titre_annonce,
                listing.agency.name if listing.agency else "",
                listing.localite,
                listing.prix_propriete,
                f"{done}/{total}",
                listing.submitted_at.strftime("%d/%m/%Y %H:%M") if listing.submitted_at else "",
            ]
        )
    return csv_response(
        "file-de-validation.csv",
        ["Référence", "Annonce", "Agence", "Quartier", "Prix", "Contrôles", "Soumise le"],
        rows,
    )


@staff_required("moderate")
@require_POST
def bulk_publish(request):
    ids = [i for i in request.POST.getlist("bien") if i.isdigit()]
    if not ids:
        messages.error(request, "Cochez au moins une annonce.")
    for listing in _tab("a-valider").filter(pk__in=ids):
        try:
            with transaction.atomic():
                moderation.publish_listing(listing, request.user)
        except moderation.ModerationError as error:
            messages.error(request, f"{listing.reference} : {error}")
        else:
            log(request, f"a publié « {listing.titre_annonce} » ({listing.reference})",
                listing.reference, reverse("bo-examen", args=[listing.pk]))
            messages.success(request, f"{listing.reference} publiée.")
    return redirect("bo-validation")


def _description_text(listing):
    return strip_tags((listing.description or "").replace("</p>", "</p>\n")).strip()


def _save_review(request, listing):
    """Enregistre les cases cochées et, si autorisé, la description."""
    if request.perms["moderate"]:
        listing.controls = {
            key: True for key in moderation.MANUAL_CONTROLS if request.POST.get(f"ctl_{key}")
        }
    if request.perms["describe"] and "description" in request.POST:
        text = request.POST["description"].replace("\r\n", "\n").strip()
        if text != _description_text(listing).replace("\r\n", "\n"):
            listing.description = linebreaks(text, autoescape=True) if text else ""
            log(request, f"a modifié la description de {listing.reference}", listing.reference,
                reverse("bo-examen", args=[listing.pk]), icon="file_text")
    listing.save()


def _whatsapp_notice(listing):
    agency = listing.agency
    if not agency or not agency.whatsapp_number:
        return ""
    if listing.publish:
        text = f"Bonjour, votre annonce {listing.reference} « {listing.titre_annonce} » est en ligne sur LouhSira."
    else:
        text = (
            f"Bonjour, votre annonce {listing.reference} « {listing.titre_annonce} » : "
            f"{listing.get_moderation_display().lower()}. {listing.moderation_note}"
        )
    return f"https://wa.me/{agency.whatsapp_number}?text={quote(text)}"


@staff_required()
def examine(request, pk):
    listing = get_object_or_404(_base().prefetch_related("caracteristique_speciale"), pk=pk)
    here = reverse("bo-examen", args=[listing.pk])
    waiting = listing.moderation == "validation" and not listing.publish

    if request.method == "POST":
        action = request.POST.get("action", "")
        if action == "assigner":
            if not request.perms["moderate"]:
                raise Http404
            wanted = request.POST.get("reviewer", "")
            listing.reviewer = (
                staff_users().filter(pk=wanted).first() if wanted.isdigit() else None
            )
            listing.save(update_fields=["reviewer", "update_at"])
            name = (
                listing.reviewer.get_full_name() or listing.reviewer.username
                if listing.reviewer
                else "personne"
            )
            log(request, f"a assigné {listing.reference} à {name}", listing.reference, here,
                icon="user_round")
            messages.success(request, "Assignation enregistrée.")
            return redirect(here)

        needed = "describe" if action == "enregistrer" else "moderate"
        if not request.perms[needed]:
            messages.error(request, "Votre rôle ne permet pas cette action.")
            return redirect(here)
        try:
            with transaction.atomic():
                if waiting and action in ("enregistrer", "publier"):
                    _save_review(request, listing)
                if action == "enregistrer":
                    messages.success(request, "Contrôles enregistrés.")
                    return redirect(here)
                if action == "publier":
                    moderation.publish_listing(listing, request.user)
                    log(request, f"a publié « {listing.titre_annonce} » ({listing.reference})",
                        listing.reference, here)
                    messages.success(request, "Annonce publiée sur la marketplace.")
                elif action == "corrections":
                    reason = request.POST.get("reason", "Autre")
                    if reason not in moderation.CORRECTION_REASONS:
                        reason = "Autre"
                    moderation.request_corrections(
                        listing, request.user, reason, request.POST.get("message", "")
                    )
                    log(request, f"a demandé des corrections sur {listing.reference} ({reason})",
                        listing.reference, here, icon="circle_alert")
                    messages.success(request, "Corrections demandées à l’agence.")
                elif action == "refuser":
                    moderation.refuse_listing(listing, request.user, request.POST.get("message", ""))
                    log(request, f"a refusé {listing.reference}", listing.reference, here, icon="x")
                    messages.success(request, "Annonce refusée.")
                elif action == "retirer":
                    moderation.withdraw_listing(listing, request.user, request.POST.get("message", ""))
                    log(request, f"a retiré {listing.reference} de la marketplace",
                        listing.reference, here, icon="x")
                    messages.success(request, "Annonce retirée.")
                else:
                    return redirect(here)
        except moderation.ModerationError as error:
            # La transaction est annulée : on conserve tout de même la relecture
            if action == "publier":
                listing.refresh_from_db()
                _save_review(request, listing)
            messages.error(request, str(error))
            return redirect(here)
        return redirect(f"{here}?prevenir=1")

    agency = listing.agency
    stats = None
    if agency:
        published = Proprietes.objects.filter(agency=agency, published_at__isnull=False)
        total = published.count()
        stats = {
            "first_pass": round(published.filter(corrections_count=0).count() * 100 / total)
            if total
            else None,
            "online": Proprietes.objects.public().filter(agency=agency).count(),
        }
    next_listing = _tab("a-valider").exclude(pk=listing.pk).first()
    token = signing.dumps(listing.pk, salt="apercu-annonce")
    documents = [
        {"kind": kind, "label": label, "file": getattr(listing, field)}
        for kind, (field, label) in DOCUMENTS.items()
    ]
    return page(
        request,
        "backoffice/examine.html",
        "validation" if waiting else "en-ligne",
        {
            "listing": listing,
            "waiting": waiting,
            "photos": listing.photos,
            "controls": moderation.controls_for(listing),
            "done": moderation.progress(listing)[0],
            "documents": documents,
            "description": _description_text(listing),
            "reasons": moderation.CORRECTION_REASONS,
            "reviewers": staff_users().filter(
                staff_profile__role__in=["super_admin", "moderateur"]
            ),
            "stats": stats,
            "history": AuditEntry.objects.filter(reference=listing.reference).order_by("created_at"),
            "next_listing": next_listing,
            "preview_url": f"{settings.SITE_URL}/propriete-{listing.pk}?apercu={token}",
            "notice": _whatsapp_notice(listing) if request.GET.get("prevenir") else "",
        },
    )


@staff_required()
def document(request, pk, kind):
    """Pièces privées d'un bien ; chaque consultation est journalisée."""
    if kind not in DOCUMENTS or not (request.perms["moderate"] or request.perms["agencies"]):
        raise Http404
    listing = get_object_or_404(Proprietes, pk=pk)
    field, label = DOCUMENTS[kind]
    stored = getattr(listing, field)
    if not stored:
        raise Http404
    try:
        handle = stored.open("rb")
    except FileNotFoundError:
        raise Http404
    log(request, f"a ouvert « {label} » de {listing.reference}", listing.reference,
        reverse("bo-examen", args=[pk]), icon="file_text")
    return FileResponse(handle, as_attachment=True, filename=f"{kind}-{listing.reference}.pdf")


@staff_required()
def online(request):
    queryset = _filter(
        request, _base().filter(publish=True).order_by("-published_at", "-created_at")
    )
    results = paginate(request, queryset)
    return page(
        request,
        "backoffice/online.html",
        "en-ligne",
        {
            "results": results,
            "agencies": Agency.objects.order_by("name"),
            "visible": Proprietes.objects.public().count(),
            "total": Proprietes.objects.filter(publish=True).count(),
        },
    )
