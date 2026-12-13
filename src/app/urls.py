from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="welcome"),
    path("chercher-une-maison", views.search_page, name="home-search"),
    path("chercheur", views.home_searcher, name="home-searcher"),
    path("proprietaire", views.owner_page, name="owner-page"),
    path("catalogue/propriete-<int:id>", views.home_detail, name="home-detail"),
    path("propriete-<int:id>", views.home_detail, name="home-detail-index"),
    path("catalogue", views.catalogue, name="catalogue"),
    path("favoris", views.favorites, name="favoris"),
    path("alertes", views.alerts, name="alertes"),
    path("a-propos", views.about, name="about"),
    path("contact", views.contact, name="contact"),
    path("agence-immobiliere", views.agence, name="agence"),
    path(
        "condition-generale-utilisation",
        views.condition_generale,
        name="condition-generale-utilisation",
    ),
    path("data/caract", views.data_caract, name="data"),
    path("data/local", views.data_local, name="data-local"),
]
