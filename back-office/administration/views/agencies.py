from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse

from core.utils import whatsapp_digits
from gestion import onboarding
from gestion.models import Agency, AgencyMember
from partenariat.models import STAGE_CHOICES, AgencyRealEstate
from propriete.models import Proprietes

from ..forms import AgencyForm, ApplicationForm, MemberInviteForm
from ..services import OPEN_STAGES, csv_response, log, page, paginate, staff_required

LINK_KEY = "bo_activation_link"


def remember_link(request, user, base_url, path, phone="", email="", staff=False, mail_sent=None):
    """Garde le lien d'activation pour l'afficher une seule fois (jamais dans une URL)."""
    request.session[LINK_KEY] = {
        "url": f"{base_url}{path}",
        "identifier": user.get_username(),
        "name": user.get_full_name() or user.get_username(),
        "phone": whatsapp_digits(phone),
        "email": email or user.email,
        "staff": staff,
        "mail_sent": mail_sent,
    }


@staff_required()
def activation_link(request):
    data = request.session.pop(LINK_KEY, None)
    if not data:
        messages.error(request, "Ce lien n’est affiché qu’une fois. Générez-en un nouveau.")
        return redirect("bo-agences")
    if data.get("staff"):
        text = (
            f"Bonjour {data['name']}, voici votre accès à l’administration LouhSira. "
            f"Identifiant : {data['identifier']}. Choisissez votre mot de passe ici "
            f"(lien personnel, valable 3 jours, utilisable une seule fois) : {data['url']} "
            f"À la première connexion, une application d’authentification vous sera demandée "
            f"(Google Authenticator par exemple)."
        )
    else:
        text = (
            f"Bonjour {data['name']}, votre accès LouhSira est prêt. Identifiant : {data['identifier']}. "
            f"Choisissez votre mot de passe ici (lien valable 3 jours) : {data['url']}"
        )
    return page(
        request,
        "backoffice/link.html",
        "equipe" if data.get("staff") else "agences",
        {
            "link": data,
            "whatsapp": f"https://wa.me/{data['phone']}?text={quote(text)}" if data["phone"] else "",
            "mail": f"mailto:{data['email']}?subject={quote('Votre accès LouhSira')}&body={quote(text)}"
            if data["email"]
            else "",
        },
    )


def _agency_rows(status, query, city):
    rows = []
    if status in ("", "actives", "suspendues"):
        agencies = Agency.objects.annotate(
            total=Count("proprietes", distinct=True),
            online=Count("proprietes", filter=Q(proprietes__publish=True), distinct=True),
            published=Count(
                "proprietes", filter=Q(proprietes__published_at__isnull=False), distinct=True
            ),
            clean=Count(
                "proprietes",
                filter=Q(proprietes__published_at__isnull=False, proprietes__corrections_count=0),
                distinct=True,
            ),
        ).prefetch_related("members__user")
        if status == "actives":
            agencies = agencies.filter(publish=True)
        elif status == "suspendues":
            agencies = agencies.filter(publish=False)
        for agency in agencies:
            boss = next((m for m in agency.members.all() if m.role == "responsable"), None)
            rows.append(
                {
                    "name": agency.name,
                    "initials": agency.initials,
                    "place": ", ".join(p for p in [agency.city, agency.district] if p),
                    "city": agency.city,
                    "manager": boss.display_name if boss else "—",
                    "online": agency.online,
                    "total": agency.total,
                    "first_pass": f"{round(agency.clean * 100 / agency.published)} %"
                    if agency.published
                    else "—",
                    "status": ("Active", "pill-green") if agency.publish else ("Suspendue", "pill-red"),
                    "advisor": agency.advisor_name,
                    "url": reverse("bo-agence", args=[agency.pk]),
                }
            )
    if status in ("", "onboarding"):
        for item in AgencyRealEstate.objects.filter(stage__in=OPEN_STAGES).select_related("advisor"):
            rows.append(
                {
                    "name": item.name_agency or "Sans nom",
                    "initials": "".join(w[0] for w in (item.name_agency or "?").split()[:2]).upper(),
                    "place": item.city or "—",
                    "city": item.city or "",
                    "manager": item.name_representative or "—",
                    "online": 0,
                    "total": 0,
                    "first_pass": "—",
                    "status": (item.get_stage_display(), "pill-amber"),
                    "advisor": (item.advisor.get_full_name() or item.advisor.username)
                    if item.advisor
                    else "",
                    "url": reverse("bo-demande-agence", args=[item.pk]),
                }
            )
    if query:
        low = query.lower()
        rows = [r for r in rows if low in r["name"].lower() or low in r["manager"].lower()]
    if city:
        rows = [r for r in rows if r["city"] == city]
    return rows


@staff_required()
def agencies(request):
    status = request.GET.get("statut", "")
    query = request.GET.get("q", "").strip()
    city = request.GET.get("ville", "")
    rows = _agency_rows(status, query, city)

    stages = []
    for value, label in STAGE_CHOICES[:3]:
        items = AgencyRealEstate.objects.filter(stage=value).order_by("created_at")
        stages.append({"value": value, "label": label, "count": items.count(), "items": items[:3]})
    active = Agency.objects.filter(publish=True).count()
    suspended = Agency.objects.filter(publish=False).count()
    onboarding_count = AgencyRealEstate.objects.filter(stage__in=OPEN_STAGES).count()
    return page(
        request,
        "backoffice/agencies.html",
        "agences",
        {
            "results": paginate(request, rows, 10),
            "status": status,
            "query": query,
            "city": city,
            "cities": sorted({r["city"] for r in _agency_rows("", "", "") if r["city"]}),
            "stages": stages,
            "active_count": active,
            "tabs": [
                ("", "Toutes", active + suspended + onboarding_count),
                ("actives", "Actives", active),
                ("onboarding", "En onboarding", onboarding_count),
                ("suspendues", "Suspendues", suspended),
            ],
        },
    )


@staff_required()
def agencies_export(request):
    rows = [
        [r["name"], r["place"], r["manager"], r["online"], r["total"], r["first_pass"], r["status"][0], r["advisor"]]
        for r in _agency_rows("", "", "")
    ]
    return csv_response(
        "agences.csv",
        ["Agence", "Ville", "Responsable", "En ligne", "Biens", "Validées du 1er coup", "Statut", "Conseiller"],
        rows,
    )


@staff_required("agencies")
def application_new(request):
    """Inviter une agence : ouvre un dossier à instruire."""
    form = ApplicationForm(request.POST or None, initial={"advisor": request.user.pk})
    if request.method == "POST" and form.is_valid():
        item = form.save(commit=False)
        item.stage = "documents"
        item.save()
        log(request, f"a ouvert le dossier de l’agence {item.name_agency}",
            f"DOS-{item.pk}", reverse("bo-demande-agence", args=[item.pk]), icon="building_2")
        messages.success(request, "Dossier ouvert. Vérifiez les documents puis activez le compte.")
        return redirect("bo-demande-agence", pk=item.pk)
    return page(request, "backoffice/application.html", "agences", {"form": form, "item": None})


@staff_required()
def application(request, pk):
    item = get_object_or_404(AgencyRealEstate.objects.select_related("agency", "advisor"), pk=pk)
    here = reverse("bo-demande-agence", args=[pk])
    closed = item.stage in ("activee", "refusee")
    if request.method == "POST":
        if not request.perms["agencies"] or closed:
            messages.error(request, "Action impossible sur ce dossier.")
            return redirect(here)
        form = ApplicationForm(request.POST, instance=item)
        action = request.POST.get("action", "enregistrer")
        if form.is_valid():
            item = form.save()
            if action == "refuser":
                item.stage = "refusee"
                item.save(update_fields=["stage", "update_at"])
                log(request, f"a refusé la demande de {item.name_agency}", f"DOS-{item.pk}", here, icon="x")
                messages.success(request, "Demande refusée.")
                return redirect(here)
            if action == "activer":
                try:
                    with transaction.atomic():
                        agency, member = onboarding.activate_application(item, request.user)
                except onboarding.OnboardingError as error:
                    messages.error(request, str(error))
                    return redirect(here)
                log(request, f"a validé l’agence {agency.name} et créé son compte", f"DOS-{item.pk}",
                    reverse("bo-agence", args=[agency.pk]), icon="badge_check")
                remember_link(request, member.user, settings.SITE_URL,
                              onboarding.activation_path(member.user), agency.phone, agency.email)
                return redirect("bo-lien")
            if action in ("documents", "formation"):
                item.stage = action
                item.save(update_fields=["stage", "update_at"])
                log(request, f"a passé {item.name_agency} à l’étape « {item.get_stage_display()} »",
                    f"DOS-{item.pk}", here, icon="building_2")
            messages.success(request, "Dossier mis à jour.")
            return redirect(here)
    else:
        form = ApplicationForm(instance=item)
    stages = [value for value, _ in STAGE_CHOICES[:4]]
    position = stages.index(item.stage) if item.stage in stages else -1
    return page(
        request,
        "backoffice/application.html",
        "agences",
        {
            "form": form,
            "item": item,
            "closed": closed,
            "steps": [(label, index <= position) for index, (_, label) in enumerate(STAGE_CHOICES[:4])],
        },
    )


def _manageable(member):
    """Un compte de l'équipe interne ne se gère jamais depuis une fiche agence."""
    user = member.user
    return not (user.is_staff or user.is_superuser or hasattr(user, "staff_profile"))


@staff_required()
def agency(request, pk):
    item = get_object_or_404(Agency, pk=pk)
    here = reverse("bo-agence", args=[pk])
    form = AgencyForm(instance=item)
    invite = MemberInviteForm()

    if request.method == "POST":
        if not request.perms["agencies"]:
            messages.error(request, "Votre rôle ne permet pas de modifier les agences.")
            return redirect(here)
        action = request.POST.get("action")
        if action == "enregistrer":
            form = AgencyForm(request.POST, instance=item)
            if form.is_valid():
                form.save()
                log(request, f"a modifié la fiche de l’agence {item.name}", f"AG-{pk}", here, icon="building_2")
                messages.success(request, "Fiche enregistrée.")
                return redirect(here)
        elif action == "suspendre":
            reason = request.POST.get("reason", "").strip()
            if not reason:
                messages.error(request, "Indiquez le motif de la suspension.")
            else:
                item.publish = False
                item.suspended_reason = reason[:220]
                item.save(update_fields=["publish", "suspended_reason", "update_at"])
                log(request, f"a suspendu l’agence {item.name} ({reason})", f"AG-{pk}", here, icon="x")
                messages.success(request, "Agence suspendue : ses annonces ne sont plus visibles.")
            return redirect(here)
        elif action == "reactiver":
            item.publish = True
            item.suspended_reason = ""
            item.save(update_fields=["publish", "suspended_reason", "update_at"])
            log(request, f"a réactivé l’agence {item.name}", f"AG-{pk}", here, icon="badge_check")
            messages.success(request, "Agence réactivée.")
            return redirect(here)
        elif action == "inviter":
            invite = MemberInviteForm(request.POST)
            if invite.is_valid():
                data = invite.cleaned_data
                identifier = data["identifier"].strip()
                if "@" not in identifier:
                    identifier = whatsapp_digits(identifier)
                try:
                    with transaction.atomic():
                        member = onboarding.create_member(item, identifier, data["full_name"], data["role"])
                except onboarding.OnboardingError as error:
                    messages.error(request, str(error))
                    return redirect(here)
                log(request, f"a créé un compte pour {data['full_name']} ({item.name})", f"AG-{pk}", here, icon="user_round")
                remember_link(request, member.user, settings.SITE_URL,
                              onboarding.activation_path(member.user), item.phone)
                return redirect("bo-lien")
        elif action in ("lien", "desactiver", "activer-compte"):
            wanted = request.POST.get("member", "")
            member = (
                AgencyMember.objects.select_related("user").filter(agency=item, pk=wanted).first()
                if wanted.isdigit()
                else None
            )
            if not member or not _manageable(member):
                messages.error(request, "Ce compte ne se gère pas ici.")
                return redirect(here)
            if action == "lien":
                log(request, f"a généré un lien de mot de passe pour {member.display_name}", f"AG-{pk}", here, icon="lock")
                remember_link(request, member.user, settings.SITE_URL,
                              onboarding.activation_path(member.user), member.phone or item.phone)
                return redirect("bo-lien")
            member.user.is_active = action == "activer-compte"
            member.user.save(update_fields=["is_active"])
            verb = "réactivé" if member.user.is_active else "désactivé"
            log(request, f"a {verb} le compte de {member.display_name}", f"AG-{pk}", here, icon="lock")
            messages.success(request, f"Compte {verb}.")
            return redirect(here)

    listings = Proprietes.objects.filter(agency=item)
    commissions = item.commissions.exclude(status="annulee")
    return page(
        request,
        "backoffice/agency.html",
        "agences",
        {
            "agency": item,
            "form": form,
            "invite": invite,
            "members": item.members.select_related("user").order_by("-role", "pk"),
            "listings": listings.select_related("localite").order_by("-created_at")[:8],
            "online": listings.filter(publish=True).count(),
            "total": listings.count(),
            "pending": listings.filter(publish=False, moderation="validation").count(),
            "due": commissions.exclude(status="encaissee").aggregate(t=Sum("commission"))["t"] or 0,
            "paid": commissions.filter(status="encaissee").aggregate(t=Sum("commission"))["t"] or 0,
        },
    )
