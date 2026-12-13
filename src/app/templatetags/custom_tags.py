from django import template
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from app.icons import ICONS
from core.utils import initials, whatsapp_digits

register = template.Library()

NBSP = " "


@register.simple_tag
def icon(name, size=18, cls="", label=""):
    """Icône au trait : {% icon "heart" 18 %}."""
    path = ICONS.get(name, ICONS["circle"])
    a11y = (
        format_html('role="img" aria-label="{}"', label)
        if label
        else mark_safe('aria-hidden="true"')
    )
    return format_html(
        '<svg class="i {}" viewBox="0 0 24 24" width="{}" height="{}" {}><path d="{}"></path></svg>',
        cls,
        size,
        size,
        a11y,
        path,
    )


@register.filter
def fcfa(value):
    """450000 -> « 450 000 » (espaces insécables)."""
    try:
        return f"{int(value):,}".replace(",", NBSP)
    except (ValueError, TypeError):
        return "—"


@register.filter
def initiales(value):
    return initials(str(value or ""))


@register.filter
def wa(phone):
    return whatsapp_digits(phone)


@register.simple_tag(takes_context=True)
def qs(context, **changes):
    """Chaîne de requête courante avec des valeurs remplacées (vide = retirée)."""
    params = context["request"].GET.copy()
    for key, value in changes.items():
        if value in (None, ""):
            params.pop(key, None)
        else:
            params[key] = value
    return "?" + params.urlencode()
