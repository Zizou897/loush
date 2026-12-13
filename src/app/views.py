from django.contrib import messages
from django.core import signing
from django.core.paginator import Paginator
from django.db.models import F
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from gestion.models import Agency
from partenariat.forms import OwnerForm, PartnerForm, SearcherForm
from propriete.models import Proprietes
from reserves.forms import AlertForm, ContactForm, VisitForm

from . import search as engine
from .models import (
    CGU,
    About,
    AboutBanner,
    Partenaire,
    Team,
    Valeur,
    Vision,
)

PAGE_SIZE = 12


def home(request):
    tab = request.GET.get("voir", "louer")
    if tab not in dict(engine.TRANSACTIONS):
        tab = "louer"
    listings = engine.public_listings()
    featured = (
        engine.by_transaction(listings, "louer")
        .filter(verified_at__isnull=False)
        .exclude(pictures=None)
        .order_by("-verified_at", "-pk")
        .first()
    )
    context = {
        "page": "LouhSira · Le bon logement à Ouagadougou",
        "nav": "louer",
        "tab": tab,
        "tabs": engine.TRANSACTIONS,
        "featured": featured,
        "listings": engine.by_transaction(listings, tab).order_by("-created_at", "-pk")[:8],
        "total": listings.count(),
        "verified_total": listings.filter(verified_at__isnull=False).count(),
        "quartiers": engine.popular_localities(),
        "localites": engine.localities(),
        "types": engine.property_types(),
        "partenaires": Partenaire.objects.filter(publish=True),
        "alert_form": AlertForm(),
    }
    return render(request, "app/layout/index.html", context)


def search_page(request):
    return redirect("catalogue")


def _headline(filters, count, locality, types):
    if len(types) == 1:
        noun = types[0].libele.lower()
    else:
        noun = "terrain" if filters["transaction"] == "terrains" else "bien"
    first, space, rest = noun.partition(" ")
    if count > 1 and not first.endswith(("s", "x")):
        noun = f"{first}s{space}{rest}"
    action = {"louer": " à louer", "acheter": " à vendre"}.get(filters["transaction"], "")
    place = f" à {locality.name}" if locality else " au Burkina Faso"
    return f"{count} {noun}{action}{place}"


def catalogue(request):
    filters = engine.read_filters(request.GET)
    results = engine.search(filters)
    page = Paginator(results, PAGE_SIZE).get_page(request.GET.get("page"))

    localites = engine.localities()
    types = engine.property_types()
    equipments = engine.equipment_choices(14)
    locality = next((l for l in localites if l.pk == filters["localite"]), None)
    chosen_types = [t for t in types if t.pk in filters["types"]]
    agency = Agency.objects.filter(pk=filters["agence"]).first() if filters["agence"] else None

    # Filtres retirables un par un
    chips = []
    for equipment in equipments:
        if equipment.pk in filters["equipements"]:
            params = request.GET.copy()
            params.setlist("equip", [v for v in params.getlist("equip") if v != str(equipment.pk)])
            params.pop("page", None)
            chips.append((equipment.libele, "?" + params.urlencode()))
    for key, label in (
        ("chambres", f"{filters['chambres']} chambres et plus"),
        ("agence", agency.name if agency else ""),
    ):
        if filters[key] and label:
            params = request.GET.copy()
            params.pop(key, None)
            params.pop("page", None)
            chips.append((label, "?" + params.urlencode()))

    pins = []
    for listing in results[:200]:
        point = listing.coordinates
        if point:
            pins.append(
                {
                    # position arrondie : l'adresse exacte reste privée
                    "lat": round(point[0], 3),
                    "lng": round(point[1], 3),
                    "label": listing.price_short,
                    "title": listing.titre_annonce,
                    "url": listing.get_absolute_url(),
                }
            )

    context = {
        "page": "LouhSira · Résultats de recherche",
        "nav": filters["transaction"],
        "filters": filters,
        "results": page,
        "count": page.paginator.count,
        "headline": _headline(filters, page.paginator.count, locality, chosen_types),
        "locality": locality,
        "chosen_types": chosen_types,
        "chips": chips,
        "filter_count": len(filters["equipements"]) + (1 if filters["chambres"] else 0),
        "localites": localites,
        "types": types,
        "equipments": equipments,
        "tabs": engine.TRANSACTIONS,
        "sorts": engine.SORTS,
        "pins": pins,
    }
    return render(request, "app/layout/catalogue.html", context)


def _visible_listing(request, pk):
    """Annonce en ligne, ou aperçu réservé à son agence et à l'équipe LouhSira."""
    listing = get_object_or_404(
        Proprietes.objects.select_related(
            "localite", "type_propriete", "agency"
        ).prefetch_related("pictures", "caracteristique_speciale"),
        pk=pk,
    )
    if listing.publish and (listing.agency is None or listing.agency.publish):
        return listing, False
    # Lien d'aperçu signé, émis par le back-office (valable 1 h)
    token = request.GET.get("apercu", "")
    if token:
        try:
            if signing.loads(token, salt="apercu-annonce", max_age=3600) == listing.pk:
                return listing, True
        except signing.BadSignature:
            pass
    user = request.user
    member = getattr(user, "agency_member", None) if user.is_authenticated else None
    if user.is_staff or (member and member.agency_id == listing.agency_id):
        return listing, True
    raise Http404("Cette annonce n’est pas en ligne.")


def home_detail(request, id):
    listing, preview = _visible_listing(request, id)
    available = not preview and listing.disponibilite not in ("loue", "vendu")
    form = VisitForm()

    if request.method == "POST" and available:
        form = VisitForm(request.POST)
        if form.is_valid():
            visit = form.save(commit=False)
            visit.propriete_reserve = listing
            visit.save()
            messages.success(
                request,
                "Demande envoyée. L’agence vous rappelle pour confirmer la visite.",
            )
            return redirect(listing.get_absolute_url() + "#contacter")
    elif request.method == "GET" and not preview:
        Proprietes.objects.filter(pk=listing.pk).update(vues=F("vues") + 1)

    similar = (
        engine.public_listings()
        .filter(status=listing.status)
        .exclude(pk=listing.pk)
        .order_by("-created_at")
    )
    nearby = list(similar.filter(localite=listing.localite)[:4])
    if len(nearby) < 4:
        nearby += list(similar.exclude(localite=listing.localite)[: 4 - len(nearby)])

    point = listing.coordinates
    agency = listing.agency
    context = {
        "page": f"{listing.titre_annonce} · LouhSira",
        "nav": "terrains" if listing.is_land else ("louer" if listing.is_rental else "acheter"),
        "listing": listing,
        "photos": listing.photos,
        "equipments": listing.caracteristique_speciale.all(),
        "agency": agency,
        "agency_count": engine.public_listings().filter(agency=agency).count() if agency else 0,
        "form": form,
        "preview": preview,
        "available": available,
        "similar": nearby,
        "point": [round(point[0], 3), round(point[1], 3)] if point else None,
        "share_url": request.build_absolute_uri(listing.get_absolute_url()),
    }
    return render(request, "app/layout/home_detail.html", context)


def favorites(request):
    wanted = engine.ids(request.GET.get("ids", "").split(","))[:60]
    context = {
        "page": "Mes favoris · LouhSira",
        "nav": "favoris",
        "listings": engine.public_listings().filter(pk__in=wanted),
        "has_ids": "ids" in request.GET,
    }
    return render(request, "app/layout/favoris.html", context)


def _handle(request, form_class, success, target):
    """Formulaire public classique : valider, enregistrer, confirmer."""
    if request.method == "POST":
        form = form_class(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, success)
            return form, redirect(target)
        return form, None
    return form_class(), None


def alerts(request):
    form, response = _handle(
        request,
        AlertForm,
        "Alerte enregistrée. Les nouvelles annonces vous seront envoyées sur WhatsApp.",
        "alertes",
    )
    if response:
        return response
    context = {"page": "Alertes WhatsApp · LouhSira", "nav": "alertes", "form": form}
    return render(request, "app/layout/alertes.html", context)


def agence(request):
    form, response = _handle(
        request,
        PartnerForm,
        "Demande reçue. Un conseiller vous rappelle ; votre accès est ouvert après vérification.",
        reverse("agence") + "#inscription",
    )
    if response:
        return response
    context = {"page": "Devenir agence partenaire · LouhSira", "nav": "agences", "form": form}
    return render(request, "app/layout/agence.html", context)


def owner_page(request):
    form, response = _handle(
        request,
        OwnerForm,
        "Merci. Notre équipe vous contacte pour visiter votre bien.",
        "owner-page",
    )
    if response:
        return response
    context = {"page": "Confier mon bien · LouhSira", "form": form}
    return render(request, "app/layout/owner.html", context)


def home_searcher(request):
    form, response = _handle(
        request,
        SearcherForm,
        "Recherche enregistrée. Nous vous proposons des biens dès que possible.",
        "home-searcher",
    )
    if response:
        return response
    context = {"page": "Confier ma recherche · LouhSira", "form": form}
    return render(request, "app/layout/home_searcher.html", context)


def contact(request):
    form, response = _handle(
        request,
        ContactForm,
        "Message envoyé. Nous vous répondons dans les heures qui suivent.",
        "contact",
    )
    if response:
        return response
    if request.method == "GET" and request.GET.get("sujet"):
        form = ContactForm(initial={"subject": request.GET["sujet"][:200]})
    context = {"page": "Contact · LouhSira", "form": form}
    return render(request, "app/layout/contact.html", context)


def about(request):
    context = {
        "page": "À propos · LouhSira",
        "banner": AboutBanner.objects.filter(publish=True).first(),
        "about": About.objects.filter(publish=True).first(),
        "vision": Vision.objects.filter(publish=True).first(),
        "valeurs": Valeur.objects.filter(publish=True),
        "team": Team.objects.filter(publish=True),
    }
    return render(request, "app/layout/about.html", context)


def condition_generale(request):
    context = {
        "page": "Conditions d’utilisation · LouhSira",
        "sections": CGU.objects.filter(publish=True),
    }
    return render(request, "app/layout/condition.html", context)


def data_caract(request):
    from propriete.models import CaracteristiqueMaison

    data = list(CaracteristiqueMaison.objects.values_list("libele", flat=True))
    return JsonResponse({"features": data})


def data_local(request):
    from propriete.models import Localite

    data = list(Localite.objects.values_list("name", flat=True))
    return JsonResponse({"features": data})
