from core.utils import whatsapp_digits

from .models import Social, configuration

DEFAULT_PHONE = "+226 96 70 12 56"
DEFAULT_EMAIL = "contact@louhsira.com"
DEFAULT_ADDRESS = "Ouagadougou, Burkina Faso"


def site(request):
    """Coordonnées LouhSira affichées sur toutes les pages."""
    config = configuration.objects.filter(publish=True).first()
    phone = (config and config.louhsira_phone) or DEFAULT_PHONE
    return {
        "site": {
            "phone": phone,
            "phone_digits": whatsapp_digits(phone),
            "email": (config and config.louhsira_email) or DEFAULT_EMAIL,
            "address": (config and config.louhsira_address) or DEFAULT_ADDRESS,
            "socials": Social.objects.filter(publish=True),
        }
    }
