from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path

urlpatterns = [path("", include("administration.urls"))]

# En développement uniquement (static() est sans effet si DEBUG est faux)
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
