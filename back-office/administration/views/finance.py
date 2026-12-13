from datetime import timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import quote

from django.contrib import messages
from django.db import transaction
from django.db.models import Q, Sum
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import formats, timezone
from django.views.decorators.http import require_POST

from gestion.models import COMMISSION_STATUS, Commission, CommissionRate
from gestion.services import (
    amount_in_words,
    commission_amount,
    month_start,
    parse_month,
    shift_month,
)

from ..forms import RateForm
from ..services import csv_response, log, page, paginate, staff_required


def _filtered(request):
    queryset = Commission.objects.select_related("agency")
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(
            Q(listing_label__icontains=query)
            | Q(agency__name__icontains=query)
            | Q(invoice_number__icontains=query)
            | Q(reference__icontains=query)
        )
    month = request.GET.get("mois", "")
    if month:
        start = parse_month(month)
        queryset = queryset.filter(
            concluded_on__gte=start, concluded_on__lt=shift_month(start, 1)
        )
    kind = request.GET.get("type", "")
    if kind in ("location", "vente"):
        queryset = queryset.filter(kind=kind)
    status = request.GET.get("statut", "")
    if status == "retard":
        queryset = queryset.filter(status="facturee", due_on__lt=timezone.localdate())
    elif status in dict(COMMISSION_STATUS):
        queryset = queryset.filter(status=status)
    return queryset


def _total(queryset):
    return queryset.aggregate(t=Sum("commission"))["t"] or 0


def _reminder(commission):
    agency = commission.agency
    if not (commission.is_late and agency.whatsapp_number):
        return ""
    text = (
        f"Bonjour, la facture LouhSira {commission.invoice_number} de {commission.commission} FCFA "
        f"est arrivée à échéance le {formats.date_format(commission.due_on, 'j F Y')}. Merci."
    )
    return f"https://wa.me/{agency.whatsapp_number}?text={quote(text)}"


@staff_required("finance")
def commissions(request):
    today = timezone.localdate()
    month = parse_month(request.GET.get("mois")) if request.GET.get("mois") else month_start(today)
    of_month = Commission.objects.filter(
        concluded_on__gte=month, concluded_on__lt=shift_month(month, 1)
    ).exclude(status="annulee")
    previous = _total(
        Commission.objects.filter(
            concluded_on__gte=shift_month(month, -1), concluded_on__lt=month
        ).exclude(status="annulee")
    )
    total = _total(of_month)
    collected = _total(of_month.filter(status="encaissee"))
    late = Commission.objects.filter(status="facturee", due_on__lt=today)
    results = paginate(request, _filtered(request), 10)
    return page(
        request,
        "backoffice/commissions.html",
        "commissions",
        {
            "month": month,
            "total": total,
            "trend": round((total - previous) * 100 / previous) if previous else None,
            "collected": collected,
            "rate_collected": round(collected * 100 / total) if total else 0,
            "outstanding": _total(of_month.exclude(status="encaissee")),
            "late_total": _total(late),
            "late_count": late.count(),
            "concluded": of_month.count(),
            "locations": of_month.filter(kind="location").count(),
            "sales": of_month.filter(kind="vente").count(),
            "rates": CommissionRate.current(),
            "rate_form": RateForm(instance=CommissionRate.current()),
            "results": results,
            "rows": [(c, _reminder(c)) for c in results],
            "statuses": COMMISSION_STATUS,
        },
    )


@staff_required("rates")
@require_POST
def rates_update(request):
    form = RateForm(request.POST, instance=CommissionRate.current())
    if form.is_valid():
        rates = form.save()
        log(request, f"a modifié le barème (location {rates.location_pct} %, vente {rates.vente_pct} %)",
            url=reverse("bo-commissions"), icon="wallet")
        messages.success(request, "Barème enregistré. Il s’applique aux prochaines transactions.")
    else:
        messages.error(request, "Barème invalide : des taux entre 0 et 100 %.")
    return redirect("bo-commissions")


def _next_invoice_number(today):
    prefix = f"F-{today.year}-"
    last = (
        Commission.objects.filter(invoice_number__startswith=prefix)
        .order_by("-invoice_number")
        .values_list("invoice_number", flat=True)
        .first()
    )
    return f"{prefix}{(int(last.rsplit('-', 1)[1]) + 1) if last else 1:04d}"


@staff_required("finance")
@require_POST
def commission_action(request, pk):
    action = request.POST.get("action")
    today = timezone.localdate()
    back = request.POST.get("next") == "factures"
    with transaction.atomic():
        item = get_object_or_404(Commission.objects.select_for_update(), pk=pk)
        label = f"{item.reference or item.listing_label} ({item.agency.name})"
        if action == "facturer" and item.status == "a_facturer":
            raw = request.POST.get("rate", "").replace(",", ".").strip()
            if raw:
                try:
                    rate = Decimal(raw)
                except InvalidOperation:
                    rate = None
                if rate is None or not rate.is_finite() or not 0 < rate <= 100:
                    messages.error(request, "Taux invalide.")
                    return redirect("bo-commissions")
                item.rate = rate.quantize(Decimal("0.01"))
                item.commission = commission_amount(item.amount, item.rate)
            item.status = "facturee"
            item.invoice_number = _next_invoice_number(today)
            item.invoiced_on = today
            item.due_on = today + timedelta(days=CommissionRate.current().invoice_days)
            item.save()
            log(request, f"a émis la facture {item.invoice_number} pour {label}", item.invoice_number,
                reverse("bo-facture", args=[item.pk]), icon="receipt")
            messages.success(request, f"Facture {item.invoice_number} créée.")
        elif action == "encaisser" and item.status == "facturee":
            item.status = "encaissee"
            item.paid_on = today
            item.save(update_fields=["status", "paid_on"])
            log(request, f"a enregistré l’encaissement de {item.invoice_number}", item.invoice_number,
                reverse("bo-facture", args=[item.pk]), icon="wallet")
            messages.success(request, "Encaissement enregistré.")
        elif action == "annuler" and item.status == "a_facturer":
            item.status = "annulee"
            item.save(update_fields=["status"])
            log(request, f"a annulé la commission de {label}", url=reverse("bo-commissions"), icon="x")
            messages.success(request, "Commission annulée.")
        else:
            messages.error(request, "Action impossible sur cette commission.")
    return redirect("bo-facturation" if back else "bo-commissions")


@staff_required("finance")
def commissions_export(request):
    rows = [
        [
            c.concluded_on.strftime("%d/%m/%Y"),
            c.listing_label,
            c.agency.name,
            c.get_kind_display(),
            c.amount,
            c.rate,
            c.commission,
            "En retard" if c.is_late else c.get_status_display(),
            c.invoice_number,
        ]
        for c in _filtered(request)
    ]
    log(request, "a exporté les commissions", icon="download")
    return csv_response(
        "commissions.csv",
        ["Date", "Bien", "Agence", "Type", "Montant", "Taux", "Commission", "Statut", "Facture"],
        rows,
    )


@staff_required("finance")
def invoices(request):
    queryset = _filtered(request).exclude(invoice_number="").order_by("-invoice_number")
    results = paginate(request, queryset)
    return page(
        request,
        "backoffice/invoices.html",
        "facturation",
        {
            "results": results,
            "rows": [(c, _reminder(c)) for c in results],
            "open_total": _total(Commission.objects.filter(status="facturee")),
        },
    )


@staff_required("finance")
def invoice(request, pk):
    item = get_object_or_404(Commission.objects.select_related("agency").exclude(invoice_number=""), pk=pk)
    return page(
        request,
        "backoffice/invoice.html",
        "facturation",
        {"item": item, "words": amount_in_words(item.commission)},
    )
