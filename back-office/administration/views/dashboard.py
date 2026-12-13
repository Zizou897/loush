from datetime import timedelta

from django.db.models import Sum
from django.utils import formats, timezone

from gestion.models import Agency, Commission
from gestion.services import month_start, shift_month
from partenariat.models import AgencyRealEstate
from propriete.models import Proprietes
from propriete.moderation import progress
from reserves.models import Reservation

from ..models import AuditEntry
from ..services import OPEN_STAGES, page, pending_listings, staff_required


def _human_delay(delta):
    minutes = int(delta.total_seconds() // 60)
    hours, minutes = divmod(minutes, 60)
    if hours >= 48:
        return f"{hours // 24} j"
    return f"{hours} h {minutes:02d}" if hours else f"{minutes} min"


def _commission_total(start, end):
    return (
        Commission.objects.filter(concluded_on__gte=start, concluded_on__lt=end)
        .exclude(status="annulee")
        .aggregate(total=Sum("commission"))["total"]
        or 0
    )


@staff_required()
def dashboard(request):
    now = timezone.now()
    today = timezone.localdate()
    pending = pending_listings().select_related("agency", "localite", "type_propriete")
    day_ago = now - timedelta(hours=24)
    late = pending.filter(submitted_at__lt=day_ago)

    decided = Proprietes.objects.filter(
        published_at__gte=now - timedelta(days=30), submitted_at__isnull=False
    ).values_list("submitted_at", "published_at")
    delays = [done - sent for sent, done in decided if done >= sent]
    average = _human_delay(sum(delays, timedelta()) / len(delays)) if delays else "—"

    month = month_start(today)
    this_month = _commission_total(month, shift_month(month, 1))
    last_month = _commission_total(shift_month(month, -1), month)

    # Demandes de visite par jour, 14 derniers jours
    first = today - timedelta(days=13)
    counts = {}
    for created in Reservation.objects.filter(created_at__date__gte=first).values_list(
        "created_at", flat=True
    ):
        day = timezone.localtime(created).date()
        counts[day] = counts.get(day, 0) + 1
    peak = max(counts.values(), default=1)
    days = []
    for offset in range(14):
        day = first + timedelta(days=offset)
        value = counts.get(day, 0)
        days.append(
            {
                "label": day.day,
                "full": formats.date_format(day, "j F"),
                "value": value,
                "height": round(value * 100 / peak),
                "today": day == today,
            }
        )

    queue = []
    for listing in pending.prefetch_related("pictures").order_by("submitted_at")[:5]:
        done, total = progress(listing)
        queue.append(
            {
                "listing": listing,
                "done": done,
                "total": total,
                "late": bool(listing.submitted_at and listing.submitted_at < day_ago),
            }
        )

    late_invoices = [
        c for c in Commission.objects.filter(status="facturee").select_related("agency") if c.is_late
    ]
    return page(
        request,
        "backoffice/dashboard.html",
        "tableau",
        {
            "today": today,
            "pending_count": pending.count(),
            "late_count": late.count(),
            "oldest_unassigned": late.filter(reviewer=None).order_by("submitted_at").first(),
            "average": average,
            "online": Proprietes.objects.public().count(),
            "online_week": Proprietes.objects.public()
            .filter(published_at__gte=now - timedelta(days=7))
            .count(),
            "agencies": Agency.objects.filter(publish=True).count(),
            "onboarding": AgencyRealEstate.objects.filter(stage__in=OPEN_STAGES).count(),
            "to_check": AgencyRealEstate.objects.filter(stage__in=("recue", "documents")).count(),
            "commissions": this_month,
            "trend": round((this_month - last_month) * 100 / last_month) if last_month else None,
            "previous_month": shift_month(month, -1),
            "late_invoices": late_invoices,
            "queue": queue,
            "days": days,
            "demand_total": sum(counts.values()),
            "activity": AuditEntry.objects.exclude(icon__in=["lock", "log_out"])[:6],
        },
    )
