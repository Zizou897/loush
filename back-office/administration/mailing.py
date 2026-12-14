"""E-mails envoyés aux membres de l'équipe."""

import logging

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string

logger = logging.getLogger("administration.mailing")


def send_staff_access(user, url, role_label, inviter):
    """Envoie le lien d'accès au back-office. Renvoie True si le serveur mail l'a accepté."""
    context = {
        "name": user.get_full_name() or user.get_username(),
        "identifier": user.get_username(),
        "url": url,
        "role": role_label,
        "inviter": inviter,
    }
    message = EmailMultiAlternatives(
        subject="Votre accès à l’administration LouhSira",
        body=render_to_string("backoffice/emails/access.txt", context),
        from_email=settings.DEFAULT_FROM_EMAIL,
        to=[user.email or user.get_username()],
    )
    message.attach_alternative(render_to_string("backoffice/emails/access.html", context), "text/html")
    try:
        return message.send() == 1
    except Exception:  # serveur mail absent ou refus : le lien reste transmissible par WhatsApp
        logger.exception("Envoi du lien d’accès impossible à %s", user.get_username())
        return False
