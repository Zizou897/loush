"""Calculs de loyers et petits utilitaires de l'espace agence."""

from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q
from django.utils import timezone

from .models import Commission, CommissionRate, Lease

RENT_STATUS = {
    "paye": ("Payé", "pill-green"),
    "partiel": ("Partiel", "pill-amber"),
    "impaye": ("Impayé", "pill-red"),
    "attente": ("À venir", "pill-soft"),
}


def month_start(value=None):
    value = value or timezone.localdate()
    return date(value.year, value.month, 1)


def shift_month(period, months):
    index = period.year * 12 + period.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)


def parse_month(raw):
    """« 2026-10 » -> 1er octobre 2026 ; mois courant si absent ou invalide."""
    try:
        year, month = (int(part) for part in str(raw).split("-")[:2])
        if 2000 <= year <= 2100:
            return date(year, month, 1)
    except (ValueError, TypeError):
        pass
    return month_start()


def active_leases(agency, period):
    following = shift_month(period, 1)
    return (
        Lease.objects.filter(bien__agency=agency, start_date__lt=following)
        .filter(Q(end_date__isnull=True) | Q(end_date__gte=period))
        .select_related("bien", "bien__localite", "bien__type_propriete")
    )


def rent_rows(agency, period, today=None):
    """Une ligne par bail actif dans le mois, avec ou sans paiement enregistré."""
    leases = list(active_leases(agency, period))
    payments = {}
    if leases:
        from .models import RentPayment

        payments = {
            p.lease_id: p
            for p in RentPayment.objects.filter(lease__in=leases, period=period)
        }
    rows = []
    for lease in leases:
        payment = payments.get(lease.pk)
        due = payment.amount_due if payment else lease.monthly_rent
        paid = payment.amount_paid if payment else 0
        if paid >= due:
            status = "paye"
        elif paid:
            status = "partiel"
        elif lease.is_late(period, today):
            status = "impaye"
        else:
            status = "attente"
        label, css = RENT_STATUS[status]
        rows.append(
            {
                "lease": lease,
                "payment": payment,
                "due": due,
                "paid": paid,
                "remaining": max(due - paid, 0),
                "status": status,
                "label": label,
                "css": css,
            }
        )
    return rows


def arrears(agency, today=None, months=12):
    """Loyers échus et non soldés sur les derniers mois, du plus ancien au plus récent."""
    current = month_start(today)
    late = []
    for offset in range(1 - months, 1):
        period = shift_month(current, offset)
        for row in rent_rows(agency, period, today):
            if row["remaining"] and row["lease"].is_late(period, today):
                late.append({**row, "period": period})
    return late


def commission_amount(amount, rate):
    return int((Decimal(amount) * Decimal(rate) / 100).quantize(Decimal("1"), ROUND_HALF_UP))


def record_transaction(listing):
    """Crée la commission quand un bien diffusé sur LouhSira est loué ou vendu.

    Sans effet si le bien n'a jamais été en ligne ou si la même transaction a
    déjà été enregistrée dans les 30 derniers jours.
    """
    was_online = listing.publish or listing.published_at or listing.verified_at
    if not (listing.agency_id and listing.prix_propriete and was_online):
        return None
    today = timezone.localdate()
    recent = Commission.objects.filter(
        listing=listing, concluded_on__gte=today - timedelta(days=30)
    ).exclude(status="annulee")
    if recent.exists():
        return None
    rates = CommissionRate.current()
    kind = "location" if listing.is_rental else "vente"
    rate = rates.location_pct if listing.is_rental else rates.vente_pct
    return Commission.objects.create(
        agency=listing.agency,
        listing=listing,
        listing_label=listing.titre_annonce or listing.reference,
        reference=listing.reference,
        kind=kind,
        amount=listing.prix_propriete,
        rate=rate,
        commission=commission_amount(listing.prix_propriete, rate),
        concluded_on=today,
    )


def rent_summary(rows):
    expected = sum(r["due"] for r in rows)
    collected = sum(r["paid"] for r in rows)
    partial = [r for r in rows if r["status"] == "partiel"]
    unpaid = [r for r in rows if r["status"] == "impaye"]
    return {
        "tenants": len(rows),
        "expected": expected,
        "collected": collected,
        "rate": round(collected * 100 / expected) if expected else 0,
        "partial_count": len(partial),
        "partial_remaining": sum(r["remaining"] for r in partial),
        "unpaid_count": len(unpaid),
        "unpaid_amount": sum(r["remaining"] for r in unpaid),
        "paid_count": sum(1 for r in rows if r["status"] == "paye"),
    }


# ---------------------------------------------------------------- Montants en lettres

UNITS = (
    "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize "
    "quatorze quinze seize"
).split()
TENS = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante"}


def _below_hundred(n, final):
    if n < 17:
        return UNITS[n]
    if n < 20:
        return f"dix-{UNITS[n - 10]}"
    ten, unit = divmod(n, 10)
    if ten in (7, 9):
        ten, unit = ten - 1, unit + 10
    if ten == 8:
        if unit == 0:
            return "quatre-vingts" if final else "quatre-vingt"
        return f"quatre-vingt-{_below_hundred(unit, final)}"
    word = TENS[ten]
    if unit == 0:
        return word
    if unit in (1, 11) and ten < 8:
        return f"{word} et {_below_hundred(unit, final)}"
    return f"{word}-{_below_hundred(unit, final)}"


def _below_thousand(n, final=True):
    hundreds, rest = divmod(n, 100)
    parts = []
    if hundreds:
        if hundreds > 1:
            parts.append(UNITS[hundreds])
        parts.append("cents" if hundreds > 1 and not rest and final else "cent")
    if rest or not parts:
        parts.append(_below_hundred(rest, final))
    return " ".join(parts)


def number_to_words(n):
    if n == 0:
        return "zéro"
    parts = []
    for size, name in ((1_000_000_000, "milliard"), (1_000_000, "million")):
        count, n = divmod(n, size)
        if count:
            parts.append(f"{_below_thousand(count)} {name}{'s' if count > 1 else ''}")
    thousands, n = divmod(n, 1000)
    if thousands:
        # « mille » est invariable ; « cent » et « vingt » ne s'accordent pas devant lui
        prefix = f"{_below_thousand(thousands, final=False)} " if thousands > 1 else ""
        parts.append(f"{prefix}mille")
    if n:
        parts.append(_below_thousand(n))
    return " ".join(parts)


def amount_in_words(amount):
    words = number_to_words(int(amount))
    link = " de " if words.endswith(("million", "millions", "milliard", "milliards")) else " "
    sentence = f"{words}{link}francs CFA"
    return sentence[0].upper() + sentence[1:]
