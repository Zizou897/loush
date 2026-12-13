from django.urls import path

from .views import agencies, auth, dashboard, demands, finance, listings, system

urlpatterns = [
    # Accès
    path("connexion/", auth.sign_in, name="bo-connexion"),
    path("verification/", auth.verify, name="bo-verification"),
    path("deconnexion/", auth.sign_out, name="bo-deconnexion"),
    path("activer/<uidb64>/<token>/", auth.ActivateView.as_view(), name="bo-activer"),
    # Modération
    path("", dashboard.dashboard, name="bo-tableau"),
    path("annonces/validation/", listings.queue, name="bo-validation"),
    path("annonces/validation/publier/", listings.bulk_publish, name="bo-publier-lot"),
    path("annonces/validation/export.csv", listings.queue_export, name="bo-validation-export"),
    path("annonces/en-ligne/", listings.online, name="bo-en-ligne"),
    path("annonces/<int:pk>/", listings.examine, name="bo-examen"),
    path("annonces/<int:pk>/piece/<str:kind>/", listings.document, name="bo-document"),
    # Partenaires
    path("agences/", agencies.agencies, name="bo-agences"),
    path("agences/export.csv", agencies.agencies_export, name="bo-agences-export"),
    path("agences/inviter/", agencies.application_new, name="bo-inviter-agence"),
    path("agences/demandes/<int:pk>/", agencies.application, name="bo-demande-agence"),
    path("agences/<int:pk>/", agencies.agency, name="bo-agence"),
    path("acces/lien/", agencies.activation_link, name="bo-lien"),
    path("demandes/", demands.demands, name="bo-demandes"),
    path("demandes/<str:tab>/<int:pk>/", demands.demand_toggle, name="bo-demande-etat"),
    path("demandes/<str:tab>/export.csv", demands.demands_export, name="bo-demandes-export"),
    # Finance
    path("commissions/", finance.commissions, name="bo-commissions"),
    path("commissions/bareme/", finance.rates_update, name="bo-bareme"),
    path("commissions/export.csv", finance.commissions_export, name="bo-commissions-export"),
    path("commissions/<int:pk>/", finance.commission_action, name="bo-commission"),
    path("facturation/", finance.invoices, name="bo-facturation"),
    path("facturation/<int:pk>/", finance.invoice, name="bo-facture"),
    # Système
    path("equipe/", system.team, name="bo-equipe"),
    path("equipe/<int:pk>/", system.member, name="bo-membre"),
    path("journal/", system.audit, name="bo-journal"),
    path("journal/export.csv", system.audit_export, name="bo-journal-export"),
    path("parametres/", system.settings_page, name="bo-parametres"),
    path("recherche/", system.search, name="bo-recherche"),
]
