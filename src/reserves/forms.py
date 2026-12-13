from datetime import timedelta

from django import forms
from django.utils import formats, timezone

from core.forms import StyledFormMixin, clean_phone
from propriete.models import Localite, TypePropriete

from .models import Alert, ContactUs, Reservation

SLOTS = (("Matin", "Matin"), ("Après-midi", "Après-midi"), ("Soir", "Soir"))


def visit_dates(today=None):
    """Demain, puis les deux prochains jours ouvrés proposés pour une visite."""
    today = today or timezone.localdate()
    choices = [("Demain", "Demain")]
    day = today + timedelta(days=2)
    while len(choices) < 3:
        if day.weekday() != 6:
            label = formats.date_format(day, "D j M").capitalize()
            choices.append((formats.date_format(day, "l j F"), label))
        day += timedelta(days=1)
    choices.append(("Autre date", "Autre date"))
    return choices


class VisitForm(StyledFormMixin, forms.ModelForm):
    visit_date = forms.ChoiceField(widget=forms.RadioSelect, label="Jour")
    visit_slot = forms.ChoiceField(
        choices=SLOTS, widget=forms.RadioSelect, label="Moment", initial="Matin"
    )

    class Meta:
        model = Reservation
        fields = ["name_of_reserver", "phone", "visit_date", "visit_slot"]
        labels = {"name_of_reserver": "Nom complet", "phone": "Téléphone WhatsApp"}
        widgets = {
            "name_of_reserver": forms.TextInput(
                attrs={"autocomplete": "name", "placeholder": "Votre nom"}
            ),
            "phone": forms.TextInput(
                attrs={"type": "tel", "autocomplete": "tel", "placeholder": "+226"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name_of_reserver"].required = True
        self.fields["phone"].required = True
        choices = visit_dates()
        self.fields["visit_date"].choices = choices
        self.fields["visit_date"].initial = choices[1][0]

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])


class AlertForm(StyledFormMixin, forms.ModelForm):
    localite = forms.ModelChoiceField(
        Localite.objects.none(), required=False, label="Quartier", empty_label="Tous"
    )
    type_propriete = forms.ModelChoiceField(
        TypePropriete.objects.none(), required=False, label="Type de bien", empty_label="Tous"
    )
    budget_max = forms.TypedChoiceField(
        label="Budget maximum",
        required=False,
        coerce=int,
        empty_value=None,
        choices=[
            ("", "Indifférent"),
            ("50000", "50 000 FCFA"),
            ("150000", "150 000 FCFA"),
            ("300000", "300 000 FCFA"),
            ("500000", "500 000 FCFA"),
            ("1000000", "1 000 000 FCFA"),
        ],
    )
    chambres_min = forms.TypedChoiceField(
        label="Chambres",
        required=False,
        coerce=int,
        empty_value=None,
        choices=[("", "Indifférent"), ("1", "1 et plus"), ("2", "2 et plus"), ("3", "3 et plus")],
    )

    class Meta:
        model = Alert
        fields = ["localite", "type_propriete", "budget_max", "chambres_min", "phone"]
        labels = {"phone": "Votre numéro WhatsApp"}
        widgets = {
            "phone": forms.TextInput(
                attrs={"type": "tel", "autocomplete": "tel", "placeholder": "+226 70 12 34 56"}
            )
        }

    def __init__(self, *args, **kwargs):
        from app.search import localities, property_types

        super().__init__(*args, **kwargs)
        self.fields["localite"].queryset = localities()
        self.fields["type_propriete"].queryset = property_types()

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])


class ContactForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = ContactUs
        fields = ["name", "email", "subject", "message"]
        labels = {
            "name": "Nom complet",
            "email": "Adresse e-mail",
            "subject": "Sujet",
            "message": "Message",
        }
        widgets = {
            "name": forms.TextInput(attrs={"autocomplete": "name"}),
            "email": forms.EmailInput(attrs={"autocomplete": "email"}),
            "message": forms.Textarea(attrs={"rows": 4, "maxlength": 200}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.required = True
