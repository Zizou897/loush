"""Outils communs aux vues : accès, journal, indicateurs, exports."""

import csv
from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import render
from django.urls import reverse
from django.conf import settings

from gestion.models import Commission
from partenariat.models import AgencyRealEstate
from propriete.models import Proprietes

from .firewall import email_allowed
from .models import AuditEntry, StaffProfile
from .permissions import permissions_for

SESSION_2FA = "bo_2fa"
OPEN_STAGES = ("recue", "documents", "formation")


def current_profile(request):
    """Profil d'un membre connecté ET passé par la double authentification."""
    user = request.user
    if not user.is_authenticated or request.session.get(SESSION_2FA) != user.pk:
        return None
    # Liste blanche : un compte retiré de la liste perd l'accès immédiatement
    if not email_allowed(user.get_username()):
        return None
    return StaffProfile.objects.select_related("user").filter(user=user).first()


def is_owner(profile):
    """Le propriétaire (BACKOFFICE_OWNER_EMAIL) est le seul à gérer l'équipe.
    Sans propriétaire déclaré, ce droit revient aux super admins."""
    owner = settings.BACKOFFICE_OWNER_EMAIL
    if owner:
        return profile.user.get_username().lower() == owner
    return profile.role == "super_admin"


def staff_required(permission=None):
    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            profile = current_profile(request)
            if profile is None:
                return redirect_to_login(request.get_full_path(), reverse("bo-connexion"))
            request.staff = profile
            request.perms = permissions_for(profile.role)
            request.perms["team"] = is_owner(profile)
            if permission and not request.perms[permission]:
                return page(request, "backoffice/forbidden.html", "", status=403)
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def pending_listings():
    return Proprietes.objects.filter(publish=False, moderation="validation")


def page(request, template, active, context=None, status=200):
    """Rendu d'une page avec la barre latérale et ses compteurs."""
    base = {
        "staff": request.staff,
        "can": request.perms,
        "active": active,
        "nav_pending": pending_listings().count(),
        "nav_applications": AgencyRealEstate.objects.filter(stage__in=OPEN_STAGES).count(),
        "nav_late": Commission.objects.filter(status="facturee").count(),
        "environment": "Production" if settings.PRODUCTION else "Démonstration",
        "site_url": settings.SITE_URL,
    }
    base.update(context or {})
    return render(request, template, base, status=status)


def client_ip(request):
    from .firewall import client_ip as real_ip

    return real_ip(request)


def log(request, action, reference="", url="", icon="check", actor=None):
    user = actor or request.user
    AuditEntry.objects.create(
        actor=user,
        actor_name=user.get_full_name() or user.get_username(),
        action=action[:300],
        reference=reference[:60],
        url=url[:200],
        icon=icon,
        ip=client_ip(request),
    )


def paginate(request, queryset, size=12):
    return Paginator(queryset, size).get_page(request.GET.get("page"))


def csv_response(filename, header, rows):
    """Export lisible par Excel, protégé contre l'injection de formules."""

    def safe(value):
        text = "" if value is None else str(value)
        return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text

    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response.write("﻿")
    writer = csv.writer(response, delimiter=";")
    writer.writerow(header)
    for row in rows:
        writer.writerow([safe(v) for v in row])
    return response
