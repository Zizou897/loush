from django.urls import path

from .views import post_newsletter

urlpatterns = [
    path("newsletter/", post_newsletter, name="post-news"),
]
