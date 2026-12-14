"""Pare-feu du back-office : liste blanche des comptes et bannissement des adresses IP.

- Une tentative de connexion avec une adresse e-mail hors de BACKOFFICE_ONLY_EMAILS
  bannit l'IP pendant BAN_UNKNOWN_ACCOUNT_DAYS jours.
- BAN_MAX_FAILURES échecs (mot de passe ou code à 6 chiffres) depuis une même IP en
  BAN_FAILURES_WINDOW_MINUTES minutes la bannissent pendant BAN_FAILURES_HOURS heures.
- Une IP bannie reçoit une erreur 403 sur toutes les pages du back-office.
Lever un bannissement : python manage.py bannissements --lever <ip>
"""

import ipaddress
import logging
from datetime import timedelta

from django.conf import settings
from django.db.models import F
from django.utils import timezone

from .models import IpBlock, StaffProfile

logger = logging.getLogger("administration.firewall")


def client_ip(request):
    ip = request.META.get("HTTP_X_REAL_IP", "") if settings.TRUST_X_REAL_IP else ""
    ip = ip.strip() or request.META.get("REMOTE_ADDR", "")
    try:
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def email_allowed(email):
    """Mode strict : comptes de BACKOFFICE_ONLY_EMAILS et membres créés par le propriétaire."""
    allowed = settings.BACKOFFICE_ONLY_EMAILS
    email = (email or "").strip().lower()
    if not allowed or email in allowed:
        return True
    return bool(email) and StaffProfile.objects.filter(user__username__iexact=email).exists()


def is_banned(ip):
    if not ip:
        return False
    return IpBlock.objects.filter(ip=ip, banned_until__gt=timezone.now()).exists()


def note_blocked_hit(ip):
    IpBlock.objects.filter(ip=ip).update(hits=F("hits") + 1)


def ban(ip, reason, duration, email=""):
    if not ip:
        return
    block, _ = IpBlock.objects.get_or_create(ip=ip)
    block.banned_until = timezone.now() + duration
    block.reason = reason[:120]
    block.last_email = (email or "")[:254]
    block.failures = 0
    block.window_start = None
    block.save()
    logger.warning("IP %s bannie jusqu'au %s : %s (%s)", ip, block.banned_until, reason, email)


def ban_unknown_account(ip, email):
    ban(ip, "connexion avec un compte non autorisé",
        timedelta(days=settings.BAN_UNKNOWN_ACCOUNT_DAYS), email)


def register_failure(ip, email=""):
    """Compte un échec ; renvoie True si l'IP vient d'être bannie."""
    if not ip:
        return False
    now = timezone.now()
    window = timedelta(minutes=settings.BAN_FAILURES_WINDOW_MINUTES)
    block, _ = IpBlock.objects.get_or_create(ip=ip)
    if not block.window_start or now - block.window_start > window:
        block.window_start = now
        block.failures = 0
    block.failures += 1
    block.last_email = (email or "")[:254]
    if block.failures >= settings.BAN_MAX_FAILURES:
        ban(ip, f"{block.failures} échecs de connexion",
            timedelta(hours=settings.BAN_FAILURES_HOURS), email)
        return True
    block.save()
    return False


def clear_failures(ip):
    if ip:
        IpBlock.objects.filter(ip=ip, banned_until__isnull=True).delete()
        IpBlock.objects.filter(ip=ip).update(failures=0, window_start=None)
