from django.http import HttpResponseForbidden

from . import firewall

BANNED_PAGE = (
    "<!doctype html><html lang=\"fr\"><meta charset=\"utf-8\"><title>Accès refusé</title>"
    "<body style=\"font-family:system-ui,sans-serif;display:grid;place-items:center;"
    "min-height:100vh;margin:0;background:#1c1747;color:#fff;text-align:center\">"
    "<div><h1 style=\"font-size:1.5rem\">Accès refusé</h1>"
    "<p style=\"color:#cfcbe8\">Cette adresse a été bloquée.</p></div></body></html>"
)


class IpBanMiddleware:
    """Une adresse IP bannie ne voit plus aucune page du back-office."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ip = firewall.client_ip(request)
        if firewall.is_banned(ip):
            firewall.note_blocked_hit(ip)
            response = HttpResponseForbidden(BANNED_PAGE)
            response["Cache-Control"] = "no-store"
            return response
        return self.get_response(request)


class NoStoreMiddleware:
    """Aucune page d'administration n'est conservée en cache."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if not request.path.startswith(("/static/", "/media/")):
            response["Cache-Control"] = "no-store"
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response
