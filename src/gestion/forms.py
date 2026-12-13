from django import forms
from django.contrib.auth import password_validation
from django.contrib.auth.forms import SetPasswordForm
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db.models import Q
from django.utils import timezone
from django.utils.html import linebreaks, strip_tags

from core.forms import StyledFormMixin, clean_phone
from propriete.models import (
    ETAT_CHOICES,
    CaracteristiqueMaison,
    Localite,
    Photo,
    Proprietaire,
    Proprietes,
)
from propriete.moderation import MIN_PHOTOS, submit_listing

from .models import METHOD_CHOICES, AgencyMember, Lease

MAX_PHOTOS = 20
MAX_BYTES = 10 * 1024 * 1024
PHOTO_EXTENSIONS = ["jpg", "jpeg", "png", "webp"]
# Un changement sur ces champs impose une nouvelle validation par LouhSira.
VERIFIED_FIELDS = {
    "titre_annonce",
    "type_propriete",
    "localite",
    "zone",
    "prix_propriete",
    "status",
    "nbre_chambre",
    "nbre_salle_bain",
    "surface_parcelle",
    "surface_habitable",
}


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleImageField(forms.ImageField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault(
            "widget", MultipleFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"})
        )
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        files = data if isinstance(data, (list, tuple)) else [data]
        cleaned = []
        check_extension = FileExtensionValidator(PHOTO_EXTENSIONS)
        for item in files:
            if not item:
                continue
            if item.size > MAX_BYTES:
                raise forms.ValidationError(f"{item.name} dépasse 10 Mo.")
            image = super().clean(item, initial)
            check_extension(image)
            cleaned.append(image)
        return cleaned


class ListingForm(StyledFormMixin, forms.ModelForm):
    status = forms.ChoiceField(
        label="Transaction",
        choices=[("à louer", "Location"), ("à vendre", "Vente")],
        widget=forms.RadioSelect,
        initial="à louer",
    )
    etat = forms.ChoiceField(
        label="État du bien", choices=ETAT_CHOICES, widget=forms.RadioSelect, required=False
    )
    description_text = forms.CharField(
        label="Description",
        required=False,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 5}),
    )
    new_owner = forms.CharField(
        label="Ou nouveau propriétaire (nom)", required=False, max_length=220
    )
    photos = MultipleImageField(label="Ajouter des photos", required=False)

    class Meta:
        model = Proprietes
        fields = [
            "status",
            "etat",
            "type_propriete",
            "titre_annonce",
            "nbre_chambre",
            "nbre_salle_bain",
            "surface_parcelle",
            "surface_habitable",
            "localite",
            "zone",
            "repere",
            "latitude",
            "longitude",
            "prix_propriete",
            "caution_mois",
            "avance_mois",
            "commission_mois",
            "proprietaire",
            "agent",
            "caracteristique_speciale",
            "video_url",
            "mandat",
            "mandat_debut",
            "mandat_fin",
            "doc_propriete",
            "doc_identite",
        ]
        labels = {
            "type_propriete": "Type de bien",
            "titre_annonce": "Titre de l’annonce",
            "localite": "Quartier",
            "prix_propriete": "Loyer mensuel ou prix (FCFA)",
            "proprietaire": "Propriétaire",
            "agent": "Agent responsable",
            "caracteristique_speciale": "Équipements",
            "latitude": "Latitude",
            "longitude": "Longitude",
        }
        widgets = {
            "type_propriete": forms.RadioSelect,
            "caracteristique_speciale": forms.CheckboxSelectMultiple,
            "mandat": forms.FileInput(attrs={"accept": "application/pdf"}),
            "doc_propriete": forms.FileInput(attrs={"accept": "application/pdf"}),
            "doc_identite": forms.FileInput(attrs={"accept": "application/pdf"}),
            "mandat_debut": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "mandat_fin": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "latitude": forms.NumberInput(attrs={"step": "any"}),
            "longitude": forms.NumberInput(attrs={"step": "any"}),
        }

    def __init__(self, *args, agency, submit=False, **kwargs):
        from app.search import localities, property_types

        super().__init__(*args, **kwargs)
        self.agency = agency
        self.submit = submit
        if not self.instance.pk:
            # L'instance vide a un statut "" qui masquerait la valeur par défaut.
            self.initial["status"] = "à louer"
        self.fields["type_propriete"].queryset = property_types()
        self.fields["type_propriete"].empty_label = None
        self.fields["localite"].queryset = Localite.objects.filter(
            Q(pk__in=localities().values("pk")) | Q(pk=self.instance.localite_id)
        ).order_by("name")
        self.fields["proprietaire"].queryset = Proprietaire.objects.filter(
            agency=agency
        ).order_by("nom")
        self.fields["agent"].queryset = AgencyMember.objects.filter(agency=agency)
        self.fields["caracteristique_speciale"].queryset = (
            CaracteristiqueMaison.objects.order_by("libele")
        )
        self.fields["caracteristique_speciale"].required = False
        self.fields["titre_annonce"].required = True
        for name in ("nbre_chambre", "nbre_salle_bain"):
            self.fields[name].required = False
        self.initial.setdefault("description_text", "")
        if self.instance.pk and self.instance.description:
            self.initial["description_text"] = strip_tags(
                self.instance.description.replace("</p>", "</p>\n")
            ).strip()
        self.existing_photos = list(self.instance.photos) if self.instance.pk else []

    def clean_nbre_chambre(self):
        return self.cleaned_data.get("nbre_chambre") or 0

    def clean_nbre_salle_bain(self):
        return self.cleaned_data.get("nbre_salle_bain") or 0

    def _clean_pdf(self, name):
        upload = self.cleaned_data.get(name)
        if upload and name in self.changed_data:
            if upload.size > MAX_BYTES:
                raise forms.ValidationError("Le fichier dépasse 10 Mo.")
            head = upload.read(5)
            upload.seek(0)
            if not upload.name.lower().endswith(".pdf") or head != b"%PDF-":
                raise forms.ValidationError("Le document doit être un fichier PDF.")
        return upload

    def clean_mandat(self):
        return self._clean_pdf("mandat")

    def clean_doc_propriete(self):
        return self._clean_pdf("doc_propriete")

    def clean_doc_identite(self):
        return self._clean_pdf("doc_identite")

    def removed_ids(self):
        wanted = set(self.data.getlist("remove_photo"))
        return [p.pk for p in self.existing_photos if str(p.pk) in wanted]

    def clean(self):
        data = super().clean()
        start, end = data.get("mandat_debut"), data.get("mandat_fin")
        if start and end and end < start:
            self.add_error("mandat_fin", "La fin doit suivre le début du mandat.")

        new_photos = data.get("photos") or []
        total = len(self.existing_photos) - len(self.removed_ids()) + len(new_photos)
        if total > MAX_PHOTOS:
            self.add_error("photos", f"{MAX_PHOTOS} photos au maximum.")
        if self.submit:
            if not data.get("prix_propriete"):
                self.add_error("prix_propriete", "Indiquez le prix avant d’envoyer.")
            if total < MIN_PHOTOS:
                self.add_error(
                    "photos",
                    f"Il faut au moins {MIN_PHOTOS} photos pour envoyer ({total} pour l’instant).",
                )
            if not data.get("mandat"):
                self.add_error("mandat", "Joignez le mandat signé avant d’envoyer.")
            if not data.get("doc_propriete"):
                self.add_error("doc_propriete", "Joignez la pièce de propriété avant d’envoyer.")
        return data

    def save(self, commit=True):
        was_online = bool(self.instance.pk and self.instance.publish)
        listing = super().save(commit=False)
        listing.agency = self.agency
        if "description_text" in self.changed_data:
            text = self.cleaned_data["description_text"].strip()
            listing.description = linebreaks(text, autoescape=True) if text else ""

        owner_name = self.cleaned_data.get("new_owner", "").strip()
        if owner_name:
            listing.proprietaire = Proprietaire.objects.create(
                nom=owner_name, agency=self.agency
            )

        photos_changed = bool(self.cleaned_data.get("photos") or self.removed_ids())
        # Rien ne reste en ligne sans validation : un changement de fond renvoie
        # l'annonce dans la file de LouhSira.
        self.sent_back = was_online and (
            photos_changed or bool(VERIFIED_FIELDS & set(self.changed_data))
        )
        listing.save()
        self.save_m2m()

        removed = self.removed_ids()
        if removed:
            listing.pictures.remove(*removed)
        for upload in self.cleaned_data.get("photos") or []:
            photo = Photo.objects.create(
                title=listing.titre_annonce, picture=upload, publish=True
            )
            listing.pictures.add(photo)

        if self.sent_back or (self.submit and not listing.publish):
            submit_listing(listing)
        return listing


class LeaseForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Lease
        fields = ["bien", "tenant_name", "tenant_phone", "monthly_rent", "due_day", "start_date"]
        labels = {
            "tenant_name": "Nom du locataire",
            "monthly_rent": "Loyer mensuel (FCFA)",
            "due_day": "Jour d’échéance (1 à 28)",
            "start_date": "Début du bail",
        }
        widgets = {"start_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, agency, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bien"].queryset = (
            Proprietes.objects.filter(agency=agency, status="à louer")
            .exclude(disponibilite__in=["loue", "vendu"])
            .order_by("titre_annonce")
        )
        self.fields["start_date"].initial = timezone.localdate()

    def clean_due_day(self):
        day = self.cleaned_data["due_day"]
        if not 1 <= day <= 28:
            raise forms.ValidationError("Choisissez un jour entre 1 et 28.")
        return day

    def clean_monthly_rent(self):
        rent = self.cleaned_data["monthly_rent"]
        if rent < 1:
            raise forms.ValidationError("Le loyer doit être supérieur à zéro.")
        return rent

    def clean_tenant_phone(self):
        phone = self.cleaned_data.get("tenant_phone")
        return clean_phone(phone) if phone else ""


class PaymentForm(StyledFormMixin, forms.Form):
    lease = forms.ModelChoiceField(Lease.objects.none(), label="Locataire et bien")
    month = forms.DateField(
        label="Mois concerné",
        input_formats=["%Y-%m"],
        widget=forms.DateInput(attrs={"type": "month"}, format="%Y-%m"),
    )
    amount = forms.IntegerField(label="Montant reçu (FCFA)", min_value=1)
    method = forms.ChoiceField(label="Moyen de paiement", choices=METHOD_CHOICES)
    paid_on = forms.DateField(
        label="Reçu le", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )

    def __init__(self, *args, agency, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lease"].queryset = Lease.objects.filter(
            bien__agency=agency
        ).select_related("bien")
        self.fields["paid_on"].initial = timezone.localdate()

    def clean_paid_on(self):
        day = self.cleaned_data["paid_on"]
        if day > timezone.localdate():
            raise forms.ValidationError("La date de réception ne peut pas être future.")
        return day

    def clean(self):
        data = super().clean()
        lease, month, amount = data.get("lease"), data.get("month"), data.get("amount")
        if not (lease and month and amount):
            return data
        if month < lease.start_date.replace(day=1) or (
            lease.end_date and month > lease.end_date
        ):
            self.add_error("month", "Ce bail n’était pas actif ce mois-là.")
            return data
        payment = lease.payments.filter(period=month).first()
        remaining = payment.remaining if payment else lease.monthly_rent
        if remaining == 0:
            self.add_error("month", "Le loyer de ce mois est déjà soldé.")
        elif amount > remaining:
            self.add_error("amount", f"Il ne reste que {remaining} FCFA à payer pour ce mois.")
        return data


class OwnerContactForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Proprietaire
        fields = ["nom", "phone", "email"]
        labels = {"nom": "Nom complet", "phone": "Téléphone", "email": "E-mail (facultatif)"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["nom"].required = True

    def clean_phone(self):
        phone = self.cleaned_data.get("phone")
        return clean_phone(phone) if phone else ""


class ActivationForm(SetPasswordForm):
    """Choix du mot de passe à l'activation du compte.

    Les règles de qualité (trop courant, trop court…) s'affichent sous le premier
    champ, celui que la personne doit changer ; seule une différence entre les deux
    saisies reste attachée à la confirmation.
    """

    def clean_new_password2(self):
        password1 = self.cleaned_data.get("new_password1")
        password2 = self.cleaned_data.get("new_password2")
        if password1 and password2 and password1 != password2:
            raise ValidationError(
                self.error_messages["password_mismatch"], code="password_mismatch"
            )
        try:
            password_validation.validate_password(password2, self.user)
        except ValidationError as error:
            self.add_error("new_password1", error)
        return password2
