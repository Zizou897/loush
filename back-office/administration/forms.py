from django import forms
from django.contrib.auth.models import User

from app.models import configuration
from core.forms import StyledFormMixin, clean_phone
from gestion.models import Agency, CommissionRate
from partenariat.models import AgencyRealEstate
from propriete.models import Localite

from .models import StaffProfile
from .permissions import ROLES


def staff_users():
    return User.objects.filter(staff_profile__isnull=False, is_active=True).order_by(
        "first_name", "username"
    )


class StaffChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, user):
        return user.get_full_name() or user.get_username()


class ApplicationForm(StyledFormMixin, forms.ModelForm):
    """Dossier d'une demande de partenariat, instruit par un conseiller."""

    advisor = StaffChoiceField(User.objects.none(), required=False, label="Conseiller")

    class Meta:
        model = AgencyRealEstate
        fields = [
            "name_agency",
            "city",
            "name_representative",
            "phone",
            "email",
            "rccm",
            "advisor",
            "training_at",
            "note",
        ]
        labels = {
            "name_agency": "Nom de l’agence",
            "name_representative": "Responsable",
            "phone": "Téléphone WhatsApp",
            "email": "E-mail (identifiant du compte)",
            "rccm": "RCCM vérifié",
            "training_at": "Formation planifiée le",
        }
        widgets = {
            "training_at": forms.DateTimeInput(
                attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"
            ),
            "note": forms.Textarea(attrs={"rows": 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["advisor"].queryset = staff_users()
        self.fields["name_agency"].required = True
        self.fields["phone"].required = True

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])


class AgencyForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Agency
        fields = [
            "name",
            "city",
            "district",
            "phone",
            "whatsapp",
            "email",
            "rccm",
            "rccm_verified",
            "response_time",
            "advisor_name",
            "advisor_phone",
        ]


class MemberInviteForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(label="Nom complet", max_length=150)
    identifier = forms.CharField(label="E-mail ou téléphone", max_length=150)
    role = forms.ChoiceField(
        label="Rôle",
        choices=[("agent", "Agent immobilier"), ("responsable", "Responsable d’agence")],
    )


class StaffInviteForm(StyledFormMixin, forms.Form):
    full_name = forms.CharField(label="Nom complet", max_length=150)
    email = forms.EmailField(label="Adresse e-mail")
    phone = forms.CharField(
        label="Numéro WhatsApp", max_length=30,
        help_text="Pour lui envoyer le lien d’accès sur WhatsApp.",
        widget=forms.TextInput(attrs={"inputmode": "tel", "autocomplete": "tel", "placeholder": "+226 70 12 34 56"}),
    )
    role = forms.ChoiceField(label="Rôle", choices=ROLES, initial="moderateur")

    def clean_phone(self):
        phone = self.cleaned_data["phone"].strip()
        digits = "".join(c for c in phone if c.isdigit())
        if not 8 <= len(digits) <= 15:
            raise forms.ValidationError("Saisissez un numéro WhatsApp valide (8 chiffres au Burkina).")
        return phone

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("Un compte utilise déjà cette adresse.")
        return email


class StaffRoleForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = StaffProfile
        fields = ["role"]


class RateForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = CommissionRate
        fields = ["location_pct", "vente_pct", "invoice_days"]

    def clean(self):
        data = super().clean()
        for name in ("location_pct", "vente_pct"):
            value = data.get(name)
            if value is not None and not 0 <= value <= 100:
                self.add_error(name, "Entre 0 et 100 %.")
        return data


class ContactDetailsForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = configuration
        fields = ["louhsira_phone", "louhsira_email", "louhsira_address"]
        labels = {
            "louhsira_phone": "Téléphone et WhatsApp",
            "louhsira_email": "E-mail de contact",
            "louhsira_address": "Adresse",
        }


class LocalityForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Localite
        fields = ["name", "laltitude", "longitude"]
        labels = {"name": "Quartier", "laltitude": "Latitude", "longitude": "Longitude"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["name"].required = True

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        if Localite.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError("Ce quartier existe déjà.")
        return name
