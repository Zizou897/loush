from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.models import User
from django.contrib.auth.views import PasswordResetConfirmView
from django.shortcuts import redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from .. import firewall, security
from ..models import StaffProfile
from ..services import SESSION_2FA, current_profile, log

PENDING = "bo_pending"
# Message unique : ne révèle ni l'existence du compte ni son verrouillage.
FAILURE = (
    "Identifiants incorrects, ou compte verrouillé pendant 15 minutes après trois échecs."
)
NOT_ACTIVATED = (
    "Ce compte n’est pas encore activé. Ouvrez le lien d’accès reçu par e-mail ou sur WhatsApp, "
    "choisissez votre mot de passe, puis revenez vous connecter. Lien expiré ? "
    "Demandez-en un nouveau à l’administrateur principal."
)


def _safe_next(request, url):
    if url and url_has_allowed_host_and_scheme(
        url, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return url
    return reverse("bo-tableau")


@never_cache
@sensitive_post_parameters("password")
def sign_in(request):
    if current_profile(request):
        return redirect("bo-tableau")
    error = ""
    email = ""
    if request.method == "POST":
        email = request.POST.get("email", "").strip()
        password = request.POST.get("password", "")
        ip = firewall.client_ip(request)
        # Hors liste blanche : refusé sans vérifier le mot de passe, et compté comme un échec
        if not firewall.email_allowed(email):
            if firewall.register_failure(ip, email):
                return redirect("bo-connexion")
            return render(request, "backoffice/login.html",
                          {"error": FAILURE, "email": email, "next": request.GET.get("next", "")})
        profile = (
            StaffProfile.objects.select_related("user")
            .filter(user__username__iexact=email)
            .first()
        )
        if profile and security.is_locked(profile):
            if firewall.register_failure(ip, email):
                return redirect("bo-connexion")
            error = FAILURE
        else:
            user = authenticate(
                request,
                username=profile.user.username if profile else email,
                password=password,
            )
            if profile and user:
                request.session.cycle_key()
                request.session[PENDING] = {
                    "user": user.pk,
                    "backend": user.backend,
                    "remember": bool(request.POST.get("remember")),
                    "next": request.POST.get("next", ""),
                    "at": timezone.now().timestamp(),
                }
                return redirect("bo-verification")
            if profile and profile.user.is_active and not profile.user.has_usable_password():
                # Invité qui n'a pas encore choisi son mot de passe : on l'oriente vers son lien
                return render(request, "backoffice/login.html",
                              {"error": NOT_ACTIVATED, "email": email, "next": request.GET.get("next", "")})
            if profile:
                security.register_failure(profile)
            if firewall.register_failure(ip, email):
                return redirect("bo-connexion")
            error = FAILURE
    return render(
        request,
        "backoffice/login.html",
        {"error": error, "email": email, "next": request.GET.get("next", "")},
    )


@never_cache
@sensitive_post_parameters("code", "backup")
def verify(request):
    pending = request.session.get(PENDING)
    # La première étape reste valable 5 minutes
    if not pending or timezone.now().timestamp() - pending["at"] > 300:
        request.session.pop(PENDING, None)
        return redirect("bo-connexion")
    user = User.objects.filter(pk=pending["user"], is_active=True).first()
    profile = StaffProfile.objects.filter(user=user).first() if user else None
    if not profile or security.is_locked(profile) or not firewall.email_allowed(user.username):
        request.session.pop(PENDING, None)
        messages.error(request, FAILURE)
        return redirect("bo-connexion")

    enrolling = not profile.totp_confirmed
    if enrolling and not profile.totp_secret:
        profile.totp_secret = security.new_secret()
        profile.save(update_fields=["totp_secret"])

    error = ""
    use_backup = not enrolling and request.GET.get("secours") == "1"
    if request.method == "POST":
        ok = False
        if use_backup:
            ok = security.use_backup_code(profile, request.POST.get("backup", ""))
        else:
            code = "".join(c for c in request.POST.get("code", "") if c.isdigit())
            step = (
                security.match_step(profile.totp_secret, code, after=profile.totp_last_step)
                if len(code) == 6
                else None
            )
            if step:
                profile.totp_last_step = step
                profile.save(update_fields=["totp_last_step"])
                ok = True
        if ok:
            return _complete(request, user, profile, pending, enrolling, use_backup)
        security.register_failure(profile)
        if firewall.register_failure(firewall.client_ip(request), user.username):
            request.session.pop(PENDING, None)
            return redirect("bo-connexion")
        if security.is_locked(profile):
            request.session.pop(PENDING, None)
            messages.error(request, FAILURE)
            return redirect("bo-connexion")
        error = "Code incorrect. Vérifiez l’heure de votre téléphone et réessayez."

    context = {"enrolling": enrolling, "use_backup": use_backup, "error": error}
    if enrolling:
        uri = security.otpauth_uri(profile.totp_secret, user.get_username())
        context["qr"] = security.qr_svg(uri)
        context["secret"] = " ".join(
            profile.totp_secret[i : i + 4] for i in range(0, len(profile.totp_secret), 4)
        )
    return render(request, "backoffice/verify.html", context)


def _complete(request, user, profile, pending, enrolling, used_backup):
    login(request, user, backend=pending["backend"])
    request.session.pop(PENDING, None)
    request.session[SESSION_2FA] = user.pk
    request.session.set_expiry(security.SESSION_HOURS * 3600 if pending["remember"] else 0)
    security.reset_failures(profile)
    firewall.clear_failures(firewall.client_ip(request))
    if used_backup:
        log(request, "s’est connecté avec un code de secours", icon="lock")
    else:
        log(request, "s’est connecté", icon="lock")
    if enrolling:
        profile.totp_confirmed = True
        profile.save(update_fields=["totp_confirmed"])
        log(request, "a activé la double authentification", icon="shield_check")
        codes = security.new_backup_codes(profile)
        return render(request, "backoffice/backup_codes.html", {"codes": codes})
    return redirect(_safe_next(request, pending["next"]))


@require_POST
def sign_out(request):
    if current_profile(request):
        log(request, "s’est déconnecté", icon="log_out")
    logout(request)
    return redirect("bo-connexion")


class ActivateView(PasswordResetConfirmView):
    """Un membre invité choisit son mot de passe."""

    template_name = "backoffice/activate.html"
    success_url = reverse_lazy("bo-connexion")

    def get_user(self, uidb64):
        user = super().get_user(uidb64)
        # Seuls les comptes de l'équipe s'activent ici
        if user and not StaffProfile.objects.filter(user=user).exists():
            return None
        if user and not firewall.email_allowed(user.username):
            return None
        return user

    def form_valid(self, form):
        response = super().form_valid(form)
        messages.success(self.request, "Mot de passe enregistré. Connectez-vous.")
        return response
