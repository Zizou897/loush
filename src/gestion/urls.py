from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path("connexion/", views.AgencyLoginView.as_view(), name="agence-connexion"),
    path(
        "deconnexion/",
        LogoutView.as_view(next_page="agence-connexion"),
        name="agence-deconnexion",
    ),
    path(
        "activer/<uidb64>/<token>/",
        views.ActivateView.as_view(),
        name="agence-activer",
    ),
    path("", views.dashboard, name="agence-tableau"),
    path("biens/", views.properties, name="agence-biens"),
    path("biens/envoyer/", views.properties_submit, name="agence-biens-envoyer"),
    path("biens/corbeille/", views.trash, name="agence-corbeille"),
    path("biens/<int:pk>/restaurer/", views.property_restore, name="agence-bien-restaurer"),
    path("biens/nouveau/", views.property_edit, name="agence-bien-nouveau"),
    path("biens/<int:pk>/", views.property_edit, name="agence-bien-modifier"),
    path("biens/<int:pk>/etat/", views.property_state, name="agence-bien-etat"),
    path("biens/<int:pk>/mandat/", views.mandate, name="agence-bien-mandat"),
    path("proprietaires/", views.owners, name="agence-proprietaires"),
    path("locataires/", views.tenants, name="agence-locataires"),
    path("locataires/<int:pk>/fin/", views.lease_end, name="agence-bail-fin"),
    path("paiements/", views.payments, name="agence-paiements"),
    path("paiements/nouveau/", views.payment_add, name="agence-paiement-nouveau"),
    path("paiements/export.csv", views.payments_export, name="agence-paiements-export"),
    path("quittances/<int:pk>/", views.receipt, name="agence-quittance"),
    path("quittances/<int:pk>/envoyer/", views.receipt_send, name="agence-quittance-envoyer"),
    path("demandes/", views.leads, name="agence-demandes"),
    path("demandes/<int:pk>/", views.lead_update, name="agence-demande-maj"),
    path("equipe/", views.team, name="agence-equipe"),
]
