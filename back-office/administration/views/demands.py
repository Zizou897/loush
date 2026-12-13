"""Tout ce que les visiteurs envoient depuis le site public."""

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from partenariat.models import Newsletters, Owner, Searcher
from reserves.models import Alert, ContactUs, Reservation

from ..services import csv_response, log, page, paginate, staff_required


def _contact(item):
    return " · ".join(v for v in [item.phone, item.email] if v)


# onglet : (libellé, modèle, colonnes, ligne, traitable)
TABS = {
    "visites": (
        "Visites",
        Reservation,
        ("Demandeur", "Contact", "Bien", "Souhait", "Suivi par l’agence"),
        lambda r: [
            r.name_of_reserver,
            _contact(r),
            f"{r.propriete_reserve.reference} · {r.propriete_reserve.titre_annonce}",
            f"{r.visit_date} {r.visit_slot}".strip(),
            r.get_lead_status_display(),
        ],
        False,
    ),
    "recherches": (
        "Recherches confiées",
        Searcher,
        ("Nom", "Contact", "Recherche", "Quartiers", "Précisions"),
        lambda s: [
            s.name,
            _contact(s),
            f"{s.achat_or_location or ''} · {s.type_propriete_rechercher or ''}".strip(" ·"),
            s.localisation_souhaite,
            s.comments_souhaite,
        ],
        True,
    ),
    "proprietaires": (
        "Biens proposés",
        Owner,
        ("Propriétaire", "Contact", "Projet", "Quartier et prix", "Description"),
        lambda o: [
            o.name,
            _contact(o),
            f"{o.status or ''} · {o.type_propriete or ''}".strip(" ·"),
            f"{o.address_propriete or ''} · {o.budjet or ''}".strip(" ·"),
            o.description,
        ],
        True,
    ),
    "alertes": (
        "Alertes WhatsApp",
        Alert,
        ("Numéro", "Quartier", "Type", "Budget max", "Chambres"),
        lambda a: [
            a.phone,
            a.localite or "Tous",
            a.type_propriete or "Tous",
            a.budget_max or "—",
            a.chambres_min or "—",
        ],
        False,
    ),
    "messages": (
        "Messages",
        ContactUs,
        ("Nom", "E-mail", "Sujet", "Message"),
        lambda m: [m.name, m.email, m.subject, m.message],
        True,
    ),
    "newsletter": (
        "Newsletter",
        Newsletters,
        ("E-mail",),
        lambda n: [n.email],
        False,
    ),
}


def _queryset(tab):
    model = TABS[tab][1]
    queryset = model.objects.all().order_by("-created_at", "-pk")
    if model is Reservation:
        queryset = queryset.select_related("propriete_reserve")
    return queryset


@staff_required("demands")
def demands(request):
    tab = request.GET.get("onglet", "visites")
    if tab not in TABS:
        tab = "visites"
    label, model, columns, build, handled = TABS[tab]
    results = paginate(request, _queryset(tab), 15)
    tabs = []
    for key, (name, item_model, _, _, treatable) in TABS.items():
        queryset = item_model.objects.all()
        count = queryset.filter(publish=False).count() if treatable else queryset.count()
        tabs.append((key, name, count))
    return page(
        request,
        "backoffice/demands.html",
        "demandes",
        {
            "tab": tab,
            "label": label,
            "tabs": tabs,
            "columns": columns,
            "handled": handled,
            "results": results,
            "rows": [
                {"item": item, "cells": [c if c not in (None, "") else "—" for c in build(item)]}
                for item in results
            ],
        },
    )


@staff_required("demands")
@require_POST
def demand_toggle(request, tab, pk):
    if tab not in TABS or not TABS[tab][4]:
        raise Http404
    item = get_object_or_404(TABS[tab][1], pk=pk)
    item.publish = not item.publish
    item.save(update_fields=["publish", "update_at"])
    state = "traitée" if item.publish else "à traiter"
    log(request, f"a marqué une demande ({TABS[tab][0].lower()}) comme {state}", f"{tab}-{pk}",
        reverse("bo-demandes") + f"?onglet={tab}", icon="inbox")
    messages.success(request, f"Demande marquée comme {state}.")
    return redirect(reverse("bo-demandes") + f"?onglet={tab}")


@staff_required("demands")
def demands_export(request, tab):
    if tab not in TABS:
        raise Http404
    _, _, columns, build, _ = TABS[tab]
    rows = [[*build(i), i.created_at.strftime("%d/%m/%Y %H:%M")] for i in _queryset(tab)]
    log(request, f"a exporté les demandes ({TABS[tab][0].lower()})", icon="download")
    return csv_response(f"{tab}.csv", [*columns, "Reçue le"], rows)
