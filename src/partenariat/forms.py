from django import forms

from core.forms import StyledFormMixin, clean_phone
from propriete.models import CaracteristiqueMaison

from .models import AgencyRealEstate, Newsletters, Owner, Searcher

CITIES = [(c, c) for c in ("Ouagadougou", "Bobo-Dioulasso", "Koudougou", "Autre ville")]
FUNCTIONS = [(f, f) for f in ("Directeur ou directrice", "Agent immobilier", "Autre")]
PORTFOLIOS = [(p, p) for p in ("Moins de 20", "20 à 100", "Plus de 100")]
ROOMS = [("", "Indifférent")] + [(str(n), str(n)) for n in range(1, 6)]


class PartnerForm(StyledFormMixin, forms.ModelForm):
    city = forms.ChoiceField(choices=CITIES, label="Ville")
    function = forms.ChoiceField(choices=FUNCTIONS, label="Fonction")
    portfolio = forms.ChoiceField(
        choices=PORTFOLIOS,
        widget=forms.RadioSelect,
        label="Combien de biens gérez-vous ?",
        initial="20 à 100",
    )
    consent = forms.BooleanField(
        label="J’accepte d’être rappelé par un conseiller LouhSira", initial=True
    )

    class Meta:
        model = AgencyRealEstate
        fields = [
            "name_agency",
            "city",
            "name_representative",
            "function",
            "phone",
            "email",
            "portfolio",
        ]
        labels = {
            "name_agency": "Nom de l’agence",
            "name_representative": "Votre nom",
            "phone": "Téléphone WhatsApp",
            "email": "E-mail (facultatif)",
        }
        widgets = {
            "name_agency": forms.TextInput(attrs={"autocomplete": "organization"}),
            "name_representative": forms.TextInput(
                attrs={"autocomplete": "name", "placeholder": "Prénom et nom"}
            ),
            "phone": forms.TextInput(
                attrs={"type": "tel", "autocomplete": "tel", "placeholder": "+226"}
            ),
            "email": forms.EmailInput(
                attrs={"autocomplete": "email", "placeholder": "vous@agence.bf"}
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in ("name_agency", "name_representative", "phone"):
            self.fields[name].required = True

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])


class OwnerForm(StyledFormMixin, forms.ModelForm):
    name = forms.CharField(label="Nom et prénom", max_length=150)
    type_propriete = forms.ChoiceField(label="Type de bien")
    status = forms.ChoiceField(
        label="Vous souhaitez", choices=[("louer", "Faire louer"), ("vendre", "Faire vendre")]
    )
    budjet = forms.CharField(label="Prix souhaité (FCFA)", max_length=40, required=False)
    address_propriete = forms.CharField(label="Quartier du bien", max_length=200)
    surface_habitable = forms.CharField(label="Surface (m²)", max_length=20, required=False)
    nbr_chambre = forms.ChoiceField(label="Chambres", choices=ROOMS, required=False)
    nbr_salle_bain = forms.ChoiceField(label="Douches", choices=ROOMS, required=False)
    equipements = forms.ModelMultipleChoiceField(
        CaracteristiqueMaison.objects.all(),
        label="Équipements",
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    description = forms.CharField(
        label="Description du bien", widget=forms.Textarea(attrs={"rows": 4}), max_length=2000
    )
    consent = forms.BooleanField(
        label="J’accepte d’être contacté et que mes informations soient traitées par LouhSira"
    )

    class Meta:
        model = Owner
        fields = [
            "name",
            "phone",
            "email",
            "type_propriete",
            "status",
            "budjet",
            "address_propriete",
            "surface_habitable",
            "nbr_chambre",
            "nbr_salle_bain",
            "description",
        ]
        labels = {"phone": "Téléphone WhatsApp", "email": "Adresse e-mail"}

    def __init__(self, *args, **kwargs):
        from app.search import property_types

        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True
        names = [t.libele for t in property_types()] or ["Villa", "Appartement", "Terrain"]
        self.fields["type_propriete"].choices = [(n, n) for n in dict.fromkeys(names)]

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])

    def save(self, commit=True):
        owner = super().save(commit=False)
        chosen = ", ".join(str(c) for c in self.cleaned_data["equipements"])
        owner.caracteris_special = chosen[:200]
        if commit:
            owner.save()
        return owner


class SearcherForm(StyledFormMixin, forms.ModelForm):
    name = forms.CharField(label="Nom et prénom", max_length=150)
    type_propriete_rechercher = forms.ChoiceField(label="Type de bien")
    achat_or_location = forms.ChoiceField(
        label="Vous souhaitez", choices=[("Location", "Louer"), ("Achat", "Acheter")]
    )
    localisation_souhaite = forms.CharField(label="Quartiers souhaités", max_length=150)
    nbr_chambre = forms.ChoiceField(label="Chambres", choices=ROOMS, required=False)
    surface_habitable = forms.CharField(label="Surface (m²)", max_length=20, required=False)
    comments_souhaite = forms.CharField(
        label="Précisions (budget, date d’emménagement…)",
        max_length=150,
        required=False,
        widget=forms.Textarea(attrs={"rows": 3, "maxlength": 150}),
    )

    class Meta:
        model = Searcher
        fields = [
            "name",
            "phone",
            "email",
            "type_propriete_rechercher",
            "achat_or_location",
            "localisation_souhaite",
            "nbr_chambre",
            "surface_habitable",
            "comments_souhaite",
        ]
        labels = {"phone": "Téléphone WhatsApp", "email": "Adresse e-mail"}

    def __init__(self, *args, **kwargs):
        from app.search import property_types

        super().__init__(*args, **kwargs)
        self.fields["phone"].required = True
        names = [t.libele for t in property_types()] or ["Villa", "Appartement", "Terrain"]
        self.fields["type_propriete_rechercher"].choices = [
            (n, n) for n in dict.fromkeys(names)
        ]

    def clean_phone(self):
        return clean_phone(self.cleaned_data["phone"])


class NewsletterForm(forms.ModelForm):
    class Meta:
        model = Newsletters
        fields = ["email"]
