from django.contrib import messages
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import NewsletterForm
from .models import Newsletters


@require_POST
def post_newsletter(request):
    form = NewsletterForm(request.POST)
    if form.is_valid():
        Newsletters.objects.get_or_create(email=form.cleaned_data["email"])
        messages.success(request, "Merci, vous recevrez nos nouveautés par e-mail.")
    else:
        messages.error(request, "Entrez une adresse e-mail valide.")

    back = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(
        back, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        back = "welcome"
    return redirect(back)
