import csv
from functools import wraps
from urllib.parse import quote

from django.contrib import messages
from django.contrib.auth.views import (
    LoginView,
    PasswordResetConfirmView,
    redirect_to_login,
)
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Q
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import formats, timezone
from django.views.decorators.http import require_POST

from core.utils import whatsapp_digits
from propriete.models import TRASH_DAYS, Proprietaire, Proprietes
from propriete.moderation import submit_listing
from reserves.models import LEAD_STATUS_CHOICES, Reservation

from . import services
from .forms import (
    MIN_PHOTOS,
    ActivationForm,
    LeaseForm,
    ListingForm,
    OwnerContactForm,
    PaymentForm,
)
from .models import Agency, AgencyMember, Lease, RentPayment

PAGE_SIZE = 10
LEAD_STYLES = {
    "nouveau": "pill-cta",
    "a_confirmer": "pill-amber",
    "rappele": "pill-green",
    "confirmee": "pill-green",
    "visite_faite": "pill-tint",
    "sans_suite": "pill-soft",
}
STATE_TABS = (
    ("", "Tous"),
    ("disponible", "Disponibles"),
    ("loue", "Loués"),
    ("vendu", "Vendus"),
    ("offre", "Offre en cours"),
)


class AccessContextMixin:
    """Chiffres réels affichés comme preuve sociale sur les pages d'accès."""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["partner_count"] = Agency.objects.filter(publish=True).count()
        context["online_count"] = Proprietes.objects.public().count()
        return context


class ActivateView(AccessContextMixin, PasswordResetConfirmView):
    """Première connexion : choisir son mot de passe via le lien envoyé par LouhSira."""

    template_name = "gestion/activate.html"
    form_class = ActivationForm
    success_url = reverse_lazy("agence-connexion")

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Mot de passe enregistré. Connectez-vous.")
        return response


class AgencyLoginView(AccessContextMixin, LoginView):
    template_name = "gestion/login.html"
    redirect_authenticated_user = False

    def get_default_redirect_url(self):
        return reverse("agence-tableau")


def agency_required(view):
    """Réserve la vue aux membres d'une agence ; expose request.member et request.agency."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path(), reverse("agence-connexion"))
        member = (
            AgencyMember.objects.select_related("agency", "user")
            .filter(user=request.user, agency__publish=True)
            .first()
        )
        if not member:
            suspended = AgencyMember.objects.filter(
                user=request.user, agency__publish=False
            ).exists()
            return render(
                request, "gestion/no_agency.html", {"suspended": suspended}, status=403
            )
        request.member, request.agency = member, member.agency
        return view(request, *args, **kwargs)

    return wrapper


def _listings(agency):
    return Proprietes.objects.filter(agency=agency)


def _leads(agency):
    return Reservation.objects.filter(propriete_reserve__agency=agency).select_related(
        "propriete_reserve", "propriete_reserve__localite", "assigned_to__user"
    )


def _render(request, template, active, context=None):
    base = {
        "agency": request.agency,
        "member": request.member,
        "active": active,
        "nav_listings": _listings(request.agency).count(),
        "nav_trash": Proprietes.with_trash.filter(
            agency=request.agency, deleted_at__isnull=False
        ).count(),
        "nav_unpaid": len(services.arrears(request.agency)),
        "nav_leads": _leads(request.agency).filter(lead_status="nouveau").count(),
    }
    base.update(context or {})
    return render(request, template, base)


def _reminder_link(agency, row, period):
    phone = row["lease"].tenant_whatsapp
    if not phone:
        return ""
    text = (
        f"Bonjour {row['lease'].tenant_name}, il reste {row['remaining']} FCFA à régler "
        f"pour le loyer de {formats.date_format(period, 'F Y')}. Merci. {agency.name}"
    )
    return f"https://wa.me/{phone}?text={quote(text)}"


# ------------------------------------------------------------------ Tableau de bord


@agency_required
def dashboard(request):
    agency = request.agency
    period = services.month_start()
    rows = services.rent_rows(agency, period)
    summary = services.rent_summary(rows)
    late = services.arrears(agency)

    months = []
    for offset in range(-5, 1):
        month = services.shift_month(period, offset)
        data = services.rent_summary(services.rent_rows(agency, month))
        months.append(
            {
                "label": formats.date_format(month, "M"),
                "expected": data["expected"],
                "collected": data["collected"],
                "current": offset == 0,
            }
        )
    peak = max([m["expected"] for m in months] + [m["collected"] for m in months] + [1])
    for month in months:
        month["h_expected"] = round(month["expected"] * 100 / peak)
        month["h_collected"] = round(month["collected"] * 100 / peak)

    listings = _listings(agency)
    online = listings.filter(publish=True).count()
    review = listings.filter(publish=False, moderation="validation").count()
    refused = listings.filter(publish=False, moderation="refusee").count()
    total = listings.count()
    off = total - online - review - refused
    # Anneau : portions cumulées en pourcentage
    ring, start = [], 0
    for value, color in ((online, "#292363"), (review, "#F15B29"), (off, "#CFCDE0"), (refused, "#C62828")):
        end = start + (value * 100 / total if total else 0)
        ring.append(f"{color} {start:.2f}% {end:.2f}%")
        start = end

    leads = _leads(agency)
    month_leads = leads.filter(created_at__date__gte=period)
    agents = []
    for agent in agency.members.select_related("user"):
        mine = _listings(agency).filter(agent=agent)
        asked = leads.filter(Q(assigned_to=agent) | Q(assigned_to=None, propriete_reserve__agent=agent))
        agents.append(
            {
                "member": agent,
                "listings": mine.count(),
                "leads": asked.count(),
                "visits": asked.filter(lead_status="visite_faite").count(),
                "closed": mine.filter(disponibilite__in=["loue", "vendu"]).count(),
            }
        )
    agents.sort(key=lambda a: (-a["closed"], -a["leads"], a["member"].display_name))

    return _render(
        request,
        "gestion/dashboard.html",
        "tableau",
        {
            "period": period,
            "summary": summary,
            "late_count": len(late),
            "late_amount": sum(r["remaining"] for r in late),
            "late_tenants": len({r["lease"].pk for r in late}),
            "late_since": late[0]["period"] if late else None,
            "month_leads": month_leads.count(),
            "months": months,
            "peak": peak,
            "total": total,
            "online": online,
            "review": review,
            "off": off,
            "refused": refused,
            "ring": ", ".join(ring) if total else "#EFEEF7 0 100%",
            "leads": [(lead, LEAD_STYLES[lead.lead_status]) for lead in leads.order_by("-created_at")[:5]],
            "agents": agents,
        },
    )


# ------------------------------------------------------------------ Biens


def _state(listing):
    """État de l'annonce sur la marketplace : (libellé, style, précision)."""
    if listing.publish:
        if listing.disponibilite in ("loue", "vendu"):
            return "Retirée", "pill-soft", f"Bien {listing.get_disponibilite_display().lower()}"
        return "En ligne", "pill-green", f"{listing.vues} vues, {listing.demandes} demandes"
    if listing.moderation == "validation":
        return "En validation", "pill-cta", "L’équipe LouhSira vérifie"
    if listing.moderation == "corrections":
        return "À corriger", "pill-amber", listing.moderation_reason
    if listing.moderation == "refusee":
        return "Refusée", "pill-red", listing.moderation_note
    if listing.moderation == "retiree":
        return "Retirée", "pill-soft", ""
    return "", "", ""


@agency_required
def properties(request):
    agency = request.agency
    everything = _listings(agency)
    counts = dict(
        everything.values_list("disponibilite").annotate(total=Count("pk")).order_by()
    )
    tabs = [
        (value, label, counts.get(value, 0) if value else everything.count())
        for value, label in STATE_TABS
    ]

    state = request.GET.get("etat", "")
    query = request.GET.get("q", "").strip()
    market = request.GET.get("marche", "")
    queryset = everything.select_related("localite", "type_propriete", "agent__user")
    if state in dict(STATE_TABS) and state:
        queryset = queryset.filter(disponibilite=state)
    if query:
        queryset = queryset.filter(
            Q(titre_annonce__icontains=query)
            | Q(reference__icontains=query)
            | Q(localite__name__icontains=query)
            | Q(leases__tenant_name__icontains=query)
        )
    if market == "en-ligne":
        queryset = queryset.filter(publish=True)
    elif market in ("brouillon", "validation", "corrections", "refusee"):
        queryset = queryset.filter(publish=False, moderation=market)

    queryset = (
        queryset.annotate(demandes=Count("reserve_propriete", distinct=True))
        .prefetch_related("pictures")
        .distinct()
        .order_by("-created_at", "-pk")
    )
    page = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))
    rows = [(listing, _state(listing)) for listing in page]
    return _render(
        request,
        "gestion/properties.html",
        "biens",
        {
            "rows": rows,
            "page": page,
            "tabs": tabs,
            "state": state,
            "query": query,
            "market": market,
            "total": everything.count(),
            "online": everything.filter(publish=True).count(),
        },
    )


def _missing_for_review(listing):
    missing = []
    if not listing.prix_propriete:
        missing.append("le prix")
    if len(listing.photos) < MIN_PHOTOS:
        missing.append(f"{MIN_PHOTOS} photos")
    if not listing.mandat:
        missing.append("le mandat")
    if not listing.doc_propriete:
        missing.append("la pièce de propriété")
    return missing


@agency_required
@require_POST
def properties_submit(request):
    """Envoi pour vérification d'un ou plusieurs biens."""
    ids = [i for i in request.POST.getlist("bien") if i.isdigit()]
    selected = (
        _listings(request.agency)
        .filter(pk__in=ids, publish=False)
        .exclude(moderation="validation")
    )
    if not selected:
        messages.error(request, "Sélectionnez au moins un bien non publié.")
    for listing in selected:
        missing = _missing_for_review(listing)
        if missing:
            messages.error(
                request, f"{listing.reference} : il manque {', '.join(missing)}."
            )
        else:
            submit_listing(listing)
            messages.success(request, f"{listing.reference} envoyé pour vérification.")
    return redirect("agence-biens")


@agency_required
@require_POST
def property_state(request, pk):
    listing = get_object_or_404(_listings(request.agency), pk=pk)
    action = request.POST.get("action")
    if action == "retirer":
        listing.publish = False
        listing.moderation = "retiree"
        listing.save(update_fields=["publish", "moderation", "update_at"])
        messages.success(request, f"{listing.reference} retiré de la marketplace.")
    elif action == "supprimer":
        if listing.leases.filter(end_date__isnull=True).exists():
            messages.error(
                request,
                f"{listing.reference} a un bail en cours : clôturez-le avant de supprimer le bien.",
            )
        else:
            listing.trash()
            messages.success(
                request,
                f"{listing.reference} est à la corbeille, hors de la marketplace. "
                f"Vous pouvez le restaurer pendant {TRASH_DAYS} jours.",
            )
    elif action in ("disponible", "offre", "loue", "vendu"):
        concluded = action in ("loue", "vendu") and listing.disponibilite not in ("loue", "vendu")
        listing.disponibilite = action
        listing.save(update_fields=["disponibilite", "update_at"])
        if concluded:
            services.record_transaction(listing)
        messages.success(
            request, f"{listing.reference} : {listing.get_disponibilite_display().lower()}."
        )
    return redirect("agence-biens")


@agency_required
def trash(request):
    items = (
        Proprietes.with_trash.filter(agency=request.agency, deleted_at__isnull=False)
        .select_related("localite")
        .prefetch_related("pictures")
        .order_by("-deleted_at")
    )
    return _render(request, "gestion/trash.html", "biens", {"items": items, "days": TRASH_DAYS})


@agency_required
@require_POST
def property_restore(request, pk):
    item = get_object_or_404(
        Proprietes.with_trash.filter(deleted_at__isnull=False), pk=pk, agency=request.agency
    )
    item.restore()
    messages.success(
        request,
        f"{item.reference} est restauré"
        + (" et de nouveau en ligne." if item.publish else " (hors ligne, comme avant)."),
    )
    return redirect("agence-corbeille")


@agency_required
def property_edit(request, pk=None):
    listing = get_object_or_404(_listings(request.agency), pk=pk) if pk else Proprietes()
    submit = request.POST.get("action") == "envoyer"
    if request.method == "POST":
        form = ListingForm(
            request.POST, request.FILES, instance=listing, agency=request.agency, submit=submit
        )
        if form.is_valid():
            with transaction.atomic():
                saved = form.save()
            if form.sent_back:
                messages.success(
                    request,
                    "Modifications enregistrées. L’annonce est retirée le temps que LouhSira la valide à nouveau.",
                )
            elif submit and not saved.publish:
                messages.success(request, "Bien envoyé à l’équipe LouhSira pour vérification.")
            else:
                messages.success(request, "Bien enregistré.")
            if submit:
                return redirect("agence-biens")
            return redirect("agence-bien-modifier", pk=saved.pk)
    else:
        initial = {}
        if not pk:
            initial = {"agent": request.member.pk}
        form = ListingForm(instance=listing, agency=request.agency, initial=initial)

    return _render(
        request,
        "gestion/property_form.html",
        "biens",
        {
            "form": form,
            "listing_pk": pk,
            "existing_photos": form.existing_photos,
            "online": bool(pk and Proprietes.objects.filter(pk=pk, publish=True).exists()),
            "stored": Proprietes.objects.filter(pk=pk).first() if pk else None,
            "has_mandate": bool(pk and Proprietes.objects.exclude(mandat="").filter(pk=pk).exists()),
            "min_photos": MIN_PHOTOS,
        },
    )


def mandate(request, pk):
    """Document privé : agence propriétaire du bien ou équipe LouhSira."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path(), reverse("agence-connexion"))
    listing = get_object_or_404(Proprietes, pk=pk)
    member = AgencyMember.objects.filter(user=request.user).first()
    allowed = request.user.is_staff or (member and member.agency_id == listing.agency_id)
    if not allowed or not listing.mandat:
        raise Http404
    try:
        handle = listing.mandat.open("rb")
    except FileNotFoundError:
        raise Http404
    return FileResponse(handle, as_attachment=True, filename=f"mandat-{listing.reference}.pdf")


# ------------------------------------------------------------------ Loyers


@agency_required
def payments(request):
    period = services.parse_month(request.GET.get("mois"))
    rows = services.rent_rows(request.agency, period)
    summary = services.rent_summary(rows)
    status = request.GET.get("statut", "")
    query = request.GET.get("q", "").strip().lower()
    shown = rows
    if status in services.RENT_STATUS:
        shown = [r for r in shown if r["status"] == status]
    if query:
        shown = [
            r for r in shown
            if query in r["lease"].tenant_name.lower()
            or query in (r["lease"].bien.titre_annonce or "").lower()
        ]
    for row in shown:
        row["reminder"] = (
            _reminder_link(request.agency, row, period) if row["status"] != "paye" else ""
        )

    selected = None
    wanted = request.GET.get("quittance", "")
    if wanted.isdigit():
        selected = next(
            (r["payment"] for r in rows if r["payment"] and r["payment"].pk == int(wanted)),
            None,
        )
    first_late = next(
        (r for r in rows if r["status"] == "impaye" and r["lease"].tenant_whatsapp), None
    )
    return _render(
        request,
        "gestion/payments.html",
        "paiements",
        {
            "period": period,
            "previous": services.shift_month(period, -1),
            "following": services.shift_month(period, 1),
            "rows": shown,
            "summary": summary,
            "earlier_late": [r for r in services.arrears(request.agency) if r["period"] < period],
            "status": status,
            "query": query,
            "selected": selected,
            "words": services.amount_in_words(selected.amount_paid) if selected else "",
            "reminder_first": _reminder_link(request.agency, first_late, period) if first_late else "",
        },
    )


@agency_required
def payment_add(request):
    agency = request.agency
    if request.method == "POST":
        form = PaymentForm(request.POST, agency=agency)
        with transaction.atomic():
            if form.is_valid():
                data = form.cleaned_data
                lease = Lease.objects.select_for_update().get(pk=data["lease"].pk)
                payment, _ = RentPayment.objects.get_or_create(
                    lease=lease,
                    period=data["month"],
                    defaults={"amount_due": lease.monthly_rent},
                )
                payment.amount_paid += data["amount"]
                payment.method = data["method"]
                payment.paid_on = data["paid_on"]
                payment.sent_at = None
                payment.save()
                messages.success(request, "Paiement enregistré.")
                return redirect(
                    f"{reverse('agence-paiements')}?mois={payment.period:%Y-%m}&quittance={payment.pk}"
                )
    else:
        initial = {"month": services.parse_month(request.GET.get("mois"))}
        wanted = request.GET.get("bail", "")
        if wanted.isdigit():
            lease = Lease.objects.filter(pk=wanted, bien__agency=agency).first()
            if lease:
                existing = lease.payments.filter(period=initial["month"]).first()
                initial["lease"] = lease.pk
                initial["amount"] = existing.remaining if existing else lease.monthly_rent
        form = PaymentForm(initial=initial, agency=agency)
    return _render(request, "gestion/payment_form.html", "paiements", {"form": form})


def _payment(request, pk):
    return get_object_or_404(
        RentPayment.objects.select_related("lease", "lease__bien", "lease__bien__localite"),
        pk=pk,
        lease__bien__agency=request.agency,
        amount_paid__gt=0,
    )


@agency_required
def receipt(request, pk):
    payment = _payment(request, pk)
    return _render(
        request,
        "gestion/receipt.html",
        "paiements",
        {"payment": payment, "words": services.amount_in_words(payment.amount_paid)},
    )


@agency_required
@require_POST
def receipt_send(request, pk):
    payment = _payment(request, pk)
    phone = whatsapp_digits(payment.lease.tenant_phone)
    if not phone:
        messages.error(request, "Ce locataire n’a pas de numéro WhatsApp.")
        return redirect("agence-quittance", pk=payment.pk)
    kind = "quittance" if payment.is_settled else "reçu"
    text = (
        f"Bonjour {payment.lease.tenant_name}, {kind} n° {payment.receipt_number} : "
        f"{payment.amount_paid} FCFA reçus pour {formats.date_format(payment.period, 'F Y')}. "
        f"Merci. {request.agency.name}"
    )
    payment.sent_at = timezone.now()
    payment.save(update_fields=["sent_at"])
    return redirect(f"https://wa.me/{phone}?text={quote(text)}")


def _csv_cell(value):
    """Évite qu'un tableur interprète une saisie comme une formule."""
    text = str(value)
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@agency_required
def payments_export(request):
    period = services.parse_month(request.GET.get("mois"))
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="loyers-{period:%Y-%m}.csv"'
    response.write("﻿")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(["Locataire", "Bien", "Référence", "Dû", "Payé", "Reste", "Statut"])
    for row in services.rent_rows(request.agency, period):
        lease = row["lease"]
        writer.writerow(
            [
                _csv_cell(lease.tenant_name),
                _csv_cell(lease.bien.titre_annonce),
                lease.bien.reference,
                row["due"],
                row["paid"],
                row["remaining"],
                row["label"],
            ]
        )
    return response


# ------------------------------------------------------------------ Demandes


@agency_required
def leads(request):
    queryset = _leads(request.agency).order_by("-created_at")
    status = request.GET.get("statut", "")
    if status in dict(LEAD_STATUS_CHOICES):
        queryset = queryset.filter(lead_status=status)
    page = Paginator(queryset, PAGE_SIZE).get_page(request.GET.get("page"))
    return _render(
        request,
        "gestion/leads.html",
        "demandes",
        {
            "page": page,
            "rows": [(lead, LEAD_STYLES[lead.lead_status]) for lead in page],
            "statuses": LEAD_STATUS_CHOICES,
            "status": status,
            "members": request.agency.members.select_related("user"),
        },
    )


@agency_required
@require_POST
def lead_update(request, pk):
    lead = get_object_or_404(_leads(request.agency), pk=pk)
    status = request.POST.get("lead_status")
    if status in dict(LEAD_STATUS_CHOICES):
        lead.lead_status = status
    agent = request.POST.get("agent", "")
    lead.assigned_to = (
        request.agency.members.filter(pk=agent).first() if agent.isdigit() else None
    )
    lead.save(update_fields=["lead_status", "assigned_to", "update_at"])
    messages.success(request, "Demande mise à jour.")
    return redirect("agence-demandes")


# ------------------------------------------------------------------ Propriétaires, locataires, équipe


@agency_required
def owners(request):
    form = OwnerContactForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        owner = form.save(commit=False)
        owner.agency = request.agency
        owner.save()
        messages.success(request, "Propriétaire ajouté.")
        return redirect("agence-proprietaires")
    queryset = (
        Proprietaire.objects.filter(agency=request.agency)
        .annotate(total=Count("proprietes"))
        .order_by("nom")
    )
    return _render(
        request, "gestion/owners.html", "proprietaires", {"owners": queryset, "form": form}
    )


@agency_required
def tenants(request):
    if request.method == "POST":
        form = LeaseForm(request.POST, agency=request.agency)
        if form.is_valid():
            with transaction.atomic():
                lease = form.save()
                lease.bien.disponibilite = "loue"
                lease.bien.save(update_fields=["disponibilite", "update_at"])
                services.record_transaction(lease.bien)
            messages.success(request, "Bail créé. Le bien est marqué comme loué.")
            return redirect("agence-locataires")
    else:
        form = LeaseForm(agency=request.agency)
    today = timezone.localdate()
    queryset = (
        Lease.objects.filter(bien__agency=request.agency)
        .select_related("bien", "bien__localite")
        .order_by("end_date", "tenant_name")
    )
    return _render(
        request,
        "gestion/tenants.html",
        "locataires",
        {"leases": queryset, "form": form, "today": today},
    )


@agency_required
@require_POST
def lease_end(request, pk):
    lease = get_object_or_404(Lease, pk=pk, bien__agency=request.agency, end_date=None)
    with transaction.atomic():
        lease.end_date = max(timezone.localdate(), lease.start_date)
        lease.save(update_fields=["end_date"])
        lease.bien.disponibilite = "disponible"
        lease.bien.save(update_fields=["disponibilite", "update_at"])
    messages.success(request, "Bail clôturé. Le bien est de nouveau disponible.")
    return redirect("agence-locataires")


@agency_required
def team(request):
    return _render(
        request,
        "gestion/team.html",
        "equipe",
        {"members": request.agency.members.select_related("user")},
    )
