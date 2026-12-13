from django import forms

from core.utils import whatsapp_digits


def clean_phone(value):
    """Numéro burkinabè (8 chiffres) ou international."""
    value = (value or "").strip()
    allowed = set("0123456789 +().-")
    digits = whatsapp_digits(value)
    if not value or set(value) - allowed or not 11 <= len(digits) <= 15:
        raise forms.ValidationError(
            "Entrez un numéro valide, par exemple +226 70 12 34 56."
        )
    return value


class StyledFormMixin:
    """Messages d'obligation en français clair et attributs d'accessibilité."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.error_messages["required"] = "Ce champ est obligatoire."

    def full_clean(self):
        super().full_clean()
        for name in self.errors:
            if name in self.fields:
                self.fields[name].widget.attrs["aria-invalid"] = "true"
