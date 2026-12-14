from django.conf import settings
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.models import User
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from app.context_processors import DEFAULT_ADDRESS, DEFAULT_EMAIL, DEFAULT_PHONE
from app.models import configuration
from gestion import onboarding
from propriete.models import CaracteristiqueMaison, Localite, TypePropriete

from .. import security
from ..forms import ContactDetailsForm, LocalityForm, StaffInviteForm, StaffRoleForm
from ..models import AuditEntry, StaffProfile
from ..permissions import PERMISSIONS, ROLES
from ..mailing import send_staff_access
from ..mailing import send_staff_access
from ..services import SESSION_2FA, csv_response, log, page, paginate, staff_required
from .agencies import remember_link


def activation_path(user):
    """Même jeton à usage unique que pour les agences, sur le back-office."""
    return onboarding.activation_path(user).replace("/espace-agence", "")


def _send_access(request, profile):
    """Envoie le lien par e-mail et prépare la page qui propose WhatsApp."""
    base = f"{request.scheme}://{request.get_host()}"
    path = activation_path(profile.user)
    sent = send_staff_access(profile.user, base + path, profile.get_role_display(), request.staff.display_name)
    remember_link(request, profile.user, base, path, profile.phone, staff=True, mail_sent=sent)
    return sent


@staff_required()
def team(request):
    form = StaffInviteForm()
    if request.method == "POST":
        if not request.perms["team"]:
            messages.error(request, "Seul l’administrateur principal gère l’équipe.")
            return redirect("bo-equipe")
        form = StaffInviteForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            with transaction.atomic():
                first, _, last = data["full_name"].strip().partition(" ")
                user = User(username=data["email"], email=data["email"], first_name=first, last_name=last)
                user.set_unusable_password()
                user.save()
                profile = StaffProfile.objects.create(user=user, role=data["role"], phone=data["phone"])
            log(request, f"a invité {data['email']} ({dict(ROLES)[data['role']]})",
                url=reverse("bo-equipe"), icon="user_round")
            _send_access(request, profile)
            return redirect("bo-lien")
    members = StaffProfile.objects.select_related("user").order_by("created_at", "pk")
    return page(
        request,
        "backoffice/team.html",
        "equipe",
        {
            "members": members,
            "owner": settings.BACKOFFICE_OWNER_EMAIL,
            "form": form,
            "roles": ROLES,
            "matrix": [(label, [role in allowed for role, _ in ROLES]) for _, label, allowed in PERMISSIONS],
            "entries": AuditEntry.objects.all()[:5] if request.perms["audit"] else [],
        },
    )


def _is_last_super_admin(profile):
    return (
        profile.role == "super_admin"
        and profile.user.is_active
        and not StaffProfile.objects.filter(role="super_admin", user__is_active=True)
        .exclude(pk=profile.pk)
        .exists()
    )


@staff_required("team")
def member(request, pk):
    profile = get_object_or_404(StaffProfile.objects.select_related("user"), pk=pk)
    here = reverse("bo-membre", args=[pk])
    own = profile.user_id == request.user.pk
    if request.method == "POST":
        action = request.POST.get("action")
        if own:
            messages.error(request, "Demandez à un autre super admin de modifier votre accès.")
            return redirect(here)
        if action == "role":
            was_last = _is_last_super_admin(profile)
            form = StaffRoleForm(request.POST, instance=profile)
            if form.is_valid():
                if was_last and form.cleaned_data["role"] != "super_admin":
                    messages.error(request, "Il doit rester au moins un super admin.")
                    return redirect(here)
                form.save()
                log(request, f"a donné le rôle {profile.get_role_display()} à {profile.display_name}",
                    url=here, icon="user_round")
                messages.success(request, "Rôle enregistré.")
        elif action == "desactiver":
            if _is_last_super_admin(profile):
                messages.error(request, "Il doit rester au moins un super admin.")
                return redirect(here)
            profile.user.is_active = False
            profile.user.save(update_fields=["is_active"])
            log(request, f"a désactivé le compte de {profile.display_name}", url=here, icon="lock")
            messages.success(request, "Compte désactivé.")
        elif action == "reactiver":
            profile.user.is_active = True
            profile.user.save(update_fields=["is_active"])
            security.reset_failures(profile)
            log(request, f"a réactivé le compte de {profile.display_name}", url=here, icon="lock")
            messages.success(request, "Compte réactivé.")
        elif action == "reset-2fa":
            profile.totp_secret = ""
            profile.totp_confirmed = False
            profile.totp_last_step = 0
            profile.backup_codes = []
            profile.save()
            log(request, f"a réinitialisé la double authentification de {profile.display_name}",
                url=here, icon="shield")
            messages.success(request, "Double authentification réinitialisée.")
        elif action == "lien":
            log(request, f"a généré un lien de mot de passe pour {profile.display_name}", url=here, icon="lock")
            remember_link(request, profile.user, f"{request.scheme}://{request.get_host()}",
                          activation_path(profile.user))
            return redirect("bo-lien")
        return redirect(here)
    return page(
        request,
        "backoffice/member.html",
        "equipe",
        {
            "profile": profile,
            "own": own,
            "form": StaffRoleForm(instance=profile),
            "entries": AuditEntry.objects.filter(actor=profile.user)[:10],
        },
    )


def _audit_queryset(request):
    queryset = AuditEntry.objects.all()
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(Q(action__icontains=query) | Q(reference__icontains=query))
    actor = request.GET.get("membre", "")
    if actor.isdigit():
        queryset = queryset.filter(actor_id=actor)
    return queryset


@staff_required("audit")
def audit(request):
    return page(
        request,
        "backoffice/audit.html",
        "journal",
        {
            "results": paginate(request, _audit_queryset(request), 25),
            "members": StaffProfile.objects.select_related("user"),
        },
    )


@staff_required("audit")
def audit_export(request):
    rows = [
        [e.created_at.strftime("%d/%m/%Y %H:%M:%S"), e.actor_name, e.action, e.reference, e.ip]
        for e in _audit_queryset(request)[:5000]
    ]
    log(request, "a exporté le journal d’audit", icon="download")
    return csv_response("journal.csv", ["Date", "Membre", "Action", "Référence", "Adresse IP"], rows)


REFERENTIALS = {"localite": Localite, "type": TypePropriete, "equipement": CaracteristiqueMaison}


@staff_required()
def settings_page(request):
    config = configuration.objects.filter(publish=True).first() or configuration.objects.first()
    # Sans configuration publiée, on propose les valeurs réellement affichées sur le site
    shown = None if config else {
        "louhsira_phone": DEFAULT_PHONE,
        "louhsira_email": DEFAULT_EMAIL,
        "louhsira_address": DEFAULT_ADDRESS,
    }
    contact = ContactDetailsForm(instance=config, initial=shown)
    locality = LocalityForm()
    password = PasswordChangeForm(request.user)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "mot-de-passe":
            password = PasswordChangeForm(request.user, request.POST)
            if password.is_valid():
                user = password.save()
                update_session_auth_hash(request, user)
                request.session[SESSION_2FA] = user.pk
                log(request, "a changé son mot de passe", icon="lock")
                messages.success(request, "Mot de passe modifié.")
                return redirect("bo-parametres")
        elif action == "codes":
            profile = request.staff
            codes = security.new_backup_codes(profile)
            log(request, "a généré de nouveaux codes de secours", icon="lock")
            return render(request, "backoffice/backup_codes.html", {"codes": codes})
        elif not request.perms["settings"]:
            messages.error(request, "Seul un super admin modifie les paramètres du site.")
            return redirect("bo-parametres")
        elif action == "contact":
            instance = config or configuration(name="LouhSira", newsletter_text="")
            contact = ContactDetailsForm(request.POST, instance=instance)
            if contact.is_valid():
                saved = contact.save(commit=False)
                saved.publish = True
                saved.save()
                log(request, "a modifié les coordonnées affichées sur le site", icon="settings")
                messages.success(request, "Coordonnées enregistrées.")
                return redirect("bo-parametres")
        elif action == "localite":
            locality = LocalityForm(request.POST)
            if locality.is_valid():
                saved = locality.save(commit=False)
                saved.publish = True
                saved.save()
                log(request, f"a ajouté le quartier {saved.name}", icon="map_pin")
                messages.success(request, "Quartier ajouté.")
                return redirect("bo-parametres")
        elif action in ("type", "equipement"):
            name = request.POST.get("libele", "").strip()[:200]
            model = REFERENTIALS[action]
            if not name:
                messages.error(request, "Saisissez un nom.")
            elif model.objects.filter(libele__iexact=name).exists():
                messages.error(request, "Cette entrée existe déjà.")
            else:
                model.objects.create(libele=name, publish=True)
                log(request, f"a ajouté « {name} » au référentiel", icon="settings")
                messages.success(request, "Ajouté.")
            return redirect("bo-parametres")
        elif action == "basculer":
            model = REFERENTIALS.get(request.POST.get("kind"))
            pk = request.POST.get("pk", "")
            if model and pk.isdigit():
                item = get_object_or_404(model, pk=pk)
                item.publish = not item.publish
                item.save(update_fields=["publish", "update_at"])
                log(request, f"a {'publié' if item.publish else 'masqué'} « {item} »", icon="settings")
            return redirect("bo-parametres")

    return page(
        request,
        "backoffice/settings.html",
        "parametres",
        {
            "contact": contact,
            "locality": locality,
            "password": password,
            "localities": Localite.objects.order_by("name"),
            "types": TypePropriete.objects.order_by("libele"),
            "equipments": CaracteristiqueMaison.objects.order_by("libele"),
        },
    )


@staff_required()
def search(request):
    query = request.GET.get("q", "").strip()
    listings, agencies = [], []
    if query:
        from gestion.models import Agency
        from propriete.models import Proprietes

        listings = Proprietes.objects.filter(
            Q(titre_annonce__icontains=query) | Q(reference__icontains=query)
        ).select_related("agency", "localite")[:20]
        agencies = Agency.objects.filter(Q(name__icontains=query) | Q(rccm__icontains=query))[:10]
    return page(
        request,
        "backoffice/search.html",
        "",
        {"query": query, "listings": listings, "agencies": agencies},
    )
