"""Recherche d'annonces : lecture des paramètres d'URL et filtrage."""

from django.db.models import Count, Q

from propriete.models import (
    CaracteristiqueMaison,
    Localite,
    Proprietes,
    TypePropriete,
)

TRANSACTIONS = (("louer", "Louer"), ("acheter", "Acheter"), ("terrains", "Terrains"))
SORTS = (
    ("recent", "Plus récents"),
    ("prix_asc", "Prix croissant"),
    ("prix_desc", "Prix décroissant"),
)

LAND = Q(type_propriete__libele__icontains="terrain") | Q(
    type_propriete__libele__icontains="parcelle"
)


def public_listings():
    return (
        Proprietes.objects.public()
        .select_related("localite", "type_propriete", "agency")
        .prefetch_related("pictures")
    )


def by_transaction(queryset, transaction):
    if transaction == "terrains":
        return queryset.filter(LAND)
    if transaction == "acheter":
        return queryset.filter(status="à vendre").exclude(LAND)
    if transaction == "louer":
        return queryset.filter(status="à louer").exclude(LAND)
    return queryset


def to_int(value):
    """Accepte « 200 000 », « 200.000 » ; renvoie None si ce n'est pas un nombre."""
    cleaned = "".join(c for c in str(value or "") if c not in " .,  ")
    if not cleaned.isdigit() or len(cleaned) > 12:
        return None
    return int(cleaned)


def ids(values):
    return [n for n in (to_int(v) for v in values) if n is not None]


def read_filters(params):
    transaction = params.get("transaction", "")
    # Anciennes adresses du catalogue (?status=…&type_propriete=…)
    if not transaction:
        transaction = {"à louer": "louer", "à vendre": "acheter"}.get(
            params.get("status", ""), ""
        )
    if transaction not in dict(TRANSACTIONS):
        transaction = ""
    sort = params.get("tri", "recent")
    return {
        "transaction": transaction,
        "localite": to_int(params.get("localite")),
        "types": ids(params.getlist("type") + params.getlist("type_propriete")),
        "equipements": ids(params.getlist("equip")),
        "budget_min": to_int(params.get("budget_min")),
        "budget_max": to_int(params.get("budget_max")),
        "chambres": to_int(params.get("chambres")),
        "agence": to_int(params.get("agence")),
        "tri": sort if sort in dict(SORTS) else "recent",
    }


def search(filters):
    queryset = by_transaction(public_listings(), filters["transaction"])
    if filters["localite"]:
        queryset = queryset.filter(localite_id=filters["localite"])
    if filters["types"]:
        queryset = queryset.filter(type_propriete_id__in=filters["types"])
    for equipment in filters["equipements"]:
        queryset = queryset.filter(caracteristique_speciale__id=equipment)
    low, high = filters["budget_min"], filters["budget_max"]
    if low is not None and high is not None and low > high:
        low, high = high, low
    if low is not None:
        queryset = queryset.filter(prix_propriete__gte=low)
    if high is not None:
        queryset = queryset.filter(prix_propriete__lte=high)
    if filters["chambres"]:
        queryset = queryset.filter(nbre_chambre__gte=filters["chambres"])
    if filters["agence"]:
        queryset = queryset.filter(agency_id=filters["agence"])

    order = {
        "recent": ["-created_at", "-pk"],
        "prix_asc": ["prix_propriete", "-pk"],
        "prix_desc": ["-prix_propriete", "-pk"],
    }[filters["tri"]]
    return queryset.distinct().order_by(*order)


def localities():
    """Quartiers proposés dans les listes : publiés ou portant une annonce."""
    return (
        Localite.objects.filter(
            Q(publish=True) | Q(localite_propriete__publish=True)
        )
        .distinct()
        .order_by("name")
    )


def popular_localities(limit=11):
    return list(
        Localite.objects.annotate(
            total=Count(
                "localite_propriete",
                filter=Q(localite_propriete__in=Proprietes.objects.public()),
            )
        )
        .filter(total__gt=0)
        .order_by("-total", "name")[:limit]
    )


def property_types():
    return TypePropriete.objects.exclude(libele__isnull=True).order_by("libele")


def equipment_choices(limit=None):
    """Équipements réellement présents sur les annonces en ligne."""
    queryset = (
        CaracteristiqueMaison.objects.filter(proprietes__publish=True)
        .annotate(total=Count("proprietes"))
        .order_by("-total", "libele")
    )
    return list(queryset[:limit]) if limit else list(queryset)
